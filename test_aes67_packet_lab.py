"""Socket integration tests: no injected PCM, no physical NIC or device needed."""
import json
import math
import os
import socket
import tempfile
import time
import unittest
from unittest.mock import patch

from aes67_packet_lab import PacketLab, streams_for, announcement, levels_for, rtp
from audio_discovery import Discovery, parse_sap
from audio_meter import Stream
from audio_multiflow import MonitorBank
from audio_rx_status import RxStatus
from offline_audio import pcm_payload


class PacketLabTests(unittest.TestCase):
    def wait_for(self, lab, mode, predicate, timeout=8):
        deadline = time.monotonic()+timeout
        while time.monotonic()<deadline:
            result = lab.sample(mode)
            self.assertIsNone(result['error'])
            self.assertIsNone(result['discovery_error'])
            if predicate(result):
                return result
            time.sleep(.12)
        self.fail(f"Scenario {mode} failed: discovered={result['discovered']}, "
                  f"received={result['received']}, states={[r['status'] for r in result['rows']]}")

    def test_lab_sdp_rejected_by_production_parser_and_bank(self):
        stream = streams_for(51234)[0]
        packet = announcement(stream, 0)
        self.assertEqual(parse_sap(packet, lab_only=True).stream, stream)
        with self.assertRaises(ValueError):
            parse_sap(packet)
        with self.assertRaises(ValueError):
            MonitorBank().add(stream, '127.0.0.1')
        with self.assertRaises(ValueError):
            MonitorBank(lab_only=True).add(stream, '192.0.2.9')
        with self.assertRaises(ValueError):
            MonitorBank(lab_only=True).add(Stream('239.69.1.1', 51234, '192.0.2.20', 98, 24, 2),
                                           '127.0.0.1')
        with self.assertRaises(ValueError):
            Discovery(['192.0.2.10'], lab_only=True, port=0)
        self.assertTrue(parse_sap(announcement(stream, 0, True), lab_only=True).deleted)
        self.assertEqual(RxStatus(stream).snapshot()[0]['source'], 'aes67_test_pcm')

    def test_real_32_channel_discovery_pcm_and_recovery(self):
        lab = PacketLab()
        try:
            self.assertEqual(lab.tx.sock.getsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL), 0)
            self.assertEqual(lab.tx.sock.getsockname()[0], '127.0.0.1')
            def all_state(result, state):
                return result['discovered']==4 and all(r['status']==state for r in result['rows'])
            r = self.wait_for(lab, 'Reference tone', lambda b:all_state(b,'SIGNAL'))
            self.assertEqual(len(r['rows']), 32)
            self.assertGreater(r['received'], 0)
            self.assertEqual(len(lab.bank.ports), 1)
            self.assertEqual(len({row['id'] for row in r['rows']}), 32)
            self.assertEqual({row['source'] for row in r['rows']}, {'aes67_test_pcm'})
            for flow in range(4):
                for ch, level in enumerate(levels_for(flow, 'Reference tone')):
                    row = r['rows'][8*flow+ch]
                    self.assertAlmostEqual(row['peak_dbfs'], level, delta=.08)
                    self.assertAlmostEqual(row['rms_dbfs'], level-10*math.log10(2), delta=.09)
            json.dumps(r, allow_nan=False)
            r = self.wait_for(lab, 'Low signal', lambda b:all_state(b,'LOW'))
            r = self.wait_for(lab, 'Digital silence', lambda b:all_state(b,'SILENT'))
            self.assertTrue(all(x['peak_dbfs'] is None and x['sample_valid'] for x in r['rows']))
            r = self.wait_for(lab, 'Clipping', lambda b:all(b['rows'][i*8]['status']=='CLIP' for i in range(4)))
            self.assertTrue(all(r['rows'][i*8]['peak_dbfs']==0 for i in range(4)))
            self.wait_for(lab, 'Reference tone', lambda b:all_state(b,'SIGNAL'))
            lab.reset_peaks()
            r = self.wait_for(lab, 'Reference tone', lambda b:all_state(b,'SIGNAL') and
                              all(abs(x['hold_dbfs']-x['peak_dbfs'])<.15 for x in b['rows']))
            received, gaps, drops = r['received'], r['gaps'], r['intentional_drops']
            r = self.wait_for(lab, 'Packet dropout', lambda b:b['received']>received and
                              b['gaps']>gaps and b['intentional_drops']>drops)
            r = self.wait_for(lab, 'Disconnect', lambda b:all_state(b,'NO_PACKETS'))
            self.assertTrue(all(not x['sample_valid'] for x in r['rows']))
            r = self.wait_for(lab, 'Reference tone', lambda b:all_state(b,'SIGNAL'))
            self.assertGreater(r['received'], received)
        finally:
            lab.close()
        self.assertFalse(lab.tx.thread.is_alive())
        self.assertFalse(lab.discovery.thread.is_alive())
        self.assertFalse(lab.bank.ports)
        self.assertFalse(lab.bank.flows)
        lab.close()

    def test_sequence_wrap_and_timestamp_shape(self):
        import struct
        s=streams_for(51234)[0]
        p=rtp(s,0,65536,2**32,pcm_payload(levels_for(0,'Reference tone'),s.bits))
        self.assertEqual(struct.unpack_from('!BBHII',p),(0x80,98,0,0,0x51480000))


@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class PacketLabGuiTests(unittest.TestCase):
    def test_window_32_rows_and_bridge_isolation_and_stop(self):
        from app import App
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,
              {'APPDATA':tmp,'LOCALAPPDATA':tmp,'Q8_DISABLE_AUTO_DISCOVERY':'1'}):
            a=App()
            a.auto.set(False)
            try:
                a.show_tab('audio');a.update()
                panel=a.audio_tab.offline
                panel.visible.set(True);panel.toggle();a.update()
                panel.open_packet_lab()
                window=panel.packet_window
                self.assertEqual(len(window.rows),32)
                self.assertIsNotNone(window.lab)
                deadline=time.monotonic()+8
                while time.monotonic()<deadline:
                    a.update();panel.tick()
                    if window.rows[0][2].cget('text')=='SIGNAL':break
                    time.sleep(.12)
                self.assertEqual(window.rows[0][2].cget('text'),'SIGNAL')
                a.publish()
                self.assertFalse(a.bridge.status['audio_rx'])
                self.assertFalse(a.bridge.status['ready'])
                self.assertFalse(a.armed.get())
                a.show_tab('switching');a.update();panel.tick()
                self.assertTrue(window.closed)
                self.assertIsNone(panel.packet_window)
            finally:a.close()

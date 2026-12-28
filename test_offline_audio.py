import math
import os
import socket
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

from offline_audio import OfflineAudioLab, RecordedStatus, channel_state, demo_announcement, demo_devices, pcm_payload
from audio_discovery import parse_sap
from capture_replay import scan_capture, packets, udp_ipv4
from dante_discovery import SERVICES, name_bytes

def block(kind,body,endian='<'):
    pad=b'\0'*(-len(body)%4)
    size=12+len(body)+len(pad)
    return struct.pack(endian+'II',kind,size)+body+pad+struct.pack(endian+'I',size)

def udp(payload,src='192.0.2.20',dst='239.255.255.255',sp=9875,dp=9875):
    length=8+len(payload)
    ip=struct.pack('!BBHHHBBH4s4s',0x45,0,length+20,0,0,64,17,0,socket.inet_aton(src),socket.inet_aton(dst))
    return ip+struct.pack('!4H',sp,dp,length,0)+payload

def mdns():
    name=SERVICES[0]; ptr=name_bytes('TEST-Q8.'+name)
    return struct.pack('!6H',0,0x8400,0,1,0,0)+name_bytes(name)+struct.pack('!HHIH',12,1,120,len(ptr))+ptr

def capture(datagrams,endian='<',link=1):
    raw=block(0x0a0d0d0a,struct.pack(endian+'IHHq',0x1a2b3c4d,1,0,-1),endian)
    raw+=block(1,struct.pack(endian+'HHI',link,0,65535),endian)
    for d in datagrams:
        if link==1:d=b'\0'*12+b'\x08\0'+d
        if link==0:d=b'\x02\0\0\0'+d
        raw+=block(6,struct.pack(endian+'5I',0,0,0,len(d),len(d))+d,endian)
    return raw

class OfflineAudioTests(unittest.TestCase):
    def test_discovery_and_pcm_not_network(self):
        with patch('socket.socket',side_effect=AssertionError('unexpected network access')):
            lab=OfflineAudioLab()
            self.assertEqual(len(lab.devices),1)
            self.assertEqual(len(lab.streams),2)
            self.assertEqual(sum(s.channels for s in lab.streams),8)
            d=lab.step()
        self.assertEqual([r['packets'] for r in d],[200,200])
        self.assertAlmostEqual(d[0]['channels'][0][0],-16,places=3)
        self.assertAlmostEqual(d[0]['channels'][0][1],-19.0103,places=3)
        self.assertEqual(channel_state(d[0]['channels'][0],True),'SIGNAL')

    def test_silence_is_not_loss(self):
        lab=OfflineAudioLab();lab.step()
        data=lab.step('Digital silence')
        for d in data:
            self.assertTrue(d['live'])
            for ch in d['channels']:
                self.assertEqual(ch[0],-math.inf)
                self.assertEqual(channel_state(ch,True),'SILENT')

    def test_clip_and_peak_reset(self):
        lab=OfflineAudioLab();data=lab.step('Clipping')
        ch=data[0]['channels'][0]
        self.assertEqual(ch[0],0.)
        self.assertGreater(ch[3],0)
        self.assertEqual(channel_state(ch,True),'CLIP')
        lab.reset_peaks();ch=lab.step('Quiet tone')[0]['channels'][0]
        self.assertAlmostEqual(ch[0],-48,places=3)
        self.assertAlmostEqual(ch[2],-48,places=3)
        self.assertEqual(ch[3],0)

    def test_dropout_and_disconnect_recovery(self):
        lab=OfflineAudioLab();lab.step()
        data=lab.step('Packet dropout')
        self.assertEqual([d['gaps'] for d in data],[20,20])
        self.assertTrue(all(d['live'] for d in data))
        for _ in range(12):data=lab.step('Disconnect')
        self.assertTrue(all(not d['live'] and not d['channels'] for d in data))
        self.assertEqual(channel_state(None,False),'NO PACKETS')
        data=lab.step('Moving tone')
        self.assertTrue(all(d['live'] and len(d['channels'])==4 for d in data))

    def test_recorded_loss_and_recovery(self):
        r=RecordedStatus()
        for mode,want in [('Available','AVAILABLE'),('Source muted','AUDIO_LOST'),('Restored','AVAILABLE'),('Stale','UNKNOWN')]:
            rows=r.replay(mode);self.assertEqual(len(rows),10)
            self.assertEqual([x['status'] for x in rows if x['interface_id']==1280],[want,want])
            self.assertTrue(all(x['level_dbfs'] is None for x in rows))
        self.assertEqual(len(RecordedStatus().replay('Stale')),0)

class CaptureTests(unittest.TestCase):
    def analyze(self,raw):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'capture.pcapng';path.write_bytes(raw)
            return scan_capture(path)

    def test_replay_through_real_parsers(self):
        frames=[udp(demo_announcement(0)), udp(mdns(),dst='224.0.0.251',sp=5353,dp=5353),udp(b'random',dp=10001)]
        for endian,link in (('<',1),('>',0),('<',101)):
            with self.subTest(endian=endian,link=link):
                with patch('socket.socket',side_effect=AssertionError('unexpected network')):
                    r=self.analyze(capture(frames,endian,link))
                self.assertEqual(r['packets'],3);self.assertEqual(r['udp_ipv4'],3)
                self.assertEqual(r['dante_services'][0]['name'],'TEST-Q8')
                self.assertEqual(r['aes67_announcements'][0]['channels'],4)
                self.assertIn('No verified PCM',r['meter_status'])

    def test_recorded_pcm_requires_explicit_announcement(self):
        # Exact SAP source/group/port/PT match; must occur AFTER the announcement.
        raw=struct.pack('!BBHII',0x80,98,1,0,123)+pcm_payload((-6.,-12.,None,3.))
        media=udp(raw,dst='239.69.1.1',dp=5004)
        wrong=udp(raw,src='192.0.2.99',dst='239.69.1.1',dp=5004)
        r=self.analyze(capture([media,udp(demo_announcement(0)),wrong,media]))
        self.assertEqual(len(r['recorded_pcm']),1)
        flow=r['recorded_pcm'][0];self.assertEqual(flow['packets'],1)
        self.assertAlmostEqual(flow['channels'][0]['peak_dbfs'],-6,places=3)
        self.assertTrue(flow['channels'][2]['digital_silence'])
        self.assertGreater(flow['channels'][3]['clipped_samples'],0)
        self.assertFalse(self.analyze(capture([media]))['recorded_pcm'])

    def test_truncation_and_bad_lengths(self):
        raw=capture([udp(demo_announcement(0))])
        for bad in (raw[:-1],b'random',raw[:4]+b'\xff'*4+raw[8:]):
            with self.assertRaises(ValueError):
                self.analyze(bad)
        self.assertIsNone(udp_ipv4(101,b'\x45'))
        ip=bytearray(udp(b'payload'));ip[6]=0x20
        self.assertIsNone(udp_ipv4(101,bytes(ip)))

    def test_unsupported_sap_not_accepted(self):
        r=self.analyze(capture([udp(b'invalid sap')]))
        self.assertEqual(r['sap_packets'],1)
        self.assertEqual(r['unsupported_sap'],1)
        self.assertFalse(r['aes67_announcements'])

class PanelGuardTests(unittest.TestCase):
    def panel(self):
        from offline_audio_tab import OfflineAudioPanel
        p=SimpleNamespace(app=SimpleNamespace(device=None,armed=Mock(),remote_enabled=Mock()),engine=None,
                          info=Mock(),discovery=Mock(),start_button=Mock(),stop_button=Mock())
        p.app.armed.get.return_value=False;p.app.remote_enabled.get.return_value=False
        p.offline_allowed=lambda:OfflineAudioPanel.offline_allowed(p)
        return p

    def test_requires_disconnected_and_disarmed(self):
        from offline_audio_tab import OfflineAudioPanel
        p=self.panel()
        p.app.device=object();OfflineAudioPanel.start(p);self.assertIsNone(p.engine)
        p.app.device=None;p.app.armed.get.return_value=True;OfflineAudioPanel.start(p);self.assertIsNone(p.engine)
        p.app.armed.get.return_value=False;p.app.remote_enabled.get.return_value=True;OfflineAudioPanel.start(p);self.assertIsNone(p.engine)
        p.app.remote_enabled.get.return_value=False;OfflineAudioPanel.start(p);self.assertIsInstance(p.engine,OfflineAudioLab)

    def test_disconnect_guard_stops_running_simulation(self):
        from offline_audio_tab import OfflineAudioPanel
        import queue
        p=self.panel();p.engine=Mock();p.closed=False;p.result_queue=queue.Queue();p.stop=Mock()
        p.visible=Mock();p.visible.get.return_value=True;p.winfo_ismapped=lambda:True
        p.app.device=object()
        OfflineAudioPanel.tick(p);p.stop.assert_called_once();p.engine.step.assert_not_called()

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class LabGuiTests(unittest.TestCase):
    def test_panel_and_no_bridge_pollution(self):
        from app import App
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp,'Q8_DISABLE_AUTO_DISCOVERY':'1'}):
            a=App();a.auto.set(False)
            try:
                a.show_tab('audio');a.update()
                p=a.audio_tab.offline
                self.assertIsNone(p.engine)
                p.visible.set(True);p.toggle();a.update();p.start();p.tick()
                self.assertIsNotNone(p.engine)
                self.assertEqual(len(p.rows),8)
                self.assertEqual(p.rows[0][2].cget('text'),'SIGNAL')
                p.replay('Available');p.replay('Source muted')
                a.publish();self.assertFalse(a.bridge.status.get('audio_inputs'));self.assertFalse(a.armed.get())
                a.show_tab('switching');a.update();p.tick();self.assertIsNone(p.engine)
            finally:a.close()

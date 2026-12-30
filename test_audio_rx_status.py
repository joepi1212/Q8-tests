import json, math, unittest, time, os, tempfile
from types import SimpleNamespace
from unittest.mock import patch, Mock
from audio_rx_status import RxStatus, channel_id, FRESH_FOR
from audio_meter import Stream, Meter
from test_v073 import packet

def stream(name='AES67 A'):
    return Stream('239.69.1.2',5004,'192.0.2.20',98,24,2,name=name)

class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.s=stream();self.m=Meter(self.s);self.t=RxStatus(self.s)
    def block(self,values,seq,now):
        self.m.feed(packet(values,seq),self.s.source,now)
        self.t.update(self.m.sample(now),now=now)
        return self.t.snapshot(now)
    def test_fresh_pcm_and_json_safe_digital_silence(self):
        r=self.block([4194304,0,-4194304,0],1,10)
        self.assertEqual([x['status'] for x in r],['SIGNAL','SILENT'])
        self.assertAlmostEqual(r[0]['peak_dbfs'],-6.02)
        self.assertIsNone(r[1]['peak_dbfs'])
        self.assertTrue(r[1]['sample_valid'])
        json.dumps(r,allow_nan=False)
    def test_low_peak_clip_latch_and_disconnect(self):
        r=self.block([1,-8388608,1,0],1,10)
        self.assertEqual([x['status'] for x in r],['LOW','CLIP'])
        self.assertEqual(self.block([0,0],2,10.8)[1]['status'],'CLIP')
        self.t.update(self.m.sample(12),now=12)
        self.assertEqual(self.t.snapshot(12)[1]['status'],'NO_PACKETS')
        self.assertIsNone(self.t.snapshot(12)[1]['peak_dbfs'])
        self.assertEqual(self.block([0,0],3,13)[1]['status'],'SILENT')
    def test_reset_and_stale(self):
        self.block([8388607,0],1,10)
        self.assertEqual(self.t.snapshot(10+FRESH_FOR+.01)[0]['status'],'STALE')
        self.assertIsNone(self.t.snapshot(11)[0]['peak_dbfs'])
        self.t.reset_peaks()
        self.m.reset_hold()
        self.assertFalse(self.t.snapshot(10.2)[0]['sample_valid'])
        self.assertEqual(self.block([0,0],2,10.3)[0]['status'],'SILENT')
    def test_waiting_error_and_id(self):
        self.t.update(self.m.sample(10),now=10)
        self.assertEqual(self.t.snapshot(10)[0]['status'],'WAITING')
        self.t.update(self.m.sample(10.1),error='socket failure',now=10.1)
        self.assertEqual(self.t.snapshot(10.1)[0]['status'],'ERROR')
        self.assertEqual(channel_id(self.s,0),channel_id(stream('renamed'),0))
        self.assertNotEqual(channel_id(self.s,0),channel_id(self.s,1))
    def test_http_bridge_expires_received_levels_if_ui_stops_publishing(self):
        from remote import Bridge
        import urllib.request
        row=self.block([4194304,0],1,10)[0]
        b=Bridge(port=0,token='test-token');b.start()
        try:
            b.publish({'audio_rx':[row],'ready':False})
            def get():
                req=urllib.request.Request(f'http://127.0.0.1:{b.port}/api/v1/status',headers={'Authorization':'Bearer test-token'})
                with urllib.request.urlopen(req,timeout=2) as response:return json.load(response)
            self.assertEqual(get()['audio_rx'][0]['status'],'SIGNAL')
            with b.lock:b.status_at-=2
            r=get()
            self.assertEqual(r['audio_rx'][0]['status'],'STALE')
            self.assertIsNone(r['audio_rx'][0]['peak_dbfs'])
            self.assertFalse(r['ready'])
            self.assertEqual(b.status['audio_rx'][0]['status'],'SIGNAL')
        finally:b.stop()

    def test_32_independent_channels(self):
        ids=set()
        for flow in range(4):
            s=Stream(f'239.69.1.{flow+1}',5004,'192.0.2.20',98,24,8)
            m=Meter(s);t=RxStatus(s)
            m.feed(packet([4194304,0]*4,1),s.source,10)
            t.update(m.sample(10),now=10)
            rows=t.snapshot(10);self.assertEqual(len(rows),8)
            self.assertEqual([r['status'] for r in rows],['SIGNAL','SILENT']*4)
            ids.update(r['id'] for r in rows)
        self.assertEqual(len(ids),32)

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires display')
class RxGuiTests(unittest.TestCase):
    def test_live_rows_only_and_disarmed_without_frame(self):
        from app import App
        from audio_meter import Meter
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp,'Q8_DISABLE_AUTO_DISCOVERY':'1'}):
            a=App();a.auto.set(False)
            try:
                a.show_tab('audio');a.update();n=a.audio_tab
                self.assertEqual(n.network_status(),[])
                n.offline.visible.set(True);n.offline.toggle();n.offline.start();n.offline.tick()
                a.publish();self.assertEqual(a.bridge.status['audio_rx'],[])
                n.offline.stop()
                s=stream();m=Meter(s);key=(s.group,s.port)
                n.bank.flows[key]=m;n.bank.ports[s.port]=SimpleNamespace(error=None,close=lambda:None)
                n.make_panel(key,m,'192.0.2.20',False)
                m.feed(packet([4194304,0],1),s.source)
                n.after_cancel(n.job);n.tick();a.publish()
                r=a.bridge.status
                self.assertEqual([x['status'] for x in r['audio_rx']],['SIGNAL','SILENT'])
                self.assertFalse(r['ready']);self.assertFalse(r['online'])
                n.stop();a.publish();self.assertEqual(a.bridge.status['audio_rx'],[])
            finally:a.close()

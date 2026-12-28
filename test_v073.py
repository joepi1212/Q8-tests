import math,struct,unittest,tempfile,os,time
from unittest.mock import patch
from audio_meter import Stream,parse_sdp,decode,Meter
from app import App

SDP='''v=0
s=Test stream
c=IN IP4 239.69.1.2/32
m=audio 5004 RTP/AVP 98
a=rtpmap:98 L24/48000/2
a=source-filter:incl IN IP4 239.69.1.2 192.168.1.20
'''
def packet(values,seq=1,bits=24,ssrc=10,flags=128):
    return struct.pack('!BBHII',flags,98,seq,0,ssrc)+b''.join(v.to_bytes(bits//8,'big',signed=True) for v in values)
class MeterTests(unittest.TestCase):
    def setUp(self):self.s=parse_sdp(SDP)
    def test_sdp(self):
        self.assertEqual(self.s,Stream('239.69.1.2',5004,'192.168.1.20',98,24,2,name='Test stream'))
        with self.assertRaises(ValueError):parse_sdp(SDP.replace('48000','96000'))
        with self.assertRaises(ValueError):parse_sdp(SDP, '192.168.1.21')
        with self.assertRaises(ValueError):parse_sdp(SDP.replace('239.69.1.2','232.1.2.3'))
    def test_actual_samples(self):
        m=Meter(self.s);self.assertTrue(m.feed(packet([4194304,0,-4194304,0]),self.s.source,0));d=m.sample(.1);self.assertTrue(d['live']);self.assertAlmostEqual(d['channels'][0][0],-6.0206,places=3);self.assertAlmostEqual(d['channels'][0][1],-6.0206,places=3);self.assertEqual(d['channels'][1][0],-math.inf);self.assertFalse(m.sample(2)['live'])
    def test_l16_and_clip(self):
        s=Stream(self.s.group,self.s.port,self.s.source,98,16,2);m=Meter(s);m.feed(packet([-32768,32767,0,0],bits=16),s.source,0);d=m.sample(.1);self.assertEqual(d['channels'][0][0],0);self.assertEqual(d['channels'][0][3],1);self.assertEqual(d['channels'][1][3],1)
    def test_wrong_source_duplicate_and_gap(self):
        m=Meter(self.s);p=packet([1,2],seq=65535);self.assertFalse(m.feed(p,'192.168.1.99',0));self.assertTrue(m.feed(p,self.s.source,0));self.assertFalse(m.feed(p,self.s.source,.1));self.assertTrue(m.feed(packet([1,2],seq=1),self.s.source,.2));self.assertFalse(m.feed(packet([1,2],seq=2,ssrc=11),self.s.source,.3));d=m.sample(.4);self.assertEqual((d['packets'],d['gaps'],d['rejected']),(2,1,2))
    def test_extension_and_padding(self):
        p=struct.pack('!BBHII',0xb0,98,2,0,10)+b'\xbe\xde\x00\x01'+b'\x00'*4+packet([1,2])[12:]+b'\x00\x02'
        self.assertEqual(decode(p,self.s)[2],1)
        with self.assertRaises(ValueError):decode(p[:-1],self.s)
    def test_hold(self):
        m=Meter(self.s);m.feed(packet([4194304,0]),self.s.source,0);m.sample(.1);m.feed(packet([1,0],seq=2),self.s.source,.2);self.assertAlmostEqual(m.sample(.3)['channels'][0][2],-6.0206,places=3);m.reset_hold();m.feed(packet([1,0],seq=3),self.s.source,.4);self.assertLess(m.sample(.5)['channels'][0][2],-100)
@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires display')
class AudioUI(unittest.TestCase):
    def test_tabs(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp}):
            a=App();a.auto.set(False);a.update()
            try:
                a.audio_button.invoke();a.audio_tab.network_visible.set(True);a.audio_tab.toggle_network();a.update();self.assertTrue(a.audio_tab.winfo_ismapped());self.assertFalse(a.audio_tab.bank.flows);self.assertFalse(a.armed.get());self.assertTrue(a.audio_tab.started);a.mvr_button.invoke();a.update();self.assertTrue(a.mvr_tab.winfo_ismapped());a.switch_tab.invoke();a.update();self.assertTrue(a.switch_widgets[0].winfo_ismapped());self.assertFalse(a.audio_tab.bank.flows)
            finally:a.close()

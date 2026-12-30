import os, socket, struct, time, unittest, tempfile
from unittest.mock import patch
from audio_discovery import parse_sap, Discovery
from audio_network import adapters, choose_adapter
from audio_multiflow import MonitorBank
from audio_meter import Stream
from test_v073 import SDP, packet

def sap(sdp=SDP,flags=0x20,ident=123):
    return struct.pack('!BBH',flags,0,ident)+socket.inet_aton('192.168.1.20')+b'application/sdp\0'+sdp.encode()

class DiscoveryTests(unittest.TestCase):
    def test_explicit_source(self):
        a=parse_sap(sap());self.assertEqual(a.stream.source,'192.168.1.20');self.assertFalse(a.source_hint)
    def test_inferred_source(self):
        a=parse_sap(sap(SDP.replace('s=Test stream','o=- 1 1 IN IP4 192.168.1.20\ns=Test stream').split('a=source-filter:')[0]));self.assertTrue(a.source_hint)
    def test_unsupported(self):
        for flags in (0x30,0x21,0x22,0x28):
            with self.assertRaises(ValueError):parse_sap(sap(flags=flags))
        self.assertTrue(parse_sap(sap(flags=0x24)).deleted)
        with self.assertRaises(ValueError):parse_sap(sap(SDP.replace('48000','96000')))
    def test_adapter_selection(self):
        rows={'192.168.0.10':(4,'255.255.255.0'),'169.254.10.4':(8,'255.255.0.0')}
        with patch('audio_network.route_address',return_value='192.168.0.10'):
            self.assertEqual(choose_adapter('169.254.8.9',rows,8,'192.168.0.176'),'169.254.10.4')
            self.assertEqual(choose_adapter('192.168.0.176',rows),'192.168.0.10')
    def test_local_sap_and_two_flows(self):
        try:rows=adapters()
        except PermissionError as exc:self.skipTest(f"Adapter enumeration denied: {exc}")
        if not rows:self.skipTest('No network adapter')
        ip=next(iter(rows));idx=rows[ip][0];d=None;b=MonitorBank();tx=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        try:
            tx.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(ip));tx.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_LOOP,1);tx.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_TTL,1)
            d=Discovery(rows);sdp=SDP.replace('192.168.1.20',ip);tx.sendto(sap(sdp),('239.255.255.255',9875))
            for _ in range(25):
                if d.snapshot():break
                time.sleep(.04)
            self.assertTrue(d.snapshot());self.assertEqual(d.snapshot()[0][0].stream.source,ip)
            tx.sendto(sap(sdp,flags=0x24),('239.255.255.255',9875))
            for _ in range(25):
                if not d.snapshot():break
                time.sleep(.04)
            self.assertFalse(d.snapshot())
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:probe.bind(('',0));port=probe.getsockname()[1]
            s1=Stream('239.69.1.2',port,ip,98,24,2);s2=Stream('239.69.1.3',port,ip,98,24,2)
            m1=b.add(s1,ip,idx);m2=b.add(s2,ip,idx)
            for seq in range(1,5):
                tx.sendto(packet([4194304,0],seq), (s1.group,port));tx.sendto(packet([0,2097152],seq), (s2.group,port))
            for _ in range(25):
                if m1.packets==4 and m2.packets==4:break
                time.sleep(.025)
            a=m1.sample();c=m2.sample();self.assertEqual((a['packets'],c['packets']),(4,4));self.assertAlmostEqual(a['channels'][0][0],-6.0206,places=3);self.assertAlmostEqual(c['channels'][1][0],-12.0412,places=3);self.assertEqual(a['channels'][1][0],float('-inf'));self.assertEqual(c['channels'][0][0],float('-inf'))
        finally:
            b.close();tx.close()
            if d:d.close()

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires display')
class AutoUI(unittest.TestCase):
    def test_automatic_discovery(self):
        from app import App
        from audio_discovery import Announcement
        from unittest.mock import MagicMock
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp}),patch('audio_tab.adapters',return_value={'192.168.0.10':(4,'255.255.255.0')}),patch('audio_tab.Discovery') as D:
            d=D.return_value;d.joined=[('239.255.255.255','192.168.0.10')];d.error=None;d.snapshot.return_value=[(parse_sap(sap()),time.monotonic(),4)]
            a=App();a.auto.set(False)
            try:
                a.update();D.assert_not_called();a.audio_button.invoke();a.audio_tab.network_visible.set(True);a.audio_tab.toggle_network();a.update();D.assert_called_once();self.assertEqual(len(a.audio_tab.choices),1);self.assertFalse(hasattr(a.audio_tab,'fields'));self.assertFalse(a.armed.get());a.switch_tab.invoke();a.audio_button.invoke();D.assert_called_once()
            finally:a.close()

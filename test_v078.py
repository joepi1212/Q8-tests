import os,tempfile,unittest
from unittest.mock import patch,Mock
from frame_discovery import *

FRAME={'SN':'q8-real','modelId':29974,'deviceName':'Show Q8','ip':'192.168.0.176','protocols':[{'linkType':'http','port':8000}]}
VIRTUAL={'SN':'virtual-1','modelId':0,'ip':'192.168.50.14','protocols':[{'linkType':'http','port':8000}]}
ROWS={'192.168.0.92':(1,'255.255.255.0'),'192.168.50.14':(2,'255.255.255.0')}

class DiscoveryTest(unittest.TestCase):
    def test_self_addresses_excluded_no_hardcoded_frame(self):
        hosts,limited=candidate_hosts(ROWS);self.assertNotIn('192.168.50.14',hosts);self.assertNotIn('192.168.0.92',hosts);self.assertIn('192.168.0.176',hosts);self.assertFalse(limited);self.assertEqual(len(hosts),506)
    def test_verified_physical_only(self):
        reg=Mock(side_effect=lambda ip:[FRAME,VIRTUAL] if ip in (LOCAL_HOST,FRAME['ip']) else [VIRTUAL,FRAME]);p=Mock(side_effect=lambda ip:ip in (LOCAL_HOST,FRAME['ip'],'192.168.50.15','192.168.50.14'))
        scan=discover_frames(get_adapters=lambda:ROWS,check_port=p,read_registry=reg);self.assertEqual(scan.frames,(Frame(FRAME['ip'],FRAME['SN'],'Show Q8'),));self.assertNotIn(('192.168.50.14',),[c.args for c in p.call_args_list]);self.assertEqual(connection_target(LOCAL_LABEL,{}),(LOCAL_HOST,None))
    def test_broad_network_limited_and_local_registry_hint(self):
        rows={'192.168.50.14':(2,'255.255.0.0')};reg=lambda ip:[FRAME] if ip in (LOCAL_HOST,FRAME['ip']) else []
        scan=discover_frames(get_adapters=lambda:rows,check_port=lambda ip:ip in (LOCAL_HOST,FRAME['ip']),read_registry=reg);self.assertTrue(scan.limited);self.assertEqual(scan.frames[0].host,FRAME['ip'])
    def test_real_frame_on_previous_address_allowed(self):
        f=dict(FRAME,ip='192.168.50.14');scan=discover_frames(get_adapters=lambda:{'192.168.50.20':(1,'255.255.255.0')},check_port=lambda ip:ip==f['ip'],read_registry=lambda ip:[f]);self.assertEqual(scan.frames[0].host,f['ip'])
    def test_no_auto_connect_and_identity_binding(self):
        f=Frame(FRAME['ip'],FRAME['SN'],'Show Q8');self.assertEqual(connection_target(f.label,{f.label:f}),(f.host,f.serial));self.assertEqual(connection_target('192.168.0.99',{}),('192.168.0.99',None));self.assertEqual(selected_device([FRAME,VIRTUAL],LOCAL_HOST),VIRTUAL);self.assertEqual(selected_device([FRAME,VIRTUAL],f.host,f.serial),FRAME)
        with self.assertRaises(ValueError):selected_device([dict(FRAME,SN='different')],f.host,f.serial)
        with self.assertRaises(ValueError):selected_device([FRAME],LOCAL_HOST)
    def test_cancel_no_probes(self):
        stop=Event();stop.set();p=Mock();r=Mock();self.assertEqual(discover_frames(stop,get_adapters=lambda:ROWS,check_port=p,read_registry=r).frames,());p.assert_not_called();r.assert_not_called()

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class DiscoveryUI(unittest.TestCase):
    def test_dropdown_scan_and_selection(self):
        from app import App
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root,'APPDATA':root,'Q8_DISABLE_AUTO_DISCOVERY':'1'}):
            a=App()
            try:
                self.assertEqual(tuple(a.host_entry['values']),(LOCAL_LABEL,));self.assertEqual(a.host.get(),LOCAL_LABEL)
                f=Frame(FRAME['ip'],FRAME['SN'],'Show Q8');a.discovery_results.put((Scan((f,)),None));a.check_scan_results();self.assertEqual(tuple(a.host_entry['values']),(LOCAL_LABEL,f.label));self.assertEqual(a.host.get(),LOCAL_LABEL);self.assertIsNone(a.device)
                a.host.set(f.label);a.discovery_results.put((Scan(()),None));a.check_scan_results();self.assertEqual(a.host.get(),LOCAL_LABEL)
                a.host.set('192.168.0.99');a.discovery_results.put((Scan((f,)),None));a.check_scan_results();self.assertEqual(a.host.get(),'192.168.0.99');self.assertFalse(a.armed.get())
            finally:a.close()
    def test_startup_scan_uses_background_worker(self):
        import time
        from app import App
        f=Frame(FRAME['ip'],FRAME['SN'],'Show Q8')
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root,'APPDATA':root,'Q8_DISABLE_AUTO_DISCOVERY':'0'}),patch('app.discover_frames',return_value=Scan((f,))) as scan:
            a=App()
            try:
                deadline=time.monotonic()+3
                while f.label not in a.host_entry['values'] and time.monotonic()<deadline:
                    a.update();time.sleep(.02)
                scan.assert_called_once();self.assertIn(f.label,a.host_entry['values']);self.assertIn(LOCAL_LABEL,a.host_entry['values']);self.assertIsNone(a.device);self.assertFalse(a.armed.get())
                a.armed.set(True);a.scan_frames();self.assertIn('deferred',a.discovery_status.get());scan.assert_called_once()
            finally:a.close()

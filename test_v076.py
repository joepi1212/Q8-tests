import os,struct,time,unittest,tempfile,json
from types import SimpleNamespace
from unittest.mock import patch
from dante_discovery import Service, DanteDiscovery, SERVICES, name_bytes, query, parse_response, read_name
from audio_diagnostics import q8_audio_report
from test_audio_inventory import fixture

def response(ident=101,ttl=120,name='Q8-Dante',service=SERVICES[0]):
    q=name_bytes(service)+struct.pack('!HH',12,1)
    data=name_bytes(name+'.'+service)
    return struct.pack('!6H',ident,0x8400,1,1,0,0)+q+b'\xc0\x0c'+struct.pack('!HHIH',12,1,ttl,len(data))+data

class NativeDiscoveryTests(unittest.TestCase):
    def test_query_and_response(self):
        self.assertEqual(query(SERVICES[0],101)[12:],name_bytes(SERVICES[0])+b'\x00\x0c\x00\x01')
        r=parse_response(response(),101,SERVICES[0],'192.168.1.3','192.168.1.8')
        self.assertEqual(r,[Service('Q8-Dante',SERVICES[0],'192.168.1.3','192.168.1.8',120)])
        self.assertFalse(parse_response(response(),101,SERVICES[1],'a','b'))
    def test_malformed(self):
        for packet in [response()[:-1],response(102),b'\x00'*12]:
            with self.assertRaises(ValueError):parse_response(packet,101,SERVICES[0],'a','b')
        with self.assertRaises(ValueError):read_name(b'\xc0\x00',0)
    def test_ttl_and_isolation(self):
        d=DanteDiscovery([])
        try:
            a=Service('Q8',SERVICES[0],'a','b',100);b=Service('Q8',SERVICES[0],'c','b',100)
            d.ingest([a,b]);self.assertEqual(len(d.snapshot()[0]),2)
            d.ingest([Service('Q8',SERVICES[0],'a','b',0)]);self.assertEqual(d.snapshot()[0],[b])
            d.ingest([Service('Expired',SERVICES[0],'a','b',1)],now=time.monotonic()-2);self.assertEqual(d.snapshot()[0],[b])
        finally:d.close()
    def test_audio_schema_not_meter(self):
        x=fixture();x['audio']['volume']=0;x['audio']['channelInfo'][0]['secret']='not exported';x['token']='not exported';x['audio']['channelInfo'][0]['peak']=123
        r=q8_audio_report({'interfaces':[x]});self.assertEqual(len(r['active_inventory']),2);self.assertIn('peak',r['input_audio'][0]['channel_fields']);self.assertNotIn('not exported',json.dumps(r));self.assertNotIn('edidData',json.dumps(r));self.assertNotIn('123',json.dumps(r))

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires display')
class NativeUI(unittest.TestCase):
    def test_control_only_and_discovery(self):
        from app import App
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp}),patch('audio_tab.route_address',return_value='192.168.0.10'),patch('audio_tab.adapters',return_value={'192.168.0.10':(4,'255.255.255.0')}),patch('audio_tab.Discovery') as sap,patch('audio_tab.DanteDiscovery') as dante:
            sap.return_value.snapshot.return_value=[];sap.return_value.error=None;sap.return_value.joined=[];dante.return_value.snapshot.return_value=([],['192.168.0.10'],{},time.monotonic())
            a=App();a.auto.set(False)
            try:
                a.device=SimpleNamespace(host='192.168.0.176',sn='test',name='Q8');a.online=True;a.snap={'interfaces':[fixture()]};a.last_readback=time.monotonic()
                a.audio_button.invoke();t=a.audio_tab;t.network_visible.set(True);t.toggle_network();t.update_native();t.update_inventory()
                self.assertIn('No native Dante devices',t.native_status.get());self.assertIn('2 audio rows',t.direct_status.get());self.assertEqual(len(t.inventory_bars),2);self.assertFalse(a.armed.get());dante.assert_called_once()
                dante.return_value.snapshot.return_value=([Service('Q8-Dante',SERVICES[0],'192.168.0.10','192.168.0.8',120)],['192.168.0.10'],{},time.monotonic());t.update_native();self.assertIn('Q8-Dante',t.native_devices.get());self.assertIn('native levels not implemented',t.native_status.get())
                out=os.path.join(tmp,'report.json')
                with patch('audio_tab.filedialog.asksaveasfilename',return_value=out),patch('audio_tab.messagebox.showinfo'):t.export_audio_diagnostics()
                with open(out) as f:r=json.load(f)
                self.assertTrue(r['fresh_readback']);self.assertEqual(r['native_services'][0]['instance'],'Q8-Dante');self.assertEqual(r['aes67_announced'],0)
                a.last_readback-=20;t.update_native();self.assertIn('waiting',t.direct_status.get())
            finally:a.device=None;a.close()

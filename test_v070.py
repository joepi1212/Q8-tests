import os,tempfile,time,unittest,json,copy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from mvr_tab import layers_for,eligible,matches_view,read_state,RESEARCH,request_engine
from app import App
from test_v066 import MockFrame

class MVRIsolation(unittest.TestCase):
    def test_screen_isolation(self):
        def layer(i,s,t=8,c=2):return {'layerId':i,'layerIdObj':{'type':t,'sceneType':c,'attachScreenId':s}}
        rows=[layer(1,4096),layer(2,4097),layer(3,4096,1),layer(4,4096,8,1)]
        self.assertEqual([r['layerId'] for r in layers_for({'layers':rows},4096)],[1]);self.assertEqual([r['layerId'] for r in layers_for({'layers':rows},4097)],[2])
    def test_only_original_loopback_simulator_allowed(self):
        self.assertTrue(eligible(SimpleNamespace(sn=RESEARCH,host='127.0.0.1',auth='test',port=8088)))
        self.assertFalse(eligible(SimpleNamespace(sn=RESEARCH,host='192.168.0.176',auth='test',port=8088)))
        self.assertFalse(eligible(MockFrame()));self.assertFalse(eligible(None))
    def test_match_from_readback(self):
        l={'window':{'x':0,'y':0,'width':10,'height':10},'source':{'general':{'sourceId':1,'sourceType':2}},'enable':1};p=copy.deepcopy(l);p['layerId']=55
        self.assertTrue(matches_view([l],[p]));p['source']['general']['sourceId']=2;self.assertFalse(matches_view([l],[p]));self.assertFalse(matches_view([],[]))
    def test_state_read_does_not_create_or_modify(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp);self.assertEqual(read_state(path)['presets'],[]);self.assertFalse((path/'state.json').exists());(path/'state.json').write_text('broken')
            with self.assertRaises(ValueError):read_state(path)
            self.assertEqual((path/'state.json').read_text(),'broken')
    @unittest.skipUnless(os.environ.get('MVR_TEST_EXE') or os.name=='nt','native engine required')
    def test_original_engine_private_bridge(self):
        exe=os.environ.get('MVR_TEST_EXE') or Path(__file__).with_name('mvr-engine.exe')
        with tempfile.TemporaryDirectory() as tmp:
            r=request_engine({'action':'state','screen':4096},Path(tmp),exe);self.assertEqual(r['state']['presets'],[])
            with self.assertRaises(RuntimeError):request_engine({'action':'recall','screen':4097,'id':'absent','frame':'local'},Path(tmp),exe)
            with self.assertRaises(RuntimeError):request_engine({'action':'state','screen':100},Path(tmp),exe)

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class MVRUI(unittest.TestCase):
    def test_tab_keeps_original_group_controls_and_arms_physical_mvr(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp}):
            a=App();a.auto.set(False);a.update()
            try:
                original=a.all_main;a.mvr_button.invoke();a.update();self.assertTrue(a.mvr_tab.winfo_ismapped());self.assertFalse(a.group_frame.winfo_ismapped());self.assertFalse(a.mvr_tab.ready())
                d=MockFrame();a.device=d;a.snap=d.snapshot();a.online=True;a.last_readback=time.monotonic();a.armed.set(True);a.mvr_tab.render(force=True);a.mvr_tab.project.set('test');a.mvr_tab.render(force=True);self.assertTrue(a.mvr_tab.ready());self.assertIn('existing window IDs',a.mvr_tab.notice.get());self.assertFalse(d.writes)
                a.switch_tab.invoke();a.update();self.assertIs(a.all_main,original);self.assertTrue(a.group_frame.winfo_ismapped())
            finally:a.close()

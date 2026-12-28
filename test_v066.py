import copy,os,tempfile,time,unittest
from unittest.mock import patch,Mock
from q8_core import *
from app import App
from groups import make_group
from test_v065 import FRAME

class MockFrame(Device):
    def __init__(self):
        super().__init__(); self.host=FRAME['ip']; self.data=demo_snapshot(); self.writes=[]; self.boot='test'; self.ignore=False
        self.connect(FRAME)
    def request(self,url,method='GET',body=None,auth=False,discovery=False):
        if url.endswith('/node/open-detail'):return {'data':{'sn':FRAME['SN'],'startTime':self.boot}}
        if method=='PUT':
            self.writes.append((url,copy.deepcopy(body)))
            if not self.ignore:self.data['backup']=copy.deepcopy(body)
            return {'code':0}
        for k,path in [('backup',BACKUP),('crops',CROPS),('interfaces',INPUTS),('layers',LAYERS)]:
            if url.endswith(path):return {'data':copy.deepcopy(self.data[k]) if k=='backup' else {'list':copy.deepcopy(self.data[k])}}
        raise AssertionError(url)

class HardwareTest(unittest.TestCase):
    def test_native_batch_and_back(self):
        d=MockFrame(); self.assertFalse(d.physical_arm.is_set()); d.set_physical_arm(True); before=d.snapshot()
        after,_=d.switch('pairs',[1,2,3],'BACKUP',before['backup']); self.assertEqual(len(d.writes),1); self.assertEqual([state(r) for r in after['backup']['sourceBackup']['backup']],['BACKUP']*3+['MAIN']*3)
        self.assertEqual(after['backup']['sourceBackup']['backup'][3:],before['backup']['sourceBackup']['backup'][3:]); self.assertEqual(after['layers'],before['layers']); after,_=d.switch('pairs',[1,2,3],'MAIN',after['backup']); self.assertEqual(after,before); self.assertEqual(len(d.writes),2)
    def test_disarm_and_endpoint_guard(self):
        d=MockFrame(); d.set_physical_arm(True)
        with self.assertRaises(ValueError):d.api(LAYER_SOURCE,'PUT',[])
        with self.assertRaises(ValueError):d.switch('layers',[],'MAIN',d.snapshot())
        d.set_physical_arm(False)
        with self.assertRaises(ValueError):d.switch('pairs',[1],'BACKUP',d.snapshot()['backup'])
        self.assertFalse(d.writes)
    def test_reboot(self):
        d=MockFrame(); d.set_physical_arm(True); d.boot='other'
        with self.assertRaisesRegex(ValueError,'boot session'):d.switch('pairs',[1],'BACKUP',d.snapshot()['backup'])
        self.assertFalse(d.writes); self.assertFalse(d.physical_arm.is_set())
    def test_disarm_during_preflight(self):
        d=MockFrame(); d.set_physical_arm(True); old=d.snapshot(); original=d.snapshot
        def snap():
            result=original(); d.set_physical_arm(False);return result
        d.snapshot=snap
        with self.assertRaisesRegex(ValueError,'disarmed'):d.switch('pairs',[1],'BACKUP',old['backup'])
        self.assertFalse(d.writes)
    def test_conflict_rejected(self):
        d=MockFrame(); d.set_physical_arm(True); old=d.snapshot();d.data['backup']['sourceBackup']['backup'][1]['switchMode']=0
        with self.assertRaisesRegex(ValueError,'configuration changed'):d.switch('pairs',[1],'BACKUP',old['backup'])
        self.assertFalse(d.writes)
    def test_unconfirmed_not_retried(self):
        d=MockFrame(); d.set_physical_arm(True); d.ignore=True
        with patch('q8_core.time.sleep'):
            with self.assertRaisesRegex(RuntimeError,'did not confirm'):d.switch('pairs',[1],'BACKUP',d.snapshot()['backup'])
        self.assertEqual(len(d.writes),1)
    def test_reconnect_disarms(self):
        d=MockFrame(); d.set_physical_arm(True); d.connect(FRAME); self.assertFalse(d.physical_arm.is_set())

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class HardwareUI(unittest.TestCase):
    def test_actual_desktop_and_companion_action(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root}):
            a=App();a.update();a.auto.set(False)
            try:
                d=MockFrame();a.device=d;a.snap=d.snapshot();a.online=True;a.last_readback=time.monotonic();a.restore_profile(d.sn);a.groups=[make_group('All three','pairs',[1,2,3],a.snap)];a.render(True)
                self.assertFalse(a.armed.get());self.assertTrue(a.arm_toggle.enabled);self.assertIn('FRAME WRITES',a.arm_toggle.caption);self.assertFalse(a.all_bu.enabled)
                a.arm_toggle.invoke();self.assertTrue(d.physical_arm.is_set());self.assertTrue(a.all_bu.enabled);a.all_bu.invoke()
                def wait():
                    deadline=time.monotonic()+5
                    def check():
                        if not a.busy or time.monotonic()>=deadline:a.quit()
                        else:a.after(20,check)
                    a.after(20,check);a.mainloop();self.assertFalse(a.busy)
                wait();self.assertEqual(len(d.writes),1);self.assertEqual(a.bridge.status['global_state'],'BACKUP')
                a.companion_toggle.invoke();self.assertTrue(a.bridge.status['ready'])
                a.bridge.queue.put(('job','all','MAIN',a.bridge.status['context']));a.remote_tick();wait();self.assertEqual(len(d.writes),2);self.assertEqual(a.bridge.status['global_state'],'MAIN');self.assertEqual(a.bridge.jobs['job']['state'],'confirmed')
                old_context=a.bridge.status['context'];a.arm_toggle.invoke();self.assertFalse(d.physical_arm.is_set());self.assertFalse(a.bridge.status['ready']);a.arm_toggle.invoke();self.assertNotEqual(a.bridge.status['context'],old_context)
                a.bridge.queue.put(('old','all','BACKUP',old_context));a.remote_tick();self.assertEqual(a.bridge.jobs['old']['state'],'failed');self.assertEqual(len(d.writes),2)
            finally:a.close()

import os,tempfile,time,unittest,json
from unittest.mock import patch,Mock
from types import SimpleNamespace
from app import App
from groups import make_group,save,load,config_path
from q8_core import demo_snapshot

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class DemoIsolationTest(unittest.TestCase):
    def test_legacy_demo_groups_hidden_and_real_groups_preserved(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root}):
            s=demo_snapshot(); demo=make_group('Old demo','pairs',[1],s); live=make_group('Wall','pairs',[2],s)
            data={'version':1,'devices':{'demo':{'maps':{},'groups':[demo]},'virtual-test':{'maps':{},'groups':[live]}}}; save(config_path(),data)
            a=App();a.update()
            try:
                self.assertEqual(a.groups,[]); self.assertEqual(a.bridge.status['groups'],[]); self.assertFalse(a.bridge.status['online']); self.assertEqual(str(a.save_group_button.cget('state')),'disabled')
                a.remote_enabled.set(True);a.armed.set(True);self.assertFalse(a.bridge.status['ready']);self.assertEqual(a.bridge.status['global_state'],'OFFLINE')
                with patch('app.simpledialog.askstring') as ask:a.save_group();ask.assert_not_called()
                a.persist();self.assertEqual(load(config_path()),data)
                a.device=SimpleNamespace(sn='virtual-test');a.online=True;a.last_readback=time.monotonic();a.restore_profile('virtual-test');a.render(True)
                self.assertEqual(a.groups,[live]);self.assertEqual(a.bridge.status['groups'][0]['id'],live['id']);self.assertEqual(str(a.save_group_button.cget('state')),'normal')
                with patch('app.simpledialog.askstring',return_value='New group'):a.save_group()
                self.assertEqual(len(a.groups),2);self.assertEqual(len(a.bridge.status['groups']),2)
                a.demo();self.assertEqual(a.groups,[]);self.assertEqual(a.bridge.status['groups'],[]);self.assertEqual(load(config_path())['devices']['demo']['groups'],[demo]);self.assertEqual(len(load(config_path())['devices']['virtual-test']['groups']),2)
            finally:a.close()
    def test_offline_and_stale_cannot_save(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root}):
            a=App();a.update()
            try:
                a.device=SimpleNamespace(sn='virtual-test');a.restore_profile('virtual-test');a.online=False;a.publish()
                self.assertEqual(str(a.save_group_button.cget('state')),'disabled')
                with patch('app.simpledialog.askstring') as ask:a.save_group();ask.assert_not_called()
                a.online=True;a.last_readback=time.monotonic()-16;a.publish();self.assertEqual(str(a.save_group_button.cget('state')),'disabled')
                with patch('app.simpledialog.askstring') as ask:a.save_group();ask.assert_not_called()
                a.last_readback=time.monotonic();a.publish();self.assertEqual(str(a.save_group_button.cget('state')),'normal')
            finally:a.close()
    def test_demo_queue_cannot_execute(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root}):
            a=App();a.update()
            try:
                a.remote_enabled.set(True);a.armed.set(True);a.bridge.queue.put(('oldjob','all','MAIN',f'{a.context}:{a.generation}'))
                with patch.object(a,'group_switch') as switch:a.remote_tick();switch.assert_not_called()
                self.assertEqual(a.bridge.jobs['oldjob']['state'],'failed')
            finally:a.close()

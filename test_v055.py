import unittest, queue, time
from types import SimpleNamespace
from unittest.mock import Mock
from app import App
from remote import Bridge
from q8_core import demo_snapshot
from groups import make_group

class RefreshQueueTest(unittest.TestCase):
    def fixture(self):
        snap=demo_snapshot(); f=SimpleNamespace(device=SimpleNamespace(sn="virtual-test"),last_readback=time.monotonic(),online=True,busy=True,polling=True,armed=Mock(),remote_enabled=Mock(),bridge=Bridge(0),context='virtual-test',generation=1,snap=snap,groups=[make_group('wall','pairs',[1],snap)],grab_current=lambda:None,after=Mock(),log=Mock(),group_switch=Mock())
        f.armed.get.return_value=True;f.remote_enabled.get.return_value=True;f.publish=lambda:App.publish(f);f.remote_tick=lambda:App.remote_tick(f);return f
    def test_read_only_poll_does_not_drop_remote_job(self):
        f=self.fixture();f.publish();self.assertTrue(f.bridge.status['ready']);f.bridge.queue.put(('job','all','BACKUP','virtual-test:1'));App.remote_tick(f);self.assertEqual(f.bridge.queue.qsize(),1);f.group_switch.assert_not_called();f.busy=False;f.polling=False;App.remote_tick(f);f.group_switch.assert_called_once_with('all','BACKUP','job')
    def test_real_stale_state_remains_unready(self):
        f=self.fixture();f.last_readback-=16;f.publish();self.assertFalse(f.bridge.status['feedback_fresh']);self.assertFalse(f.bridge.status['ready']);self.assertEqual(f.bridge.status['not_ready_reason'],'Readback stale')
    def test_disarmed_queued_switch_is_not_executed(self):
        f=self.fixture();f.busy=False;f.polling=False;f.armed.get.return_value=False;f.bridge.queue.put(('job','all','MAIN','virtual-test:1'));App.remote_tick(f);f.group_switch.assert_not_called();self.assertEqual(f.bridge.jobs['job']['state'],'failed')

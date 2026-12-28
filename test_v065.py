import unittest, os, tempfile, time
from unittest.mock import Mock,patch
from types import SimpleNamespace
from q8_core import Device, select_device, demo_snapshot, BASE, BACKUP
from app import App

FRAME={'SN':'Q8-physical-test','modelId':29974,'deviceName':'Test frame','ip':'192.168.50.15','protocols':[{'linkType':'http','port':8000}]}
VIRTUAL={'SN':'virtual-test','modelId':0,'ip':'192.168.50.14','protocols':[{'linkType':'http','port':8000}]}
class PhysicalDiscovery(unittest.TestCase):
    def test_discovery_includes_physical_q8_and_virtual(self):
        d=Device(); d.request=Mock(return_value={'data':{'list':[FRAME,VIRTUAL,{'SN':'other','modelId':28944}]}})
        self.assertEqual(d.discover('192.168.50.15'),[FRAME,VIRTUAL]); self.assertEqual(select_device([FRAME,VIRTUAL],d.host),FRAME)
    def test_fallback_when_client_type_rejected(self):
        d=Device(); d.request=Mock(side_effect=[RuntimeError('unsupported'),{'data':{'list':[FRAME]}}]); self.assertEqual(d.discover('192.168.50.15'),[FRAME]); self.assertEqual(d.request.call_count,2)
    def test_connect_physical_get_only(self):
        d=Device(); d.host=FRAME['ip']; d.request=Mock(return_value={'data':{'sn':FRAME['SN'],'startTime':'test'}}); d.snapshot=Mock(return_value=demo_snapshot()); self.assertEqual(d.connect(FRAME),demo_snapshot()); self.assertEqual(d.sn,FRAME['SN']); self.assertEqual(d.name,'Test frame')
        d.request.reset_mock(); d.snapshot.reset_mock()
        with self.assertRaisesRegex(ValueError,'read-only'):d.switch('pairs',[1],'BACKUP')
        with self.assertRaisesRegex(ValueError,'write guard'):d.api(BACKUP,'PUT',{})
        d.request.assert_not_called(); d.snapshot.assert_not_called()
    def test_identity_mismatch_rejected(self):
        d=Device();d.host=FRAME['ip']; d.request=Mock(return_value={'data':{'sn':'virtual-other','startTime':'test'}})
        with self.assertRaisesRegex(ValueError,'serial mismatch'):d.connect(FRAME)
        self.assertIsNone(d.sn);self.assertIsNone(d.auth)
    def test_ambiguous_devices_not_selected(self):
        with self.assertRaisesRegex(ValueError,'Multiple devices'):select_device([FRAME,VIRTUAL],'192.168.50.99')
    def test_virtual_connection_still_supported(self):
        d=Device();d.host=VIRTUAL['ip'];d.request=Mock(return_value={'data':{'sn':VIRTUAL['SN'],'startTime':'test'}});d.snapshot=Mock(return_value=demo_snapshot());d.connect(VIRTUAL);d.api(BACKUP,'PUT',{});self.assertEqual(d.request.call_args.args[1],'PUT')

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class PhysicalUI(unittest.TestCase):
    def test_physical_disarms_ui_and_remote(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root}):
            a=App();a.update()
            try:
                a.device=SimpleNamespace(sn=FRAME['SN'],name=FRAME['deviceName']);a.online=True;a.last_readback=time.monotonic();a.restore_profile(a.device.sn);a.armed.set(True);a.remote_enabled.set(True);a.render(True)
                self.assertFalse(a.armed.get());self.assertFalse(a.arm_toggle.enabled);self.assertFalse(a.bridge.status['ready']);self.assertEqual(a.bridge.status['not_ready_reason'],'Frame writes disarmed');self.assertFalse(a.all_main.enabled)
                with self.assertRaisesRegex(ValueError,'verified native'):a.execute('pairs',[1],'MAIN')
                self.assertIn('Test frame',a.connection_status());self.assertIn('READ ONLY',a.connection_status())
            finally:a.close()

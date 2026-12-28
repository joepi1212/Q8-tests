import os,tempfile,unittest
from unittest.mock import patch
from app import App,GREEN,RED

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class QuickControlsTest(unittest.TestCase):
    def test_toggles_visible_disarmed_and_published(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root}):
            a=App();a.update()
            try:
                self.assertEqual(a.settings_window.state(),'withdrawn')
                for widget in (a.arm_toggle,a.companion_toggle,a.companion_setup_button):
                    self.assertTrue(widget.winfo_ismapped())
                for widget in (a.arm_toggle,a.companion_toggle):
                    self.assertEqual(widget.color,RED);self.assertTrue(widget.caption.endswith('OFF'))
                a.arm_toggle.invoke();self.assertTrue(a.armed.get());self.assertEqual(a.arm_toggle.color,GREEN)
                a.companion_toggle.invoke();self.assertTrue(a.remote_enabled.get());self.assertEqual(a.companion_toggle.color,GREEN)
                self.assertTrue(a.bridge.status['remote_enabled'])
                a.arm_toggle.invoke();self.assertFalse(a.armed.get());self.assertEqual(a.arm_toggle.color,RED)
                a.companion_toggle.invoke();self.assertFalse(a.remote_enabled.get());self.assertEqual(a.companion_toggle.color,RED)
                self.assertFalse(a.bridge.status['remote_enabled'])
            finally:a.close()
    def test_programmatic_disarm_and_operator_mirror(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root}):
            a=App();a.update()
            try:
                a.open_operator();a.update()
                a.armed.set(True);self.assertEqual(a.arm_toggle.color,GREEN)
                a.armed.set(False);self.assertEqual(a.arm_toggle.color,RED)
                a.remote_enabled.set(True);self.assertEqual(a.companion_toggle.color,GREEN)
                a.demo();self.assertEqual(a.companion_toggle.color,RED);self.assertEqual(a.arm_toggle.color,RED)
            finally:a.close()

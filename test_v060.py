import os,tempfile,unittest
from unittest.mock import patch
from app import App,Pill
from groups import make_group,group_state

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class RedesignedInterfaceTest(unittest.TestCase):
    def test_settings_and_group_controls(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root}):
            a=App(); a.update()
            try:
                self.assertEqual(a.settings_window.state(),'withdrawn')
                a.open_settings();a.update();self.assertEqual(a.settings_window.state(),'normal')
                a.settings_window.withdraw();a.groups=[make_group('Wall','pairs',[1,2],a.snap)];a.render_groups();a.update()
                self.assertTrue(a.all_bu.enabled);a.all_bu.invoke();self.assertEqual(group_state(a.snap,a.groups[0]),'BACKUP')
                a.all_main.invoke();self.assertEqual(group_state(a.snap,a.groups[0]),'MAIN')
                a.all_toggle.invoke();self.assertEqual(group_state(a.snap,a.groups[0]),'BACKUP')
                a.groups=[];a.render_groups();self.assertFalse(a.all_main.enabled)
            finally:a.close()

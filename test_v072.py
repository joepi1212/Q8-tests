import copy, os, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
from test_v066 import MockFrame
from app import App

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class BackupUI(unittest.TestCase):
    def test_main_window_scroll_and_confirmed_backup_color(self):
        from app import BACKUP_RED,GREEN
        from groups import make_group
        from q8_core import backup_payload
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp}):
            a=App();a.auto.set(False);a.geometry('720x500');a.update()
            try:
                self.assertEqual(a.switch_tab.caption,'Backups')
                self.assertFalse(hasattr(a,"mvr_button"));a.audio_button.invoke();a.update();self.assertTrue(a.audio_tab.winfo_ismapped());a.update_idletasks();a.layout_page();a.update_idletasks()
                self.assertLess(a.page_canvas.yview()[1],1.0)
                a.page_canvas.yview_moveto(1);a.update_idletasks();self.assertAlmostEqual(a.page_canvas.yview()[1],1.0)
                a.switch_tab.invoke();a.update();d=MockFrame();a.device=d;a.snap=d.snapshot();a.online=True;a.last_readback=time.monotonic();a.groups=[make_group('Test','pairs',[1,2],a.snap)];a.render(True)
                self.assertEqual(a.all_main.color,GREEN);self.assertNotEqual(a.all_bu.color,BACKUP_RED)
                a.snap['backup']=backup_payload(a.snap['backup'],[1,2],'BACKUP');a.render_groups();self.assertEqual(a.all_bu.color,BACKUP_RED);self.assertNotEqual(a.all_main.color,GREEN);self.assertFalse(a.all_bu.enabled)
                a.last_readback=time.monotonic()-30;a.render_groups();self.assertNotEqual(a.all_bu.color,BACKUP_RED)
            finally:a.close()


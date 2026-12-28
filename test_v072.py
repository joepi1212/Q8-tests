import copy, os, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
from test_v071 import Frame
from app import App
import physical_mvr as pm

class Capture(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name);self.d=Frame();self.d.set_physical_arm(False);self.q={'action':'capture','screen':4096,'project':'Show','name':'Wide'}
    def test_disarmed_capture_and_reload(self):
        before=copy.deepcopy(self.d.data);pm.operate(self.d,self.root,self.q)
        p=pm.load(self.root)['presets'][0];self.assertEqual(p['name'],'Wide');self.assertEqual(p['layers'],pm.target_layers(before,4096));self.assertEqual(self.d.data,before);self.assertFalse(self.d.mvr_writes);self.assertFalse(self.d.writes);self.assertFalse(self.d.physical_arm.is_set())
        pm.operate(self.d,self.root,dict(self.q,screen=4097,name='Second'));self.assertEqual([p['screen'] for p in pm.load(self.root)['presets']],[4096,4097])
        with self.assertRaises(ValueError):pm.operate(self.d,self.root,dict(self.q,action='recall',id=p['id']))
    def test_unsupported_windows_are_saved_without_enabling_recall(self):
        pm.target_layers(self.d.data,4096)[0]['enable']=0
        pm.operate(self.d,self.root,self.q);p=pm.load(self.root)['presets'][0];self.assertTrue(pm.recall_limitation(p,4096));self.assertEqual(p['layers'],pm.target_layers(self.d.data,4096));self.d.set_physical_arm(True)
        with self.assertRaises(ValueError):pm.operate(self.d,self.root,dict(self.q,action='recall',id=p['id']))
        self.assertFalse(self.d.mvr_writes)
    def test_empty_bank_rejected(self):
        self.d.data['layers']=pm.target_layers(self.d.data,4097)
        with self.assertRaisesRegex(ValueError,'No MVR windows'):pm.operate(self.d,self.root,self.q)
        self.assertFalse((self.root/'state.json').exists())
    def test_reboot_rejected_before_save(self):
        self.d.boot='restarted'
        with self.assertRaisesRegex(ValueError,'identity or boot'):pm.operate(self.d,self.root,self.q)
        self.assertFalse((self.root/'state.json').exists())

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class CaptureUI(unittest.TestCase):
    def test_disarmed_capture_prompts_project_and_survives_stale_dialog(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp}):
            a=App();a.auto.set(False);a.update()
            try:
                d=Frame();d.set_physical_arm(False);a.device=d;a.snap=d.snapshot();a.online=True;a.last_readback=time.monotonic();a.mvr_button.invoke();a.update();m=a.mvr_tab
                self.assertFalse(a.armed.get());self.assertTrue(m.ready('capture',allow_stale=True,allow_no_project=True));self.assertFalse(m.ready())
                b=next(b for b,s,act in m.action_buttons if s==4096 and act=='capture');self.assertEqual(str(b.cget('state')),'normal')
                answers=iter(['My Show','Saved Layout'])
                def prompt(*args,**kwargs):
                    a.last_readback=time.monotonic()-40
                    return next(answers)
                def run(task,done,**kwargs):
                    val=task();a.last_readback=time.monotonic();done(val)
                with patch('mvr_tab.simpledialog.askstring',side_effect=prompt),patch.object(a,'run',side_effect=run):b.invoke()
                self.assertEqual(pm.load(m.bank_directory())['presets'][0]['name'],'Saved Layout');self.assertIn('MVR 1 capture completed',m.notice.get());self.assertFalse(d.mvr_writes);self.assertFalse(a.armed.get())
                self.assertEqual(m.project.get(),'My Show')
            finally:a.close()
    def test_main_window_scroll_and_confirmed_backup_color(self):
        from app import BACKUP_RED,GREEN
        from groups import make_group
        from q8_core import backup_payload
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp}):
            a=App();a.auto.set(False);a.geometry('720x500');a.update()
            try:
                self.assertEqual(a.switch_tab.caption,'Backups')
                a.mvr_button.invoke();a.update_idletasks();a.layout_page();a.update_idletasks()
                self.assertLess(a.page_canvas.yview()[1],1.0)
                a.page_canvas.yview_moveto(1);a.update_idletasks();self.assertAlmostEqual(a.page_canvas.yview()[1],1.0)
                a.switch_tab.invoke();a.update();d=Frame();a.device=d;a.snap=d.snapshot();a.online=True;a.last_readback=time.monotonic();a.groups=[make_group('Test','pairs',[1,2],a.snap)];a.render(True)
                self.assertEqual(a.all_main.color,GREEN);self.assertNotEqual(a.all_bu.color,BACKUP_RED)
                a.snap['backup']=backup_payload(a.snap['backup'],[1,2],'BACKUP');a.render_groups();self.assertEqual(a.all_bu.color,BACKUP_RED);self.assertNotEqual(a.all_main.color,GREEN);self.assertFalse(a.all_bu.enabled)
                a.last_readback=time.monotonic()-30;a.render_groups();self.assertNotEqual(a.all_bu.color,BACKUP_RED)
            finally:a.close()

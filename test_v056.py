import os, tempfile, unittest, time, copy
from unittest.mock import patch
from types import SimpleNamespace
from app import App
from q8_core import demo_snapshot
from groups import make_group

class LocalQueueTest(unittest.TestCase):
    def test_one_local_press_queued_during_poll(self):
        messages=[]
        a=SimpleNamespace(polling=True,local_pending=None,generation=5,log=messages.append)
        f=lambda:None
        self.assertTrue(App.defer_local(a,f)); self.assertEqual(a.local_pending,(5,f))
        self.assertTrue(App.defer_local(a,lambda:None)); self.assertEqual(a.local_pending,(5,f))
        a.polling=False; self.assertFalse(App.defer_local(a,f))

@unittest.skipUnless(os.environ.get('DISPLAY'),'requires desktop display')
class StablePanelTest(unittest.TestCase):
    def test_idle_refresh_preserves_widgets_and_queued_press(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,{'LOCALAPPDATA':root}):
            a=App();a.withdraw()
            try:
                a.groups=[make_group('LED wall','pairs',[1,2],a.snap)];a.render_groups();a.open_operator();a.update()
                widgets=tuple(a.group_frame.winfo_children()); op=tuple(a.operator_frame.winfo_children())
                callbacks=[]
                a.run(lambda:copy.deepcopy(a.snap),lambda s:setattr(a,'snap',s),polling=True,quiet=True)
                self.assertTrue(a.defer_local(lambda:callbacks.append('switch')))
                a.render_groups();self.assertEqual(tuple(a.group_frame.winfo_children()),widgets);self.assertEqual(tuple(a.operator_frame.winfo_children()),op)
                deadline=time.monotonic()+3
                def check():
                    if (not a.busy and callbacks) or time.monotonic()>=deadline:a.quit()
                    else:a.after(20,check)
                a.after(20,check);a.mainloop()
                self.assertEqual(callbacks,['switch']);self.assertEqual(tuple(a.group_frame.winfo_children()),widgets);self.assertEqual(tuple(a.operator_frame.winfo_children()),op)
            finally:a.close()

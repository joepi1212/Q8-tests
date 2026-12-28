import os,tempfile,unittest
from unittest.mock import patch
from app import App

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires desktop display')
class MainDiscoveryTest(unittest.TestCase):
    def test_discovery_visible_and_wired(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root}):
            a=App();a.update()
            try:
                self.assertEqual(a.settings_window.state(),'withdrawn')
                self.assertTrue(a.host_entry.winfo_ismapped());self.assertTrue(a.connectbtn.winfo_ismapped())
                self.assertEqual(a.connectbtn.caption,'Connect frame')
                self.assertLess(a.companion_setup_button.winfo_width(),100)
                a.host_entry.set('192.168.50.14');self.assertEqual(a.host.get(),'192.168.50.14')
                with patch.object(a,'connect') as connect:
                    a.connectbtn.invoke();connect.assert_called_once_with()
                a.companion_setup_button.invoke();a.update()
                self.assertTrue(any(w.winfo_exists() and w.title()=='Companion HTTP setup' for w in a.winfo_children() if hasattr(w,'title')))
            finally:a.close()
    def test_discovery_queues_during_readback(self):
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{'LOCALAPPDATA':root}):
            a=App();a.update()
            try:
                a.armed.set(True);a.busy=True;a.polling=True
                with patch.object(a,'connect') as connect:
                    a.connectbtn.invoke();connect.assert_not_called();self.assertTrue(a.armed.get())
                    generation,callback=a.local_pending;self.assertEqual(generation,a.generation)
                    a.local_pending=None;a.busy=False;a.polling=False;callback();connect.assert_called_once_with()
            finally:a.close()

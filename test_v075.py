import os,time,tempfile,unittest
from types import SimpleNamespace
from unittest.mock import patch,MagicMock
from test_audio_inventory import fixture
from test_v074 import sap
from audio_discovery import parse_sap

@unittest.skipUnless(os.environ.get('DISPLAY') or os.name=='nt','requires display')
class MeterVisibilityTests(unittest.TestCase):
    def test_input_bars_without_streams_and_stale_removal(self):
        from app import App
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp}):
            a=App();a.auto.set(False)
            try:
                a.update();t=a.audio_tab;a.snap={'interfaces':[fixture(),fixture('Dante RX')]};a.device=SimpleNamespace(host='192.168.0.176',sn='test',name='Q8');a.online=True;a.last_readback=time.monotonic();t.update_inventory()
                self.assertEqual(len(t.inventory_bars),4);self.assertFalse(t.panels)
                for cv in t.inventory_bars:
                    self.assertEqual(len(cv.find_all()),30);self.assertTrue(all(cv.itemcget(i,'fill')=='#414963' for i in cv.find_all()))
                self.assertEqual(sum(getattr(w,'cget',lambda x:None)('text')=='N/A • no samples' for w in t.inv_body.winfo_children() if w.winfo_class()=='Label'),4)
                a.last_readback-=20;t.update_inventory();self.assertFalse(t.inventory_bars)
            finally:a.device=None;a.close()
    def test_auto_monitor_opt_in_and_stop(self):
        from app import App
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'APPDATA':tmp,'LOCALAPPDATA':tmp}):
            a=App();a.auto.set(False)
            try:
                a.update();t=a.audio_tab;s=parse_sap(sap()).stream;t.choices=[(s,1,False,'Announced'),(s,1,False,'Imported')]
                with patch.object(t,'add_choice') as add:
                    self.assertFalse(t.auto_monitor.get());t.auto_monitor.set(True);t.auto_changed();t.auto_add();add.assert_called_once_with(t.choices[0]);t.stop();self.assertFalse(t.auto_monitor.get())
            finally:a.close()

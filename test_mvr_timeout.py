"""Offline MVR timeout regressions. No Tk display or Q8 required."""
import queue
import subprocess
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import Mock, patch

from app import App
from mvr_tab import MVRTab, request_engine


class HelperTimeoutTests(unittest.TestCase):
    def test_real_stalled_process_is_reaped(self):
        children = []
        original = subprocess.Popen

        def track(*args, **kwargs):
            child = original(*args, **kwargs)
            children.append(child)
            return child

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'stalled.py'
            script.write_text('import time; time.sleep(10)', encoding='utf-8')
            with patch('mvr_tab.ENGINE_TIMEOUT_SECONDS', 0.3), patch(
                'subprocess.Popen', side_effect=track
            ):
                with self.assertRaisesRegex(RuntimeError, 'timed out'):
                    request_engine({}, script, sys.executable)
            self.assertEqual(len(children), 1)
            self.assertIsNotNone(children[0].returncode)

    def test_valid_response(self):
        with patch('mvr_tab.subprocess.run') as run:
            run.return_value = subprocess.CompletedProcess([], 0, '{"ok":true}')
            self.assertEqual(request_engine({}, '.', sys.executable), {'ok': True})
            self.assertEqual(run.call_args.kwargs['timeout'], 15)

    def test_timeout_releases_controller_and_allows_close(self):
        for jid in (None, 'job1'):
            with self.subTest(jid=jid):
                callbacks = queue.Queue()
                app = Mock(busy=False, polling=False, online=True)
                app.after.side_effect = lambda delay, cb: callbacks.put(cb)
                app.run = partial(App.run, app)
                app.tk.splitlist.return_value = ()
                app.device.api.return_value = {'data': {'sn': 'sim', 'startTime': 1}}
                app.device.sn = 'sim'
                app.device.port = 8088
                app.device.auth = 'private-token'
                tab = app.mvr_tab
                tab.app = app
                tab.project.get.return_value = 'Test'
                tab.operation_failed = partial(MVRTab.operation_failed, tab)
                timeout = subprocess.TimeoutExpired('helper', 15, output=b'private-token')
                with patch('mvr_tab.is_physical_q8', return_value=False), \
                     patch('q8_core.token', return_value=app.device.auth), \
                     patch('mvr_tab.Path.is_file', return_value=True), \
                     patch('mvr_tab.subprocess.run', side_effect=timeout) as run, \
                     patch('app.messagebox.showerror') as error, \
                     patch('app.messagebox.showinfo') as info:
                    MVRTab.action(tab, 4096, 'recall', {'id': 'one'}, jid)
                    self.assertTrue(app.busy and tab.in_progress)
                    App.close(app)
                    info.assert_called_once()
                    app.destroy.assert_not_called()
                    callbacks.get(timeout=5)()
                    run.assert_called_once()
                    self.assertFalse(app.busy)
                    self.assertFalse(tab.in_progress)
                    self.assertFalse(app.online)
                    app.armed.set.assert_called_with(False)
                    message = tab.notice.set.call_args.args[0]
                    self.assertIn('timed out', message)
                    self.assertNotIn(app.device.auth, message)
                    app.bridge.complete.assert_called_once_with(jid, 'failed', message)
                    self.assertEqual(error.call_count, int(jid is None))
                    app.device.snapshot.assert_not_called()
                    App.close(app)
                    app.destroy.assert_called_once()

"""Exercise stale Companion commands without a desktop or frame."""
import json
import queue
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import test_v055
from app import App
from remote import Bridge, QUEUE_SECONDS


class ExpiryTests(unittest.TestCase):
    def setUp(self):
        self.app = test_v055.RefreshQueueTest().fixture()
        self.bridge = self.app.bridge
        self.clock = Mock()
        self.clock.monotonic.return_value = 30.0
        self.clock.time.return_value = 1700000000
        clock_patch = patch('remote.time', self.clock)
        clock_patch.start()
        self.addCleanup(clock_patch.stop)
        self.app.publish()

    def http(self, path, deadline=None):
        if not self.bridge.server:
            self.bridge.start()
            self.addCleanup(self.bridge.stop)
        headers = {'Authorization': 'Bearer ' + self.bridge.token}
        if deadline is not None:
            headers['X-Q8-Deadline-Ms'] = str(deadline)
        req = Request(f'http://127.0.0.1:{self.bridge.port}/api/v1/' + path,
                      headers=headers, method='GET' if path.startswith('jobs/') else 'POST')
        try:
            response = urlopen(req, timeout=3)
        except HTTPError as e:
            response = e
        with response:
            return response.code, json.load(response)

    def test_modal_drops_group_and_recall_even_after_dialog_closes(self):
        a = self.app
        pid = 'a' * 32
        a.mvr_tab = Mock()
        a.mvr_tab.remote_state.return_value = ([{'id': pid}], 'bank')
        a.publish()
        jobs = []
        for path in ('groups/all/toggle', 'mvr/' + pid + '/recall'):
            code, data = self.http(path)
            self.assertEqual(code, 202)
            jobs.append(data['job'])
        a.polling = a.busy = False
        a.grab_current = lambda: object()
        a.remote_tick()
        self.clock.monotonic.return_value += QUEUE_SECONDS
        a.remote_tick()
        a.grab_current = lambda: None
        a.remote_tick()
        a.group_switch.assert_not_called()
        a.mvr_tab.remote_recall.assert_not_called()
        for job in jobs:
            code, data = self.http('jobs/' + job)
            self.assertEqual((code, data['state']), (200, 'failed'))
            self.assertIn('expired', data['detail'])

    def test_http_expires_without_tk_and_keeps_fresh_job(self):
        _, fresh = self.http('groups/all/main', 1700000090000)
        _, short = self.http('groups/all/backup', 1700000000200)
        self.clock.monotonic.return_value += 0.3
        self.assertEqual(self.http('jobs/' + short['job'])[1]['state'], 'failed')
        self.assertEqual(self.bridge.queue.qsize(), 1)
        self.clock.monotonic.return_value += 1.3
        self.assertEqual(self.http('jobs/' + fresh['job'])[1]['state'], 'failed')
        self.assertTrue(self.bridge.queue.empty())

    def test_late_or_invalid_post_rejected(self):
        for value, code in [('invalid', 400), (1699999999999, 408)]:
            self.assertEqual(self.http('groups/all/main', value)[0], code)
        self.assertTrue(self.bridge.queue.empty())

    def test_worker_cannot_start_after_deadline(self):
        b = self.bridge
        b.queue.put(('one', 'all', 'MAIN', 'frame'))
        b.queue.get_nowait()
        self.clock.monotonic.return_value += 2
        callbacks = queue.Queue()
        a = Mock(bridge=b, busy=False)
        a.after.side_effect = lambda ms, cb: callbacks.put(cb)
        task, cleanup = Mock(), Mock()
        App.run(a, task, Mock(), jid='one', on_error=cleanup)
        callbacks.get(timeout=3)()
        task.assert_not_called()
        cleanup.assert_called_once()
        self.assertFalse(a.busy)
        self.assertEqual(b.jobs['one']['state'], 'failed')

    def test_running_command_never_expires_or_restarts(self):
        b = self.bridge
        b.queue.put(('one', 'all', 'MAIN', 'frame'))
        b.queue.get_nowait()
        self.assertTrue(b.begin('one'))
        self.clock.monotonic.return_value += 95
        b.expire()
        self.assertFalse(b.begin('one'))
        self.assertEqual(b.jobs['one']['state'], 'running')
        b.complete('one', 'confirmed')
        self.assertEqual(b.jobs['one']['state'], 'confirmed')

    def test_expired_backlog_releases_capacity(self):
        b = self.bridge
        for n in range(16):
            b.queue.put((str(n), 'all', 'MAIN', 'frame'))
        with self.assertRaises(queue.Full):
            b.queue.put_nowait(('extra', 'all', 'MAIN', 'frame'))
        self.clock.monotonic.return_value += 2
        b.queue.put(('fresh', 'all', 'MAIN', 'frame'))
        self.assertEqual(b.queue.get_nowait()[0], 'fresh')
        self.assertTrue(b.queue.empty())

"""Offline checks for the shared display and Companion state cache."""
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from mvr_tab import MVRTab, StateCache, read_state
import physical_mvr as pm
from test_v071 import Frame


class CacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'state.json'
        self.cache = StateCache()

    def save(self, name):
        pm.save(self.root, {'presets': [{'name': name}], 'localRecovery': {}})

    def read_name(self):
        return self.cache.read(self.root)['presets'][0]['name']

    def test_missing_create_delete_recreate(self):
        self.assertEqual(self.cache.read(self.root)['presets'], [])
        self.assertFalse(self.path.exists())
        self.save('A')
        self.assertEqual(self.read_name(), 'A')
        self.path.unlink()
        self.assertEqual(self.cache.read(self.root)['presets'], [])
        self.save('B')
        self.assertEqual(self.read_name(), 'B')

    def test_same_size_in_place_edit(self):
        self.save('A')
        stamp = self.path.stat().st_mtime_ns
        with patch('mvr_tab.read_state', wraps=read_state) as read:
            self.assertEqual(self.read_name(), 'A')
            text = self.path.read_text(encoding='utf-8')
            self.path.write_text(text.replace('"A"', '"B"'), encoding='utf-8')
            os.utime(self.path, ns=(stamp, stamp + 2_000_000_000))
            for _ in range(10):
                self.assertEqual(self.read_name(), 'B')
            self.assertEqual(read.call_count, 2)

    def test_atomic_replacement_same_timestamp(self):
        self.save('A')
        stamp = self.path.stat().st_mtime_ns
        self.assertEqual(self.read_name(), 'A')
        self.save('B')
        os.utime(self.path, ns=(stamp, stamp))
        self.assertEqual(self.read_name(), 'B')

    def test_different_bank_same_timestamp(self):
        self.save('A')
        stamp = self.path.stat().st_mtime_ns
        other = self.root / 'second'
        pm.save(other, {'presets': [{'name':'B'}], 'localRecovery':{}})
        os.utime(other / 'state.json', ns=(stamp, stamp))
        self.assertEqual(self.read_name(), 'A')
        self.assertEqual(self.cache.read(other)['presets'][0]['name'], 'B')
        self.assertEqual(self.read_name(), 'A')

    def test_bad_json_hidden_until_repaired(self):
        self.save('A')
        self.assertEqual(self.read_name(), 'A')
        self.path.write_text('{', encoding='utf-8')
        with patch('mvr_tab.read_state', wraps=read_state) as read:
            for _ in range(5):
                with self.assertRaises(ValueError):
                    self.read_name()
            read.assert_called_once()
            self.save('Fixed')
            self.assertEqual(self.read_name(), 'Fixed')

    def test_replacement_while_reading(self):
        self.save('A')
        def replace(directory):
            data = read_state(directory)
            if data['presets'][0]['name'] == 'A':
                self.save('Updated')
            return data
        with patch('mvr_tab.read_state', side_effect=replace):
            self.assertEqual(self.read_name(), 'Updated')

    def test_live_feedback_uses_one_parse_and_rechecks_layout(self):
        device = Frame()
        pm.operate(device, self.root, dict(action='capture', screen=4096,
                                          project='Test', name='Wide'))
        app = SimpleNamespace(device=device, online=True, snap=device.snapshot(),
                              last_readback=time.monotonic())
        tab = SimpleNamespace(app=app, last_device=device.sn, state_cache=self.cache,
                              project=Mock(), bank_directory=lambda:self.root,
                              bank_scope=lambda:pm.scope(device))
        tab.live = lambda: MVRTab.live(tab)
        tab.project.get.return_value = 'Test'
        with patch('mvr_tab.json.loads', wraps=json.loads) as parse:
            for _ in range(100):
                rows, _ = MVRTab.remote_state(tab)
                self.assertTrue(rows[0]['match'])
            pm.target_layers(app.snap,4096)[0]['window']['x'] += 10
            self.assertFalse(MVRTab.remote_state(tab)[0][0]['match'])
            tab.project.get.return_value = 'Other'
            self.assertEqual(MVRTab.remote_state(tab)[0], [])
            app.online = False
            self.assertEqual(MVRTab.remote_state(tab), ([], None))
            parse.assert_called_once()

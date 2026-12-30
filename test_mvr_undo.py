"""Physical MVR recovery tests with the offline Q8 frame fixture."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import physical_mvr as pm
from test_v071 import Frame


class UndoProtection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / 'state.json'
        self.frame = Frame()
        self.query = dict(screen=4096, project='Show', name='Wide')
        self.run_action('capture')
        self.query['id'] = pm.load(self.root)['presets'][0]['id']

    def run_action(self, action):
        return pm.operate(self.frame, self.root, dict(self.query, action=action))

    def move(self):
        pm.target_layers(self.frame.data, 4096)[0]['window']['x'] += 10

    def assert_no_change(self, action):
        previous = self.state.read_bytes()
        writes = list(self.frame.mvr_writes)
        with patch.object(pm, 'save', wraps=pm.save) as save:
            self.run_action(action)
            save.assert_not_called()
        self.assertEqual(self.state.read_bytes(), previous)
        self.assertEqual(self.frame.mvr_writes, writes)

    def test_repeat_recall_then_undo_restores_original_layout(self):
        self.move()
        original = copy.deepcopy(self.frame.data)
        self.run_action('recall')
        self.assertEqual(len(self.frame.mvr_writes), 1)
        self.assert_no_change('recall')
        self.run_action('undo')
        self.assertEqual(self.frame.data, original)

    def test_matching_recall_does_not_create_undo(self):
        self.assert_no_change('recall')
        self.assertEqual(pm.load(self.root)['localRecovery'], {})

    def test_already_restored_undo_keeps_snapshot(self):
        self.move()
        self.run_action('recall')
        self.move()
        self.assert_no_change('undo')

    def test_layout_reaches_target_before_first_write(self):
        before = self.frame.snapshot()
        self.move()
        different = self.frame.snapshot()
        with patch.object(self.frame, 'snapshot', side_effect=[different] + [before]*8):
            self.assert_no_change('recall')

    def test_matching_layout_changes_on_second_read(self):
        first = self.frame.snapshot()
        self.move()
        with patch.object(self.frame, 'snapshot', side_effect=[first, self.frame.snapshot()]):
            with self.assertRaises(ValueError):
                self.run_action('recall')
        self.assertFalse(self.frame.mvr_writes)
        self.assertEqual(pm.load(self.root)['localRecovery'], {})

    def test_recovery_save_failure_blocks_write(self):
        self.move()
        with patch.object(pm, 'save', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.run_action('recall')
        self.assertFalse(self.frame.mvr_writes)

    def test_failed_undo_preserves_previous_snapshot(self):
        self.move()
        self.run_action('recall')
        previous = self.state.read_bytes()
        original = self.frame.request
        def reject(url, method='GET', *args, **kwargs):
            if method == 'PUT':
                return {'code': 1}
            return original(url, method, *args, **kwargs)
        with patch.object(self.frame, 'request', side_effect=reject):
            with self.assertRaisesRegex(ValueError, 'explicit success'):
                self.run_action('undo')
        self.assertEqual(previous, self.state.read_bytes())

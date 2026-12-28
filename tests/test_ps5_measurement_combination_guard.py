"""Offline guard against attributing an incomplete combination to the core."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


class CompleteCombinationGuard(unittest.TestCase):
    def setUp(self):
        file = Path(__file__).resolve().parents[1] / 'tools/measure_own_ps5_control.py'
        spec = importlib.util.spec_from_file_location('measure_guard_under_test', file)
        self.module = importlib.util.module_from_spec(spec)

        with patch.dict(sys.modules, {'sons_primary_parity_control': types.ModuleType('offline')}):
            spec.loader.exec_module(self.module)

    def test_deferred_unopened_refuses_before_measurement(self):
        for begin in ({}, {'status': 'parked'}, {'status': 'restored'}):
            with self.subTest(begin=begin), self.assertRaises(AssertionError):
                self.module.require_complete_input_watch({
                    'deferredWatchTrial': {'status': 'active'}, 'beginWatchTrial': begin})

    def test_active_begin_and_ordinary_control_allowed_without_mutation(self):
        for owner in ({}, {'deferredWatchTrial': {'status': 'parked'}}, {
                'deferredWatchTrial': {'status': 'active'},
                'beginWatchTrial': {'status': 'active'}}):
            before = repr(owner)
            self.module.require_complete_input_watch(owner)
            self.assertEqual(repr(owner), before)


if __name__ == '__main__':
    unittest.main()

"""Private resolution trials must be exclusive, scoped and recoverable."""
import copy
import hashlib
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest import mock


class RenderScaleControl(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / 'tools/sons_primary_parity_control.py'
        spec = importlib.util.spec_from_file_location('scale_control_test', path)
        self.p = importlib.util.module_from_spec(spec)
        self.files = {}
        device = types.SimpleNamespace(digest=lambda n: self.files.get(n),
                                       script=self.script)
        existing = types.SimpleNamespace(D=device, PREFS='prefs')
        with mock.patch.dict(sys.modules, {'ps5_reference_device': existing}):
            spec.loader.exec_module(self.p)
        self.owner = dict(status='restored')
        self.p.idle = mock.Mock()
        self.p.state = lambda: copy.deepcopy(self.owner)
        self.p.save = lambda s: self.owner.update(copy.deepcopy(s))

    def script(self, command, *, data):
        import base64
        self.assertTrue(command.startswith('umask 077; set -C; toybox base64 -d > '))
        name = command.split(' > ', 1)[1]
        self.assertNotIn(name, self.files)
        self.assertEqual(base64.b64decode(data), b'PPSA28997\n')
        self.files[name] = hashlib.sha256(base64.b64decode(data)).hexdigest()

    def test_only_one_scale_and_native_parks_every_selector(self):
        for divisor in (2, 3, 6, 1, 2):
            self.p.select_render_scale(divisor)
            enabled = [v for v, k in self.p.SCALE_TRIALS.items()
                       if self.owner[k]['enabled']]
            self.assertEqual(enabled, [] if divisor == 1 else [divisor])
            self.p.validate_render_scale(self.owner)
            for key in self.p.SCALE_TRIALS.values():
                self.assertIn(key, self.p.TRIAL_KEYS)
                self.assertEqual(self.owner[key]['status'], 'parked')
                self.assertEqual(self.owner[key]['onlyTitle'], 'PPSA28997')
        self.assertEqual(len(self.files), 3)

    def test_ambiguous_or_unowned_active_marker_refused_without_mutation(self):
        self.p.select_render_scale(2)
        before = copy.deepcopy(self.owner)
        self.owner[self.p.SCALE_TRIALS[3]]['enabled'] = True
        with self.assertRaisesRegex(AssertionError, 'Ambiguous'):
            self.p.select_render_scale(1)
        self.owner = before
        self.files[self.owner[self.p.SCALE_TRIALS[3]]['marker']] = 'someone-else'
        with self.assertRaisesRegex(AssertionError, 'Unowned/active'):
            self.p.select_render_scale(1)
        self.assertEqual(self.owner, before)

    def test_unknown_divisor_live_trial_or_changed_marker_refused(self):
        for value in (0, 4, -1, 1000):
            with self.assertRaises(AssertionError):
                self.p.select_render_scale(value)
        self.assertEqual(self.files, {})
        self.owner['status'] = 'launched'
        with self.assertRaises(AssertionError):
            self.p.select_render_scale(2)
        self.owner['status'] = 'restored'
        self.p.select_render_scale(2)
        self.files[self.owner[self.p.SCALE_TRIALS[2]]['parked']] = 'changed'
        with self.assertRaises(AssertionError):
            self.p.select_render_scale(3)

    def prepare_native(self):
        self.owner.update(status='launched', pid=1234, start='5678',
                          explicit1080FixtureProfile={'current': 'original-profile'})
        self.p.owned = lambda: (copy.deepcopy(self.owner), 'owned-maps')
        self.path = self.p.REMOTE + '/.lsx4-savedata/GoW_SoS999.dat'
        self.files[self.path] = 'original-profile'
        self.p.D.app = self.file_operation

    def file_operation(self, operation, source, target):
        self.assertIn(operation, ('cp', 'mv'))
        self.assertTrue(source.startswith(self.path) and target.startswith(self.path))
        self.assertIn(source, self.files)
        self.files[target] = self.files[source]
        if operation == 'mv':
            del self.files[source]

    def test_native_fixture_restore_keeps_changed_candidate_and_original_userdata(self):
        self.prepare_native()
        self.p.prepare_native_profile_ui()
        self.files['user-original-save'] = 'untouched'
        self.files[self.path] = 'ordinary-game-ui-change'
        s = copy.deepcopy(self.owner)
        self.p.restore_native_profile_ui(s)
        trial = self.owner['nativeProfileUiTrial']
        self.assertEqual(trial['status'], 'restored')
        self.assertEqual(self.files[self.path], 'original-profile')
        self.assertEqual(self.files[trial['after']], 'ordinary-game-ui-change')
        self.assertEqual(self.files['user-original-save'], 'untouched')

    def test_native_fixture_unchanged_restore_is_idempotent(self):
        self.prepare_native()
        self.p.prepare_native_profile_ui()
        self.p.restore_native_profile_ui(copy.deepcopy(self.owner))
        before = copy.deepcopy(self.files)
        self.p.restore_native_profile_ui(copy.deepcopy(self.owner))
        self.assertEqual(self.files, before)
        self.assertNotIn('after', self.owner['nativeProfileUiTrial'])

    def test_native_fixture_corrupted_backup_or_foreign_target_refused(self):
        self.prepare_native()
        self.p.prepare_native_profile_ui()
        s = copy.deepcopy(self.owner)
        self.files[s['nativeProfileUiTrial']['backup']] = 'changed-backup'
        with self.assertRaises(AssertionError):
            self.p.restore_native_profile_ui(s)
        self.assertEqual(self.files[self.path], 'original-profile')
        s['nativeProfileUiTrial']['path'] = 'somebody-elses-save'
        with self.assertRaises(AssertionError):
            self.p.restore_native_profile_ui(s)


if __name__ == '__main__':
    unittest.main()

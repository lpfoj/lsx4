"""Interrupted private test recovery must not close a replacement game."""
import copy
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock


class ParityRecovery(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix='lsx4-parity-recovery-')
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        (root / 'settings-before.xml').write_bytes(b'original')
        (root / 'settings-candidate.xml').write_bytes(b'temporary')
        self.owner = dict(status='launched', pid=1234, start='5678')
        self.live = b'1234\n'
        self.other_live = False
        self.pid_exists = False
        self.preferences = b'temporary'
        self.mutations = []
        device = types.SimpleNamespace(call=self.call, app=self.app)
        existing = types.SimpleNamespace(D=device, PREFS='prefs', PROCESS='private:reference',
                                         state=lambda: dict(status='restored'),
                                         prefs=lambda: self.preferences)
        path = Path(__file__).resolve().parents[1] / 'tools/sons_primary_parity_control.py'
        spec = importlib.util.spec_from_file_location('parity_recovery_under_test', path)
        self.module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {'ps5_reference_device': existing}):
            spec.loader.exec_module(self.module)
        self.module.ROOT = root
        self.module.pins = mock.Mock()
        self.module.idle = mock.Mock()
        self.module.state = lambda: copy.deepcopy(self.owner)
        self.module.save = lambda s: self.owner.update(s)
        self.module.owned = mock.Mock()
        self.module.close = lambda: self.mutations.append('close-exact-owner')
        self.module.restore = lambda: self.mutations.append('restore-owned-lease')

    def call(self, *args, **kwargs):
        if args == ('shell', 'ps', '-A', '-o', 'NAME'):
            names = ['NAME', 'system_server']
            if self.live:
                names.append(self.module.PROCESS)
            if self.other_live:
                names.append('other.runtime:game')
            return subprocess.CompletedProcess(args, 0, stdout=('\n'.join(names) + '\n').encode())
        process = args[-1]
        output = self.live if process == self.module.PROCESS else (b'9999\n' if self.other_live else b'')
        return subprocess.CompletedProcess(args, 0 if output else 1, stdout=output)

    def app(self, *args, **kwargs):
        self.assertEqual(args, ('test', '-d', '/proc/1234'))
        return subprocess.CompletedProcess(args, 0 if self.pid_exists else 1)

    def test_same_live_owner_is_checked_before_close_and_restore(self):
        self.module.recover()
        self.module.owned.assert_called_once_with()
        self.assertEqual(self.mutations, ['close-exact-owner', 'restore-owned-lease'])

    def test_absent_owner_can_restore_after_recording_closed_state(self):
        self.live = b''
        self.module.recover()
        self.assertEqual(self.owner['status'], 'closed')
        self.assertEqual(self.mutations, ['restore-owned-lease'])
        self.module.owned.assert_not_called()

    def test_replacement_identity_never_gets_closed_or_restored(self):
        self.live = b'8888\n'
        with self.assertRaises(AssertionError):
            self.module.recover()
        self.assertEqual(self.mutations, [])
        self.module.owned.assert_not_called()

    def test_reused_pid_or_another_reference_refuses_without_mutation(self):
        self.live = b''
        self.pid_exists = True
        with self.assertRaises(AssertionError):
            self.module.recover()
        self.assertEqual(self.owner['status'], 'launched')
        self.assertEqual(self.mutations, [])
        self.pid_exists = False
        self.other_live = True
        with self.assertRaises(AssertionError):
            self.module.recover()
        self.assertEqual(self.mutations, [])

    def test_changed_manual_preferences_or_failed_owner_check_are_preserved(self):
        self.preferences = b'later-manual-settings'
        with self.assertRaises(AssertionError):
            self.module.recover()
        self.assertEqual(self.mutations, [])
        self.preferences = b'temporary'
        self.module.owned.side_effect = AssertionError('PID start or mapping changed')
        with self.assertRaises(AssertionError):
            self.module.recover()
        self.assertEqual(self.mutations, [])

    def test_restored_state_is_read_only_and_idempotent(self):
        self.owner['status'] = 'restored'
        self.preferences = b'original'
        self.module.recover()
        self.module.recover()
        self.assertEqual(self.mutations, [])
        self.assertEqual(self.module.idle.call_count, 2)


if __name__ == '__main__':
    unittest.main()

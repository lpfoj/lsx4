"""Pure host tests: no ADB calls, game launch or changes to real test receipts."""
import contextlib
import errno
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import sons_primary_parity_control as control


class FullDiskControlRecovery(unittest.TestCase):
    def setUp(self):
        parent=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')
        self.temporary=tempfile.TemporaryDirectory(prefix='control-recovery-test-',dir=parent)
        self.addCleanup(self.temporary.cleanup)
        folder=Path(self.temporary.name).resolve()
        self.assertTrue(folder.is_relative_to(parent.resolve()))
        self.primary=folder/'primary';self.primary.mkdir()
        self.journal=folder/'recovery.json'
        self.candidate=folder/'candidate.xml'
        patches=contextlib.ExitStack();self.addCleanup(patches.close)
        for name,value in [('ROOT',self.primary),('RECOVERY_STATE',self.journal),
                           ('RECOVERY_CANDIDATE',self.candidate)]:
            patches.enter_context(mock.patch.object(control,name,value))
        (self.primary/'state.json').write_text(json.dumps({'status':'closed','pid':123}))

    def publish_with_full_primary(self,value):
        actual=control._atomic_bytes
        def full(path,data):
            if path==self.primary/'state.json':raise OSError(errno.ENOSPC,'Simulated full primary')
            actual(path,data)
        with mock.patch.object(control,'_atomic_bytes',side_effect=full):control.save(value)

    def test_full_primary_keeps_old_receipt_and_durable_fallback_has_the_new_state(self):
        before=(self.primary/'state.json').read_bytes()
        value={'status':'closed','pid':123,'accessLease':'active'}
        self.publish_with_full_primary(value)
        self.assertEqual((self.primary/'state.json').read_bytes(),before)
        self.assertEqual(control.state(),value)
        successor={**value,'accessLease':'restored'};control.save(successor)
        self.assertEqual(control.state(),successor)
        self.assertEqual((self.primary/'state.json').read_bytes(),before)

    def test_unrelated_changed_primary_cannot_be_silently_overwritten_by_fallback(self):
        self.publish_with_full_primary({'status':'closed','pid':123})
        (self.primary/'state.json').write_text(json.dumps({'status':'launched','pid':999}))
        with self.assertRaises(AssertionError):control.state()
        with self.assertRaises(AssertionError):control.save({'status':'restored'})

    def test_consolidation_preserves_completed_journal_and_restores_the_local_candidate(self):
        value={'status':'restored','pid':123}
        self.publish_with_full_primary(value)
        (self.primary/'settings-before.xml').write_bytes(b'original-user-preferences')
        self.candidate.write_bytes(b'original-private-test-template')
        with mock.patch.object(control,'idle'),mock.patch.object(control.existing,'prefs',
                return_value=b'original-user-preferences'):
            control.consolidate_recovery()
        self.assertEqual(control.state(),value)
        self.assertFalse(self.journal.exists());self.assertFalse(self.candidate.exists())
        self.assertEqual((self.primary/'settings-candidate.xml').read_bytes(),b'original-private-test-template')
        self.assertEqual(json.loads((self.journal.with_name('primary-control-recovery-completed-123.json')).read_text())['state'],value)

    def test_atomic_publication_failure_never_truncates_previous_receipt(self):
        before=(self.primary/'state.json').read_bytes()
        with mock.patch.object(control.os,'replace',side_effect=OSError(errno.ENOSPC,'Simulated replace failure')):
            with self.assertRaises(OSError):control._atomic_json(self.primary/'state.json',{'replacement':True})
        self.assertEqual((self.primary/'state.json').read_bytes(),before)
        self.assertFalse(list(self.primary.glob('state-publish-*')))

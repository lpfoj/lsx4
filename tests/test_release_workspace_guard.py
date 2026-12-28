"""Protect dirty concurrent work without mutating Git history or its index."""
from pathlib import Path
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'tools/release_workspace_guard.py'
spec = importlib.util.spec_from_file_location('workspace_guard', SCRIPT)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


class WorkspaceGuard(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lsx4-source-guard-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.git('init', '-q')
        self.git('config', 'user.name', 'guard-test')
        self.git('config', 'user.email', 'guard-test@example.invalid')
        (self.root / '.gitignore').write_text('proof/\n*.apk\n', encoding='utf-8')
        (self.root / 'tracked.txt').write_text('original', encoding='utf-8')
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture')

    def git(self, *args, root=None):
        return subprocess.check_output(['git', '-C', str(root or self.root), *args], stderr=subprocess.STDOUT)

    def cli(self, action, *extra, ok=True):
        result = subprocess.run([sys.executable, str(SCRIPT), action, '--root', str(self.root),
                                 '--manifest', str(self.root / 'proof/workspace.json'), *map(str, extra)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def test_dirty_untracked_deleted_and_index_are_preserved(self):
        (self.root / 'tracked.txt').write_text('Claude changes', encoding='utf-8')
        (self.root / 'new-source.cpp').write_text('uncommitted source', encoding='utf-8')
        before_status = self.git('status', '--porcelain=v1', '-z')
        before_index = (self.root / '.git/index').read_bytes()
        self.cli('snapshot')
        recorded = json.loads((self.root / 'proof/workspace.json').read_text())
        self.assertIn('new-source.cpp', recorded['files'])
        self.assertTrue(recorded['includesUncommittedAndUntracked'])
        self.assertEqual(before_status, self.git('status', '--porcelain=v1', '-z'))
        self.assertEqual(before_index, (self.root / '.git/index').read_bytes())
        self.cli('verify')

        head = self.git('rev-parse', 'HEAD')
        (self.root / 'tracked.txt').write_text('new concurrent change', encoding='utf-8')
        self.cli('verify', ok=False)
        self.assertEqual(head, self.git('rev-parse', 'HEAD'))
        (self.root / 'tracked.txt').unlink()
        self.assertEqual(guard.snapshot(self.root)['files']['tracked.txt'], {'deleted': True})

    def test_actual_nested_submodule_checkout_is_hashed(self):
        child = self.root / 'module'
        child.mkdir()
        self.git('init', '-q', root=child)
        self.git('config', 'user.name', 'guard-test', root=child)
        self.git('config', 'user.email', 'guard-test@example.invalid', root=child)
        (child / 'source.cpp').write_text('baseline', encoding='utf-8')
        self.git('add', '.', root=child)
        self.git('commit', '-qm', 'module fixture', root=child)
        oid = self.git('rev-parse', 'HEAD', root=child).decode().strip()
        self.git('update-index', '--add', '--cacheinfo', f'160000,{oid},module')
        (child / 'source.cpp').write_text('dirty submodule', encoding='utf-8')
        (child / 'extra.h').write_text('untracked submodule', encoding='utf-8')
        snap = guard.snapshot(self.root)
        self.assertIn('module/source.cpp', snap['files'])
        self.assertIn('module/extra.h', snap['files'])
        self.assertIn('module/', snap['repositories'])
        self.cli('snapshot')
        (child / 'extra.h').write_text('new change', encoding='utf-8')
        self.cli('verify', ok=False)

    def test_rejects_concurrent_writer_and_overwritten_proof(self):
        with patch.object(guard, 'inventory', side_effect=[({'a': 1}, {}), ({'a': 2}, {})]):
            with self.assertRaisesRegex(RuntimeError, 'changed while hashing'):
                guard.snapshot(self.root)
        self.cli('snapshot')
        proof = (self.root / 'proof/workspace.json').read_bytes()
        self.cli('snapshot', ok=False)
        self.assertEqual(proof, (self.root / 'proof/workspace.json').read_bytes())

    def test_release_receipt_rejects_artifact_and_later_source_changes(self):
        artifact, receipt = self.root / 'release.apk', self.root / 'proof/apk.json'
        artifact.write_bytes(b'APK fixture')
        self.cli('snapshot')
        args = ('--artifact', artifact, '--receipt', receipt)
        self.cli('attest', *args)
        self.cli('verify-artifact', *args)
        self.cli('attest', *args, ok=False)
        artifact.write_bytes(b'replaced APK')
        self.cli('verify-artifact', *args, ok=False)
        artifact.write_bytes(b'APK fixture')
        (self.root / 'tracked.txt').write_text('Claude edited after build', encoding='utf-8')
        self.cli('verify-artifact', *args, ok=False)

    def test_normal_store_tasks_require_capture_and_artifact_attestation(self):
        gradle = (ROOT / 'android-app/app/build.gradle').read_text(encoding='utf-8')
        self.assertIn('task.dependsOn(captureStoreWorkspace)', gradle)
        self.assertIn('releaseSourceGuard.absolutePath, "verify"', gradle)
        self.assertIn('releaseSourceGuard.absolutePath, "attest"', gradle)


if __name__ == '__main__':
    unittest.main()

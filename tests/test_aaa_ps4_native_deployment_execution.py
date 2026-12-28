"""No-device execution checks for APK-free PS4 native deployment."""
import contextlib
import base64
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[2] / 'tlou-gold-vivo-20261006/aaa_stage_ps4_runtime.py'
spec = importlib.util.spec_from_file_location('aaa_stage_ps4', SCRIPT)
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)


class FakeDevice:
    def __init__(self, serial):
        self.serial = serial
        self.files = {}
        self.commands = []
        self.game = False
        self.corrupt = False
        self.expected = 'a' * 64
        self.locked = False
        self.apk_path = '/data/app/test/base.apk'
        self.no_hardlinks = False

    def apk(self, expected):
        if self.serial != 'vivo' or expected != self.expected:
            raise RuntimeError('Wrong device/APK')
        return self.apk_path

    def idle(self):
        if self.game:
            raise RuntimeError('Game running')

    @contextlib.contextmanager
    def lock(self):
        if self.locked:
            raise RuntimeError('Other updater')
        self.locked = True
        try:
            yield
        finally:
            self.locked = False

    def digest(self, path):
        return stage.sha(self.files[path]) if path in self.files else None

    def script(self, command, data):
        self.commands.append(command)
        assert 'set -C; toybox base64 -d > files/runtime/ps4-' in command
        path = command.split(' > ')[1]
        assert path not in self.files
        assert b'\0' not in data and b'\x1a' not in data
        self.files[path] = base64.b64decode(data, validate=True) + (b'corrupt' if self.corrupt else b'')

    def app(self, *args, **kwargs):
        self.commands.append(args)
        if args[0] == 'ln':
            if self.no_hardlinks:
                return subprocess.CompletedProcess(args, 1, b'', b'Permission denied')
            assert args[2] not in self.files
            self.files[args[2]] = self.files[args[1]]
        elif args[:2] == ('cp', '-n'):
            assert args[3] not in self.files
            self.files[args[3]] = self.files[args[2]]
        elif args[:2] == ('mv', '-f'):
            self.files[args[3]] = self.files.pop(args[2])
        else:
            assert args[0] in ('touch', 'chmod'), args
        return subprocess.CompletedProcess(args, 0, b'', b'')


class NativeUpdate(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.so = self.root / 'liblsx4_executor_android.so'
        data = bytearray(64)
        data[:6] = b'\x7fELF\x02\x01'
        data[16:18] = (3).to_bytes(2, 'little')
        data[18:20] = (183).to_bytes(2, 'little')
        self.data = bytes(data)
        self.so.write_bytes(self.data)
        self.provenance = dict(ps4LibrarySha256=stage.sha(self.data),
            changedEntries=['lib/arm64-v8a/liblsx4_executor_android.so'],
            ps5FexDexAssetsPreserved=True)
        (self.root/'provenance.json').write_text(json.dumps(self.provenance))
        self.record = self.root / 'deployment.json'
        self.device = FakeDevice('vivo')
        self.patch = patch.object(stage, 'Device', lambda serial: self.device)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def prepare(self):
        return stage.stage(self.so, 'vivo', 'a' * 64, self.record)

    def test_stage_does_not_replace_running_inode(self):
        self.device.game = True
        self.device.files[stage.REMOTE] = b'old'
        result = self.prepare()
        self.assertEqual(result['status'], 'prepared-not-active')
        self.assertEqual(self.device.files[stage.REMOTE], b'old')
        with self.assertRaises(RuntimeError):
            stage.activate(self.record)
        self.assertFalse(any(isinstance(x, tuple) and x[0] == 'mv' for x in self.device.commands))

    def test_atomic_activation_keeps_old_backup(self):
        self.device.files[stage.REMOTE] = b'old'
        self.prepare()
        result = stage.activate(self.record)
        self.assertEqual(self.device.files[stage.REMOTE], self.data)
        self.assertEqual(self.device.files[result['backup']], b'old')
        self.assertEqual(result['status'], 'activated-awaiting-loader-proof')
        self.assertFalse(any('install' in str(x) or 'ps5' in str(x) for x in self.device.commands))

    def test_no_previous_runtime(self):
        self.prepare()
        result = stage.activate(self.record)
        self.assertNotIn('backup', result)
        self.assertEqual(self.device.files[stage.REMOTE], self.data)

    def test_no_hardlinks_preserves_verified_copy(self):
        self.device.files[stage.REMOTE] = b'old'
        self.device.no_hardlinks = True
        self.prepare()
        result = stage.activate(self.record)
        self.assertEqual(self.device.files[result['backup']], b'old')
        self.assertEqual(self.device.files[stage.REMOTE], self.data)

    def test_wrong_device_and_changed_apk_are_read_only(self):
        for key, value in (('serial', 'other'), ('expected', 'b' * 64)):
            old = getattr(self.device, key)
            setattr(self.device, key, value)
            with self.assertRaises(RuntimeError):
                self.prepare()
            self.assertEqual(self.device.files, {})
            setattr(self.device, key, old)

    def test_corrupt_transfer_not_prepared(self):
        self.device.corrupt = True
        with self.assertRaises(RuntimeError):
            self.prepare()
        with self.assertRaises(ValueError):
            stage.activate(self.record)
        self.assertNotIn(stage.REMOTE, self.device.files)

    def test_changed_staged_bytes_rejected(self):
        result = self.prepare()
        self.device.files[result['staged']] = b'changed'
        with self.assertRaises(RuntimeError):
            stage.activate(self.record)
        self.assertNotIn(stage.REMOTE, self.device.files)

    def test_concurrent_predecessor_rejected(self):
        self.prepare()
        self.device.files[stage.REMOTE] = b'another writer'
        with self.assertRaises(RuntimeError):
            stage.activate(self.record)
        self.assertEqual(self.device.files[stage.REMOTE], b'another writer')

    def test_same_bytes_reinstalled_apk_rejected(self):
        self.prepare()
        self.device.apk_path = '/data/app/reinstalled/base.apk'
        with self.assertRaises(RuntimeError):
            stage.activate(self.record)
        self.assertNotIn(stage.REMOTE, self.device.files)

    def test_conflicting_lock_preserved(self):
        self.device.locked = True
        with self.assertRaises(RuntimeError):
            self.prepare()
        self.assertTrue(self.device.locked)
        self.assertEqual(self.device.files, {})

    def test_wrong_architecture_or_provenance_rejected(self):
        self.so.write_bytes(b'wrong')
        with self.assertRaises(ValueError):
            self.prepare()
        self.so.write_bytes(self.data)
        self.provenance['ps5FexDexAssetsPreserved'] = False
        (self.root/'provenance.json').write_text(json.dumps(self.provenance))
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual(self.device.files, {})

    def test_forged_path_rejected(self):
        result = self.prepare()
        result['staged'] = 'files/runtime/liblsx4_executor_ps5_android.so'
        self.record.write_text(json.dumps(result))
        with self.assertRaises(ValueError):
            stage.activate(self.record)


class RealDeviceGuards(unittest.TestCase):
    def test_non_vivo_rejected(self):
        device = stage.Device('wifi')
        with patch.object(device, 'text', return_value='another'):
            with self.assertRaises(RuntimeError):
                device.physical()

    def test_running_or_unreadable_process_rejected(self):
        device = stage.Device('wifi')
        for code, output in ((0, b'123'), (2, b'')):
            with patch.object(device, 'physical'), patch.object(device, 'call', return_value=
                    subprocess.CompletedProcess([], code, output, b'')):
                with self.assertRaises(RuntimeError):
                    device.idle()

    def test_loaded_main_runtime_rejected(self):
        device = stage.Device('wifi')
        results = [subprocess.CompletedProcess([], 1, b'', b''),
                   subprocess.CompletedProcess([], 0, b'123', b'')]
        with patch.object(device, 'physical'), patch.object(device, 'call', side_effect=results), \
                patch.object(device, 'text', return_value='liblsx4_executor_android.so'):
            with self.assertRaises(RuntimeError):
                device.idle()


class LoaderProof(unittest.TestCase):
    def case(self, path, start='900'):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = root/'deployment.json'
            record.write_text(json.dumps(dict(status='activated-awaiting-loader-proof',
                serial='vivo', expectedApkSha256='a'*64, sha256='b'*64,
                apkPath='/data/app/test/base.apk')))
            (root/'identity.json').write_text(json.dumps(dict(
                serial='vivo', title='CUSA00785', pid=123, start='900')))
            device = Mock()
            device.apk.return_value = '/data/app/test/base.apk'

            stat = '123 (game) ' + ' '.join(['S'] + ['0']*18 + [start])
            device.text.side_effect = lambda *args: stat if args[-1].endswith('/stat') else (
                '1000-2000 r-xp 0000 00:00 123 ' + path)
            device.call.return_value.stdout = b'app.lsx4.android:game\0'
            device.app.return_value.stdout = b'123\n'
            device.digest.return_value = 'b'*64
            with patch.object(stage, 'Device', return_value=device):
                if path.endswith('/' + stage.REMOTE) and start == '900':
                    result = stage.verify(record, root)
                    self.assertEqual(result['status'], 'loaded-verified-not-gameplay-acceptance')
                else:
                    with self.assertRaises(RuntimeError):
                        stage.verify(record, root)
            if path.endswith('/' + stage.REMOTE) and start == '900':
                device.app.assert_called_once_with('stat', '-c', '%i', stage.REMOTE)
            else:
                device.app.assert_not_called()

    def test_private_runtime_proved_without_installer(self):
        self.case('/data/user/0/app.lsx4.android/' + stage.REMOTE)

    def test_android_data_alias_requires_same_inode(self):
        self.case('/data/data/app.lsx4.android/' + stage.REMOTE)

    def test_packaged_fallback_is_not_success(self):
        self.case('/data/app/packaged/lib/arm64/liblsx4_executor_android.so')

    def test_reused_pid_not_success(self):
        self.case('/data/user/0/app.lsx4.android/' + stage.REMOTE, start='901')


if __name__ == '__main__':
    unittest.main()

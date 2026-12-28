"""Frozen store-core ISA checks stay independent of disposable build caches."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from tools.check_android_host_isa import check, check_proof
from tools.verify_android_native_candidate import TARGETS


class FrozenHostIsa(unittest.TestCase):
    def fixtures(self, root, flags='-march=armv8-a -moutline-atomics'):
        elf = bytearray(64)
        elf[:6] = b'\x7fELF\x02\x01'
        struct.pack_into('<H', elf, 18, 183)
        for build, name in TARGETS:
            (root / name).write_bytes(elf)
            (root / (build + '.ninja')).write_text(
                'build CMakeFiles/runtime.dir/test.cpp.o: CXX_COMPILER__runtime_Release source.cpp\n'
                '  FLAGS = ' + flags + '\n\n', encoding='utf-8')

    def test_checks_both_frozen_recipes_and_verifies_proof_before_and_after(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.fixtures(root)
            with patch('tools.verify_android_native_candidate.verify') as verify:
                self.assertEqual(check_proof(root), 2)
                self.assertEqual(verify.call_args_list, [unittest.mock.call(root)] * 2)

    def test_unsafe_flags_rejected_in_both_compile_database_and_frozen_recipes(self):
        for flags in ('-march=armv8.2-a -moutline-atomics',
                      '-march=armv8-a -mcpu=cortex-a76 -moutline-atomics',
                      '-march=armv8-a -moutline-atomics -Xclang -target-feature +lse',
                      '-march=armv8-a -mno-outline-atomics', '-march=armv8-a'):
            with self.subTest(flags=flags), tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                self.fixtures(root, flags)
                with self.assertRaises(ValueError):
                    check([dict(file='test.cpp', command='clang --target=aarch64-linux-android29 ' + flags)])
                with patch('tools.verify_android_native_candidate.verify'), self.assertRaises(ValueError):
                    check_proof(root)

    def test_missing_recipe_wrong_machine_and_missing_flags_are_rejected(self):
        for mode in ('empty', 'machine', 'flags'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as raw:
                root = Path(raw)
                self.fixtures(root)
                build, name = TARGETS[-1]
                if mode == 'machine':
                    data = bytearray((root/name).read_bytes())
                    struct.pack_into('<H', data, 18, 62)
                    (root/name).write_bytes(data)
                else:
                    p = root/(build+'.ninja')
                    p.write_text('' if mode == 'empty' else p.read_text().replace('  FLAGS = ', '  OTHER = '))
                with patch('tools.verify_android_native_candidate.verify'), self.assertRaises(ValueError):
                    check_proof(root)

    def test_invalid_source_or_artifact_proof_is_never_accepted(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.fixtures(root)
            with patch('tools.verify_android_native_candidate.verify', side_effect=RuntimeError('changed artifact')):
                with self.assertRaisesRegex(RuntimeError, 'changed artifact'):
                    check_proof(root)

    def test_original_compile_database_still_requires_android_target(self):
        with self.assertRaisesRegex(ValueError, 'Not an AArch64 Android compile'):
            check([dict(file='test.cpp', command='clang -march=armv8-a -moutline-atomics')])


if __name__ == '__main__':
    unittest.main()

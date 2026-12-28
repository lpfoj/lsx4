from pathlib import Path
import hashlib
import tempfile
import unittest
from tools.fex.verify_android_fex_artifacts import VerificationError, verify_required_crash_fix_sources


class CrashFixPackagingGate(unittest.TestCase):
    def test_all_normal_android_packaging_stages_require_the_fix(self):
        build=(Path(__file__).resolve().parents[1]/'android-app/app/build.gradle').read_text()
        self.assertEqual(3,build.count('"--require-crash-fixes"'))

    def test_stale_core_inputs_cannot_pass_by_timestamp_or_partial_overlay(self):
        names={'FEXCore/Source/Utils/Allocator.cpp':'fex_host_va_override',
               'FEXCore/Source/Interface/Core/OpcodeDispatcher.cpp':'fex_clock_override',
               'FEXCore/Source/Interface/Core/JIT/JIT.cpp':'fex_jit_retry_override',
               'FEXCore/Source/Interface/Core/CodeCache.cpp':'fex_code_cache_override'}
        data=b'correct\n';digest=hashlib.sha256(data).hexdigest()
        recipe={'trees':{'fex':{'files':[{'path':p,'normalizedSha256':digest} for p in names]}}}
        with tempfile.TemporaryDirectory(prefix='lsx4-fex-guard-') as temp:
            folder=Path(temp);root=folder/'fex'
            manifest={'sources':[{'name':'fex','root':str(root)}]}
            for relative in names:
                path=root/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'old\n')
            with self.assertRaises(VerificationError):verify_required_crash_fix_sources(manifest,recipe)
            first=root/next(iter(names));first.write_bytes(data)
            with self.assertRaises(VerificationError):verify_required_crash_fix_sources(manifest,recipe)
            for relative in names:(root/relative).write_bytes(b'correct\r\n')
            verify_required_crash_fix_sources(manifest,recipe)

            for relative, role in names.items():
                path=root/relative;path.write_bytes(b'old\n')
                with self.subTest(source=relative):
                    with self.assertRaises(VerificationError):verify_required_crash_fix_sources(manifest,recipe)
                path.write_bytes(data)
                stale=folder/(role+'.cpp');stale.write_bytes(b'old\n')
                manifest['sources'].append({'name':role,'root':str(stale)})
                with self.subTest(override=role):
                    with self.assertRaises(VerificationError):verify_required_crash_fix_sources(manifest,recipe)
                manifest['sources'].pop()
                verify_required_crash_fix_sources(manifest,recipe)

            override=folder/'stale.cpp';override.write_bytes(b'old\n')
            manifest['sources'].append({'name':'fex_clock_override','root':str(override)})
            with self.assertRaises(VerificationError):verify_required_crash_fix_sources(manifest,recipe)
            override.write_bytes(data);verify_required_crash_fix_sources(manifest,recipe)


if __name__=='__main__':unittest.main()

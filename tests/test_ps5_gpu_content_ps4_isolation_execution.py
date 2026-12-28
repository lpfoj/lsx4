"""Current-candidate PS4 token isolation; no PS4 build or device action."""
from pathlib import Path
import hashlib
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
PRIOR = ROOT.parent/'tlou-gold-vivo-20261006/native-candidates/sons-hot-key-20261020/source-frozen'


class GpuContentPs4Isolation(unittest.TestCase):
    def preprocess(self, text):
        compiler, env, msvc = support.compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-content-ps4-') as folder:
            cpp = Path(folder)/'control.cpp'
            source = re.sub(r'^\s*#include[^\n]*', '', text, flags=re.M)
            cpp.write_text('#define __ANDROID__ 1\n'+source.replace('__LINE__', 'TEST_LINE'))
            result = subprocess.run(compiler+(['/EP', str(cpp)] if msvc else ['-E','-P',str(cpp)]),
                cwd=folder, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

            expanded=re.sub(r'^\s*#pragma\s+once\s*$', '', result.stdout, flags=re.M)
            return re.findall(r'\w+|[^\s]',expanded)

    def test_current_runtime_and_presenter_equal_frozen_installed_control(self):
        expected = {
            'runtime_api.cpp':'e31a0d4b56132062728aa711da1e1ea95cfc6145f81e511e81b48c3abc188c3f',
            'vulkan_presenter.cpp':'ed602bcd7789869c1660c2949827f7c522951d4f1edbe3f884390fb64669e585',
            'shader_compile_dependencies.h':'1ddf4c6ae8d350603a64edab15166022b5ce5bc69777fd4fa0d6e758b2a84b94',
        }
        for name,digest in expected.items():
            with self.subTest(source=name):
                relative=Path('src/executor/ps5_desktop')/name
                old=(PRIOR/relative).read_bytes()
                self.assertEqual(hashlib.sha256(old).hexdigest(),digest)
                self.assertEqual(self.preprocess(old.decode()),self.preprocess((ROOT/relative).read_text()))
        retained=ROOT.parent/'tlou-gold-vivo-20261006/native-candidates/sons-shader-dependency-batch-20261021/source-frozen'
        for name,digest in {
            'gen5_compute_recompiler.cpp':'04f9593f6442d1d0ba31e297cb3c28753af93417fe21788d4f1a2af2d834ab6e',
            'gen5_compute_recompiler.h':'bf543eaeb7e99c1517ea25528610bd34135f361e4341c2935ed0bcf85ad93c43',
        }.items():
            relative=Path('src/executor/ps5_desktop')/name
            old=(retained/relative).read_bytes()
            self.assertEqual(hashlib.sha256(old).hexdigest(),digest)
            self.assertEqual(self.preprocess(old.decode()),self.preprocess((ROOT/relative).read_text()))

    def test_changed_headers_publish_nothing_without_ps5_define(self):
        for name in ('gen5_memory_content_proof.h','gen5_gpu_output_coordinator.h','gen5_gpu_content_proof.h',
                     'gen5_submission_retirement.h','gen5_pending_shader_order.h','gen5_tile_pass_batch.h',
                     'gen5_shared_sampled_cache.h','gen5_sampled_source_window.h','gen5_shader_read_epoch.h',
                     'gen5_fresh_upload.h','gen5_captured_snapshot_content_proof.h'):
            with self.subTest(header=name):
                self.assertEqual(self.preprocess((ROOT/'src/executor/ps5_desktop'/name).read_text()),[])
        prior=ROOT.parent/'tlou-gold-vivo-20261006/native-candidates/sons-clean-content-epoch-r2-20261021/source-frozen'
        relative=Path('src/executor/ps5_desktop/vulkan_presenter.h')
        self.assertEqual(self.preprocess((prior/relative).read_text()),self.preprocess((ROOT/relative).read_text()))


if __name__=='__main__':
    unittest.main()

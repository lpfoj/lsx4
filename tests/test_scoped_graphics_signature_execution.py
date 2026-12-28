"""Execute the existing reuse gate and scoped/legacy marker admission."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

class ScopedGraphicsSignature(unittest.TestCase):
    def test_admission_and_all_generation_combinations(self):
        text = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp').read_text()
        def function(name):
            start = text.index(name)
            end = text.index('\n}', start) + 2
            return text[start:end]
        source = '''
#include <cassert>
#include <cstdlib>
#include <cstring>
bool scoped, legacy;
namespace Common {
bool TitleScopedOptimizationMarkerEnabled(const char* name) {
    assert(std::strcmp(name, "run-enable-generation-guarded-graphics-signature-reuse") == 0);
    return scoped;
}
}
constexpr int F_OK = 0;
int access(const char*, int mode) { assert(mode == F_OK); return legacy ? 0 : -1; }
'''
        source += function('constexpr bool CanReuseGraphicsStructuralSignature(')
        source += '\n' + function('bool ExecutorGenerationGuardedGraphicsSignatureReuseEnabled()')
        source += '''
int main(int argc, char** argv) {
    assert(argc == 3); scoped = std::atoi(argv[1]); legacy = std::atoi(argv[2]);
    assert(ExecutorGenerationGuardedGraphicsSignatureReuseEnabled() == (scoped || legacy));
    for (unsigned mask = 0; mask != 64; ++mask) {
        assert(CanReuseGraphicsStructuralSignature(mask&1, mask&2, mask&4,
               mask&8, mask&16, mask&32) == (mask == 63));
    }
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-scoped-signature-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            result = subprocess.run(compiler+args, cwd=directory, env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            for scoped in ('0', '1'):
                for legacy in ('0', '1'):
                    subprocess.run([str(exe), scoped, legacy], check=True, capture_output=True)

if __name__ == '__main__':
    unittest.main()

"""Execute fail-closed byte admission; no gameplay/performance acceptance claim."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

class IdlePauseSignature(unittest.TestCase):
    def test_exact_and_every_mismatch(self):
        source = r'''
#include <cassert>
#include <cstring>
#include "executor/fex_idle_pause_signature.h"
int main() {
    namespace P = Executor::Fex::IdlePause;
    auto bytes = P::Signature;
    bool readable = true;
    int calls = 0;
    auto reader = [&](std::uint64_t pc, std::uint8_t* out, std::size_t n) {
        ++calls; assert(pc == P::SignaturePc && n == 64);
        std::memcpy(out, bytes.data(), n); return readable;
    };
    static_assert(P::PausePc - P::SignaturePc == 60);
    assert(bytes[60] == 0xf3 && bytes[61] == 0x90);
    assert(P::Verify(reader) && calls == 1);
    readable = false;
    assert(!P::Verify(reader));
    readable = true;
    for (std::size_t i = 0; i < bytes.size(); ++i) {
        bytes[i] ^= 1;
        assert(!P::Verify(reader));
        bytes[i] ^= 1;
    }
    assert(P::Verify(reader));
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-idle-pause-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            args = ([str(cpp), f'/I{ROOT / "src"}', f'/Fe:{exe}'] if msvc
                    else [str(cpp), '-I', str(ROOT/'src'), '-o', str(exe)])
            result = subprocess.run(compiler + args, cwd=directory, env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            subprocess.run([str(exe)], check=True, capture_output=True)

    def test_title_marker_and_separate_namespace(self):
        source = (ROOT/'src/executor/native_runtime_api.cpp').read_text()
        gate = source.split('bool EnableFexEventStreamPollFromMarker()', 1)[1].split(
            'bool EnableFexDirtyPagesFromMarker()', 1)[0]
        self.assertIn('::unsetenv("LSX4_EXPERIMENT_EVENT_SPIN_PC")', gate)
        self.assertIn('g_guest_cpu_backend_launch_title_id == "CUSA00556"', gate)
        self.assertIn('verified &&', gate)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled', gate)
        self.assertIn('g_guest_cpu_backend_launch_title_id != "CUSA03173"', gate)
        self.assertIn('preflight.cache_namespace += "-event-stream-idle-pause-v1"', source)

if __name__ == '__main__':
    unittest.main()

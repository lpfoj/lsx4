"""Execute the diagnostic wrapper; it must preserve one real wait in every mode."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

from tests.test_pm4_host_completion_order_execution import extract
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/amdgpu/liverpool.cpp'


class HostWaitDiagnostic(unittest.TestCase):
    def test_wrapper_executes_one_wait_and_never_logs_when_disabled(self):
        source = SOURCE.read_text()
        body = extract(source, 'void Liverpool::SynchronizePm4HostPacketForExecutor(')
        code = r'''
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <stdexcept>
using u32 = uint32_t; using u64 = uint64_t;
enum class PM4ItOpcode { WriteData = 0x37, IndirectBuffer = 0x3f };
bool enabled = false; unsigned logs = 0;
bool ExecutorPm4HostWaitDiagnosticEnabled() { return enabled; }
#define ANDROID_LOG_INFO 0
template<typename... T> void __android_log_print(T...) { ++logs; }
struct Liverpool {
 unsigned waits = 0; u32 last_qid = 0;
 void SynchronizePm4HostAccessForExecutor(u32 qid) { ++waits; last_qid = qid; }
 void SynchronizePm4HostPacketForExecutor(u32, PM4ItOpcode);
};
''' + body + r'''
int main() {
 Liverpool p;
 for(unsigned i=0; i<2000; ++i) {
  p.SynchronizePm4HostPacketForExecutor(i%57, PM4ItOpcode::WriteData);
 }
 if(p.waits != 2000 || logs != 0) return 1;
 enabled = true;
 p.SynchronizePm4HostPacketForExecutor(56, PM4ItOpcode::IndirectBuffer);
 if(p.waits != 2001 || p.last_qid != 56) return 2;
 enabled = false;
 p.SynchronizePm4HostPacketForExecutor(0, PM4ItOpcode::WriteData);
 return p.waits == 2002 && p.last_qid == 0 ? 0 : 3;
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-pm4-wait-diag-') as tmp:
            path = Path(tmp)
            src, exe = path/'test.cpp', path/('test.exe' if os.name == 'nt' else 'test')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            args = cmd + ([str(src), '/Fe:'+str(exe), '/Fo:'+str(path/'test.obj')]
                          if msvc else [str(src), '-o', str(exe)])
            result = subprocess.run(args, cwd=path, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_scoping_and_packet_wiring(self):
        source = SOURCE.read_text()
        gate = extract(source, 'static bool ExecutorPm4HostWaitDiagnosticEnabled(')
        self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)', gate)
        self.assertIn('g_game_serial.empty()', gate)
        self.assertIn('TitleScopedOptimizationMarkerEnabled', gate)
        self.assertNotIn('::access', gate)
        self.assertIn('SynchronizePm4HostPacketForExecutor(0, opcode);', source)
        self.assertIn('SynchronizePm4HostPacketForExecutor(vqid + 1, opcode);', source)
        body = extract(source, 'void Liverpool::SynchronizePm4HostPacketForExecutor(')
        off = body[:body.index('const auto started')]
        self.assertIn('SynchronizePm4HostAccessForExecutor(qid);', off)
        self.assertIn('return;', off)
        self.assertNotIn('steady_clock', off)


if __name__ == '__main__':
    unittest.main()

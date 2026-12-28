"""Execute actual config policy with isolated process-lifetime marker states."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

class ManagedFlatShaderMemory(unittest.TestCase):
    def test_explicit_dma_and_all_default_routes_preserved(self):
        text = (ROOT/'funnel-arm/src/common/config.cpp').read_text()
        start = text.index('bool directMemoryAccess() {')
        body = text[start:text.index('\n}', start)+2]
        source = '''
#include <cassert>
#include <cstdlib>
#include <string>
#include <string_view>
#define __ANDROID__ 1
bool fast, marker; int probes;
struct Setting { bool value; bool get() const { return value; } } directMemoryAccessEnabled;
bool managedGpuFastPath() { return fast; }
namespace MemoryPatcher { std::string g_game_serial; }
namespace Common { bool TitleScopedOptimizationMarkerEnabled(std::string_view s) {
 assert(s == "run-enable-managed-fast-flat-shader-memory-ab"); ++probes; return marker;
} }
'''+body+'''
int main(int argc, char** argv) {
 assert(argc == 2); marker = std::atoi(argv[1]);
 fast = true; directMemoryAccessEnabled.value = false;
 assert(directMemoryAccess()); assert(probes == 0);
 MemoryPatcher::g_game_serial = "CUSA_TEST";
 for (int i = 0; i < 8; ++i) {
   fast = i & 1; directMemoryAccessEnabled.value = i & 2;
   assert(directMemoryAccess() == (bool(i & 2) || (fast && !marker)));
 }
 assert(probes == 1);
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-flat-shader-') as folder:
            cpp, exe = Path(folder)/'test.cpp', Path(folder)/'test.exe'
            cpp.write_text(source)
            args = [*compiler, '/std:c++20', '/EHsc', str(cpp), '/Fe:'+str(exe)] if msvc else [*compiler, '-std=c++20', str(cpp), '-o', str(exe)]
            subprocess.run(args, env=env, cwd=folder, check=True, capture_output=True)
            for marker in ('0','1'):
                subprocess.run([str(exe), marker], check=True)

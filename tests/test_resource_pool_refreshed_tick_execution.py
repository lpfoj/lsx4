"""Execute the production pool search with stale/refreshed completion oracles."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class ResourcePoolRefresh(unittest.TestCase):
    def test_production_search_retirement_and_legacy_routes(self):
        source = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_resource_pool.cpp').read_text()
        body = source.split('std::size_t ResourcePool::CommitResource() {', 1)[1].split(
            '\n}\n', 1)[0]
        self.assertNotIn('Wait(', body)
        self.assertNotIn('Finish(', body)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', body)
        code = r'''
#include <cassert>
#include <cstdint>
#include <optional>
#include <string_view>
#include <vector>
using u64 = std::uint64_t;
namespace Common {
bool TitleScopedOptimizationMarkerEnabled(std::string_view name) {
 assert(name == "run-enable-resource-pool-refreshed-tick-ab");
 return TEST_ENABLED;
}
}
struct Semaphore {
 u64 known=5, refreshed=8, current=12;
 unsigned refreshes=0;
 u64 KnownGpuTick() const { return known; }
 u64 CurrentTick() const { return current; }
 void Refresh() { ++refreshes; known=refreshed; }
};
struct Pool {
 Semaphore sem;
 Semaphore* master_semaphore=&sem;
 std::vector<u64> ticks;
 std::size_t hint_iterator=0;
 unsigned allocations=0;
 std::size_t ManageOverflow() {
   ++allocations; auto n=ticks.size(); ticks.resize(n+4); return n;
 }
 std::size_t CommitResource() { BODY }
};
int main() {
 { Pool p; p.ticks={7,11};
   auto i=p.CommitResource();
   if(EXPECT_REFRESH) { assert(i==0 && p.allocations==0 && p.ticks[0]==12); }
   else { assert(i==2 && p.allocations==1 && p.ticks[0]==7); }
   assert(p.sem.refreshes==1 && p.ticks[1]==11);
 }
 { Pool p; p.ticks={7,11}; p.hint_iterator=1;
   auto i=p.CommitResource();
   assert(i==(EXPECT_REFRESH?0u:2u));
   assert(p.ticks[1]==11); // the still-in-flight resource is never reused
 }
 { Pool p; p.ticks={9,11};
   assert(p.CommitResource()==2 && p.allocations==1);
   assert(p.ticks[0]==9 && p.ticks[1]==11);
 }
 { Pool p; p.ticks={5,11};
   assert(p.CommitResource()==0 && p.allocations==0 && p.sem.refreshes==0);
   assert(p.ticks[0]==12 && p.hint_iterator==1);
 }
 { Pool p; assert(p.CommitResource()==0 && p.allocations==1); }
}
'''.replace('BODY', body)
        with tempfile.TemporaryDirectory(prefix='lsx4-pool-refresh-') as tmp:
            d = Path(tmp)
            cmd, env, msvc = compiler_command()
            for name, defines in (
                ('android-on', '#define __ANDROID__\n#define TEST_ENABLED 1\n#define EXPECT_REFRESH 1\n'),
                ('android-off', '#define __ANDROID__\n#define TEST_ENABLED 0\n#define EXPECT_REFRESH 0\n'),
                ('ps5', '#define __ANDROID__\n#define LSX4_PS5_DESKTOP_PATH\n#define TEST_ENABLED 1\n#define EXPECT_REFRESH 0\n'),
                ('desktop', '#define TEST_ENABLED 1\n#define EXPECT_REFRESH 0\n'),
            ):
                with self.subTest(route=name):
                    src = d / (name + '.cpp')
                    exe = d / (name + ('.exe' if os.name == 'nt' else ''))
                    src.write_text(defines + code)
                    args = ([str(src), '/Fe:' + str(exe), '/Fo:' + str(d / (name + '.obj'))]
                            if msvc else [str(src), '-o', str(exe)])
                    r = subprocess.run(cmd + args, cwd=d, env=env, capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    subprocess.run([str(exe)], check=True, timeout=10)


if __name__ == '__main__':
    unittest.main()

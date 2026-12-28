"""Execute the production immutable plan cache with changing topology/identities."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class ImmutableSnapshotPlanExecution(unittest.TestCase):
    def test_scoped_route_keeps_other_titles_and_ps5_default(self):
        cpp = (ROOT / 'funnel-arm/src/core/memory.cpp').read_text()
        gate = cpp.split('bool ImmutableSnapshotPlanCacheEnabled()', 1)[1].split(
            'bool AliasFreeSnapshotNegativeCacheEnabled', 1)[0]
        self.assertEqual(gate.count('#if !defined(LSX4_PS5_DESKTOP_PATH)'), 2)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled("run-enable-immutable-snapshot-plan")', gate)
        self.assertIn('g_game_serial.empty()', gate)
        self.assertIn('std::getenv("EXECUTOR_IMMUTABLE_SNAPSHOT_PLAN")', gate)
        self.assertNotIn('CUSA', gate)

    def test_hits_invalidation_collisions_replay_and_retained_lifetime(self):
        cpp = (ROOT / 'funnel-arm/src/core/memory.cpp').read_text()
        header = (ROOT / 'funnel-arm/src/core/memory.h').read_text()
        plan = 'class SnapshotWritePlan {' + header.split('class SnapshotWritePlan {', 1)[1].split(
            '    struct SnapshotAccessDiagnostic', 1)[0]
        methods = 'struct MemoryManager::SnapshotWritePlanData {' + cpp.split(
            'struct MemoryManager::SnapshotWritePlanData {', 1)[1].split('\n#ifdef __ANDROID__', 1)[0]
        build = 'bool MemoryManager::BuildSnapshotWritePlan(' + cpp.split(
            'bool MemoryManager::BuildSnapshotWritePlan(', 1)[1].split(
            'MemoryManager::SnapshotSiblingPlanResult MemoryManager::BuildSnapshotSiblingPlan', 1)[0]
        source = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <limits>
#include <memory>
#include <span>
#include <utility>
#include <vector>
using u32=uint32_t; using u64=uint64_t; using VAddr=u64;
#define ASSERT(x) assert(x)
bool cache_on=true;
bool ImmutableSnapshotPlanCacheEnabled(){return cache_on;}
bool ThreadLocalSnapshotPlanLeaseEnabled(){return false;}
void RecordThreadLocalSnapshotPlanLeaseHit(){}
class MemoryManager {
 struct SnapshotWritePlanData;
 public:
 using SnapshotRange=std::pair<VAddr,u64>;
 struct SnapshotReadGuard {MemoryManager* owner;};
''' + plan + r'''
 u64 snapshot_plan_cache_identity=1;
 std::atomic<u64> vma_generation{1};
 std::vector<int> replay_ranges;
 unsigned calls=0; bool fail=false; u64 alias=0x8000;
 bool BuildSnapshotWriteRangesUncached(const SnapshotReadGuard&,VAddr va,u64 n,
   std::vector<SnapshotRange>& writes,std::vector<SnapshotRange>& aliases){
   ++calls; if(fail || va>std::numeric_limits<VAddr>::max()-n) return false;
   writes={{va,n},{alias,n}}; aliases=writes;return true;
 }
 bool BuildSnapshotWritePlan(const SnapshotReadGuard&,VAddr,u64,SnapshotWritePlan&);
};
''' + methods + build + r'''
int main(){
 MemoryManager m; MemoryManager::SnapshotReadGuard guard{&m};
 MemoryManager::SnapshotWritePlan a,b;
 assert(m.BuildSnapshotWritePlan(guard,0x1000,64,a));
 assert(m.calls==1); assert(a.SiblingAliasRanges().size()==1);
 assert(a.SiblingAliasRanges()[0].first==0x8000);
 assert(m.BuildSnapshotWritePlan(guard,0x1000,64,b));
 assert(m.calls==1); assert(a.AliasRanges().data()==b.AliasRanges().data());
 // Dirty bytes are deliberately NOT cached: only topology ranges. Remapping
 // changes generation and leaves retained old plans immutable and alive.
 m.alias=0x9000; ++m.vma_generation;
 assert(m.BuildSnapshotWritePlan(guard,0x1000,64,b));assert(m.calls==2);
 assert(b.SiblingAliasRanges()[0].first==0x9000);
 assert(a.SiblingAliasRanges()[0].first==0x8000);
 assert(m.BuildSnapshotWritePlan(guard,0x1000,65,b));assert(m.calls==3);
 // A direct-mapped slot collision replaces the cache entry, not old leases.
 assert(m.BuildSnapshotWritePlan(guard,0x1400,64,b));assert(m.calls==4);
 assert(a.SiblingAliasRanges()[0].first==0x8000);
 auto moved=std::move(a);assert(moved.SiblingAliasRanges()[0].first==0x8000);
 m.replay_ranges.push_back(1);
 assert(m.BuildSnapshotWritePlan(guard,0x1400,64,b));
 assert(m.BuildSnapshotWritePlan(guard,0x1400,64,b));assert(m.calls==6);
 m.replay_ranges.clear();cache_on=false;
 assert(m.BuildSnapshotWritePlan(guard,0x1400,64,b));assert(m.calls==7);
 cache_on=true; ++m.vma_generation; m.fail=true;
 assert(!m.BuildSnapshotWritePlan(guard,0x1400,64,b));assert(b.AliasRanges().empty());
 m.fail=false;assert(m.BuildSnapshotWritePlan(guard,0x1400,64,b));assert(m.calls==9);
 assert(!m.BuildSnapshotWritePlan(guard,UINT64_MAX-10,64,b));assert(b.AliasRanges().empty());
 MemoryManager another;another.snapshot_plan_cache_identity=2;
 MemoryManager::SnapshotReadGuard other_guard{&another};another.alias=0xa000;
 assert(another.BuildSnapshotWritePlan(other_guard,0x1000,64,b));
 assert(another.calls==1);assert(b.SiblingAliasRanges()[0].first==0xa000);
 assert(moved.SiblingAliasRanges()[0].first==0x8000);
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-immutable-plan-') as directory:
            path, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            path.write_text(source)
            args = [str(path), f'/Fe:{exe}'] if msvc else [str(path), '-o', str(exe)]
            built = subprocess.run(compiler+args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout+built.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stdout+run.stderr)


if __name__ == '__main__':
    unittest.main()

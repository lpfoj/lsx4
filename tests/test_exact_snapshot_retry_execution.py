"""Execute production conflict export/retry code with deterministic page doubles."""
import subprocess
import shutil
import tempfile
import unittest
from pathlib import Path
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

def block(text, start):
    pos = text.index(start)
    brace = text.index('{', pos)
    depth = 1
    end = brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[pos:end]

class ExactSnapshotRetry(unittest.TestCase):
    def execute(self, source):
        compiler, env, msvc = compiler_command()



        source = r'''
#ifdef NDEBUG
#error LSX4 host execution tests require active assertions
#endif
#ifdef _WIN32
#include <stdlib.h>
namespace { struct Lsx4HostAssertStderr {
 Lsx4HostAssertStderr(){_set_error_mode(_OUT_TO_STDERR);}
} lsx4_host_assert_stderr; }
#endif
''' + source
        with tempfile.TemporaryDirectory(prefix='lsx4-snapshot-retry-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            result = subprocess.run(compiler+args, cwd=directory, env=env, capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            try:
                result = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True, timeout=30)
            except subprocess.TimeoutExpired as failure:
                preserved = Path(tempfile.mkdtemp(prefix='lsx4-host-timeout-'))
                shutil.copyfile(cpp, preserved/'test.cpp')
                shutil.copyfile(exe, preserved/'test.exe')
                self.fail('Host execution exceeded30s; exact source/executable preserved in '+str(preserved))
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)

    def test_exact_retry_does_not_dirty_two_gigabytes(self):
        text = (ROOT/'funnel-arm/src/video_core/buffer_cache/memory_tracker.h').read_text()
        function = block(text, 'const auto mark_exact_snapshot_retry =') + ';'
        self.execute(r'''
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <limits>
#include <vector>
#include <utility>
using u64=uint64_t; using VAddr=u64;
enum class Type {CPU};
struct Manager {
 u64 base, cpuBytes=0, staleBytes=0, stamp=0;
 u64 GetCpuAddr(){return base;}
 void MarkSnapshotStale(u64,u64 bytes,u64 s){staleBytes+=bytes;stamp=s;}
 template<Type, bool> void ChangeRegionState(u64,u64 bytes,u64 s){cpuBytes+=bytes;stamp=s;}
};
struct Slice {Manager* manager; u64 offset,size;};
int main(){
 const u64 query_cpu_range=0x1000000000ULL;
 u64 query_size=2ULL*1024*1024*1024;
 bool exact_snapshot_retry=true;
 Manager a{query_cpu_range}, b{query_cpu_range+query_size/2};
 std::vector<Slice> slices{{&a,0,query_size/2},{&b,0,query_size/2}};
 std::vector<std::pair<VAddr,u64>> snapshot_conflicts;
''' + function + r'''
 assert(!mark_exact_snapshot_retry(7));
 snapshot_conflicts={{query_cpu_range+4096,4096}};
 assert(mark_exact_snapshot_retry(7));
 assert(a.cpuBytes==4096 && a.staleBytes==4096 && a.stamp==7 && b.cpuBytes==0);
 snapshot_conflicts={{b.base-4096,8192}};
 assert(mark_exact_snapshot_retry(8));
 assert(a.cpuBytes==8192 && b.cpuBytes==4096 && b.stamp==8);
 // Validate the whole conflict list before committing any partial changes.
 snapshot_conflicts={{a.base,4096},{a.base+query_size,4096}};
 assert(!mark_exact_snapshot_retry(9)); assert(a.cpuBytes==8192);
 snapshot_conflicts={{a.base,UINT64_MAX}};
 assert(!mark_exact_snapshot_retry(9));
 snapshot_conflicts={{a.base,0}}; assert(!mark_exact_snapshot_retry(9));
 snapshot_conflicts={{a.base,4096}};
 exact_snapshot_retry=false; assert(!mark_exact_snapshot_retry(9));
 assert(a.cpuBytes==8192 && a.staleBytes==8192);
}
''')
        self.assertIn('canonical_alias_free && !is_written &&', text)
        self.assertIn('snapshot_alias_ranges.empty() && !RegionManager::HashMode()', text)
        self.assertEqual(text.count('if (mark_exact_snapshot_retry(interrupted_host_stamp))'), 2)

    def test_production_untrack_exports_before_consuming_conflicts(self):
        text = (ROOT/'funnel-arm/src/video_core/page_manager.cpp').read_text()
        function = block(text, '    bool UntrackDescriptorSnapshotWrite(\n')
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <array>
#include <vector>
#include <utility>
using u64=uint64_t; using VAddr=u64;
constexpr u64 ADDRESS_BITS=48, PAGE_BITS=12, PAGE_SIZE=4096, PAGES_PER_LOCK=64;
namespace Core {using MemoryPermission=int;}
namespace boost::container {template<class T,int> using small_vector=std::vector<T>;}
namespace Common {
 template<class A,class B> auto DivCeil(A a,B b){return (a+b-1)/b;}
 struct RangeLockGuard {template<class T> RangeLockGuard(T,T){}};
}
#define ASSERT_MSG(c,...) assert(c)
struct PageState {int descriptor_snapshot_write_watcher=1;int WatcherPerms(){return descriptor_snapshot_write_watcher?1:3;}};
struct Impl {
 std::array<int,4> locks{}; std::array<PageState,256> states{}; std::array<bool,256> conflicts{};
 PageState& State(size_t p){return states[p];}
 bool DescriptorSnapshotConflicted(size_t p){return conflicts[p];}
 void SetDescriptorSnapshotConflict(size_t p,bool b){conflicts[p]=b;}
 void PublishWriteWatcherHazard(size_t,PageState&){}
 void AdvanceFaultGeneration(size_t,bool){}
 void Protect(VAddr,u64,Core::MemoryPermission,bool){}
''' + function + r'''
};
int main(){
 Impl p; std::vector<std::pair<VAddr,u64>> out;
 p.conflicts[3]=p.conflicts[4]=p.conflicts[9]=true;
 p.states[3].descriptor_snapshot_write_watcher=0;
 assert(!p.UntrackDescriptorSnapshotWrite(0,16*PAGE_SIZE,&out));
 assert(out.size()==2 && out[0].first==3*PAGE_SIZE && out[0].second==2*PAGE_SIZE);
 assert(out[1].first==9*PAGE_SIZE && out[1].second==PAGE_SIZE);
 assert(!p.conflicts[3] && !p.conflicts[4] && !p.conflicts[9]);
 for(int i=0;i<16;i++) assert(p.states[i].descriptor_snapshot_write_watcher==0);
 Impl clean; out.clear(); assert(clean.UntrackDescriptorSnapshotWrite(0,16*PAGE_SIZE,&out));
 assert(out.empty());
 Impl legacy; legacy.conflicts[2]=true;
 assert(!legacy.UntrackDescriptorSnapshotWrite(0,16*PAGE_SIZE));
 assert(!legacy.conflicts[2]);
}
''')
        self.assertIn('if (conflicted || state.descriptor_snapshot_write_watcher == 0)', function)
        self.assertIn('conflicts == nullptr && ExecutorSinglePageDescriptorSnapshotFastPathEnabled()', function)

if __name__ == '__main__':
    unittest.main()

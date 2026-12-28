"""Execute the actual alias-probe guard selection with a nonrecursive lock."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class SnapshotGuardReuse(unittest.TestCase):
    def test_alias_probe_reuses_live_fex_or_external_guard(self):
        text = (ROOT / 'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text()
        start = text.index('        std::optional<SnapshotReadGuard> initial_guard;')
        end = text.index('        log_compute_dma_phase("before-initial-sibling-plan")', start)
        production = text[start:end]
        source = r'''
#include <cassert>
#include <optional>
#include <utility>
struct Memory {
 bool held=false; int acquires=0, releases=0;
 struct Guard {
  Memory* owner;
  explicit Guard(Memory& m):owner(&m){assert(!m.held);m.held=true;++m.acquires;}
  Guard(Guard&& g):owner(std::exchange(g.owner,nullptr)){}
  ~Guard(){if(owner){assert(owner->held);owner->held=false;++owner->releases;}}
 };
 Guard AcquireSnapshotReadGuard(){return Guard{*this};}
};
using SnapshotReadGuard=Memory::Guard;
int main(){
 for(int mode=0;mode<4;++mode){
  Memory primary, externalMemory; auto* memory=&primary;
  std::optional<SnapshotReadGuard> external, fex_snapshot_guard;
  if(mode==1 || mode==3) fex_snapshot_guard.emplace(primary.AcquireSnapshotReadGuard());
  if(mode==2 || mode==3) external.emplace(externalMemory.AcquireSnapshotReadGuard());
  auto* external_snapshot_guard=external ? &*external:nullptr;
  auto log_compute_dma_phase=[](const char*){};
  {
''' + production + r'''
   auto* expected=external ? &*external:fex_snapshot_guard ? &*fex_snapshot_guard:&*initial_guard;
   assert(memory_guard==expected && memory_guard->owner->held);
   assert(primary.acquires==(mode==2 ? 0:1));
   assert(initial_guard.has_value()==(mode==0));
  }
  // Borrowing never releases the caller's guard or opens a protection gap.
  assert(primary.held==fex_snapshot_guard.has_value());
  assert(externalMemory.held==external.has_value());
  external.reset();fex_snapshot_guard.reset();
  assert(primary.acquires==primary.releases);
  assert(externalMemory.acquires==externalMemory.releases);
 }
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-guard-reuse-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            built = subprocess.run(compiler+args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout+built.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stdout+run.stderr)


if __name__ == '__main__':
    unittest.main()

"""Execute real topology guards: a pinned CPU lease must allow its GPU consumer."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class SnapshotTopologyProgress(unittest.TestCase):
    def test_gpu_reader_progress_and_mapping_writer_exclusion(self):
        memory = (ROOT / 'funnel-arm/src/core/memory.h').read_text()
        mutex = (ROOT / 'funnel-arm/src/common/shared_first_mutex.h').read_text()
        mutex = mutex.split('class SharedFirstMutex {', 1)[1].split(
            '// Shared-first mutex with reader recursion', 1)[0]
        guard = memory.split('    class SnapshotReadGuard {', 1)[1].split(
            '    // Immutable topology-derived ranges.', 1)[0]
        topology = re.search(r'    (\S+) unmap_mutex\{\};', memory).group(1)
        source = r'''
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <future>
#include <mutex>
#include <optional>
#include <shared_mutex>
#include <thread>
namespace Common {class SharedFirstMutex {
''' + mutex + '\n}\nclass MemoryManager { public: class SnapshotReadGuard {\n' + guard + r'''
    Common::SharedFirstMutex mutex{};
    __TOPOLOGY__ unmap_mutex{};
    SnapshotReadGuard acquire(){return SnapshotReadGuard{*this};}
};
int main(){
 using namespace std::chrono_literals;
 for(int pass=0;pass<10;++pass){
  MemoryManager memory;
  std::optional<MemoryManager::SnapshotReadGuard> cpu{memory.acquire()};
  std::atomic<bool> writerStarted=false,writerEntered=false;
  // A pending unmap/mprotect must stay exclusive but not starve a GPU reader
  // needed by an already admitted CPU lease. This is the observed wait cycle.
  auto writer=std::async(std::launch::async,[&]{
   writerStarted=true;std::unique_lock topology{memory.unmap_mutex};
   std::unique_lock metadata{memory.mutex};writerEntered=true;
  });
  while(!writerStarted.load()) std::this_thread::yield();
  auto gpu=std::async(std::launch::async,[&]{auto pin=memory.acquire();return 7;});
  bool progress=gpu.wait_for(150ms)==std::future_status::ready;
  assert(!writerEntered.load()); // CPU pin still retains full topology lifetime.
  cpu.reset(); // Also releases a failing old implementation for clean teardown.
  assert(gpu.get()==7);writer.get();
  assert(writerEntered.load());assert(progress);
 }
 // Readers cannot enter while a real mapping mutation owns the topology.
 MemoryManager memory;std::unique_lock mutation{memory.unmap_mutex};
 auto reader=std::async(std::launch::async,[&]{auto pin=memory.acquire();return 9;});
 assert(reader.wait_for(50ms)==std::future_status::timeout);
 mutation.unlock();assert(reader.get()==9);
}
'''.replace('__TOPOLOGY__', topology)
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-topology-progress-') as directory:
            cpp, exe = Path(directory) / 'test.cpp', Path(directory) / 'test.exe'
            cpp.write_text(source)
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            built = subprocess.run(compiler + args, cwd=directory, env=env,
                                   capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()

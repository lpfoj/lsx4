"""A GPU fence must publish through a CPU-held mapping lease, without upgrading it."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_backing_write_protection_execution import MEMORY, HEADER, render
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class BackingRetirementProgress(unittest.TestCase):
    def test_fence_progress_with_pinned_cpu_and_pending_mapping_writer(self):



        source = render(MEMORY.read_text(), HEADER.read_text() if HEADER.exists() else '')
        mutex = (ROOT / 'funnel-arm/src/common/shared_first_mutex.h').read_text()
        mutex = mutex.split('class SharedFirstMutex {', 1)[1].split(
            '// Shared-first mutex with reader recursion', 1)[0]
        source = source.replace('using u8=uint8_t;', '''
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <optional>
#include <thread>
namespace Common {class SharedFirstMutex {
''' + mutex + '\n}\nusing u8=uint8_t;')
        source = source.replace('std::shared_mutex', 'Common::SharedFirstMutex')
        case = r'''
using namespace std::chrono_literals;
for (int pass=0;pass<10;++pass) {
 std::optional<Core::MemoryManager::SnapshotReadGuard> cpu{std::in_place,m};
 std::atomic<bool> writer_started=false,writer_entered=false;
 auto writer=std::async(std::launch::async,[&]{
  writer_started=true; std::unique_lock lock{m.mutex}; writer_entered=true;
 });
 while(!writer_started.load())std::this_thread::yield();
 auto fence=std::async(std::launch::async,[&]{
  return m.TryWriteBacking(reinterpret_cast<void*>(base+64),source.data(),16);
 });
 bool progressed=fence.wait_for(150ms)==std::future_status::ready;
 require(!writer_entered.load(),"mapping writer entered a pinned CPU lease");
 cpu.reset(); // Let the old defective implementation terminate cleanly too.
 bool published=fence.get(); writer.get();
 require(progressed,"retirement blocked behind its CPU consumer's mapping lease");
 require(published,"retirement publication failed");
 require(std::memcmp(m.impl.bytes.data()+64,source.data(),16)==0,"fence bytes differ");
}
// Exclusive metadata mutation must still exclude a backing publisher.
std::unique_lock mutation{m.mutex};
auto fence=std::async(std::launch::async,[&]{
 return m.TryWriteBacking(reinterpret_cast<void*>(base+64),source.data(),16);
});
bool excluded=fence.wait_for(50ms)==std::future_status::timeout;
mutation.unlock(); require(fence.get(),"post-mutation fence failed");
require(excluded,"backing write raced exclusive mapping mutation");
'''
        source = source.replace('std::printf("PASS guarded backing publication:',
                                case + '\nstd::printf("PASS guarded backing publication:')
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-retirement-progress-') as directory:
            work = Path(directory)
            cpp, exe = work / 'test.cpp', work / 'test.exe'
            cpp.write_text(source)
            flags = ([str(cpp), f'/Fe:{exe}', f'/Fo:{work}/test.obj'] if msvc else
                     [str(cpp), '-pthread', '-o', str(exe)])
            built = subprocess.run(compiler + flags, cwd=work, env=env,
                                   capture_output=True, text=True, timeout=90)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(exe)], cwd=work, capture_output=True,
                                 text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()

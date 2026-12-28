"""Execute the production PS5 numeric thread-id dispatcher and TLS isolation."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_ps4_shader_mbcnt_execution import compiler_command
from tests.test_ps5_semaphore_abi_execution import execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5ThreadIdentity(unittest.TestCase):
    def test_numeric_identity_is_not_a_success_stub_or_pthread_pointer(self):
        text = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        operation = execution.block(text, 'bool TryGuestThreadIdOperation(')
        source = r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <limits>
#include <mutex>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <utility>
#include <vector>
thread_local std::uint64_t g_current_guest_thread_handle{};
''' + operation + r'''
std::uint64_t id(std::string_view nid="EI-5-jlq2dE") {
 std::uint64_t result=~0ull; assert(TryGuestThreadIdOperation(nid,result));return result;
}
int main() {
 std::uint64_t untouched=123;
 assert(!TryGuestThreadIdOperation("aI+OeCz8xrQ",untouched)&&untouched==123);
 assert(!TryGuestThreadIdOperation("unknown",untouched)&&untouched==123);
 assert(id()==0); // No bound guest execution; never invent a host identity.
 g_current_guest_thread_handle=1;
 assert(id()==1&&id("3eqs37G74-s")==1);
 std::mutex mutex;
 std::unordered_map<std::uint64_t,unsigned> guest_tls;
 std::array<std::uint64_t,8> observed{};
 std::atomic<unsigned> admitted{};
 std::vector<std::thread> workers;
 for(unsigned i=0;i<observed.size();++i) workers.emplace_back([&,i]{
   g_current_guest_thread_handle=2+i;
   const auto mine=id(); observed[i]=mine;
   {std::lock_guard lock{mutex};assert(guest_tls.emplace(mine,i).second);}
   ++admitted;while(admitted.load()!=observed.size())std::this_thread::yield();
   {std::lock_guard lock{mutex};assert(guest_tls.at(id())==i);}
   // Runtime's nested-execution binding restores the same guest ID, even
   // though callbacks execute on an already occupied host thread.
   const auto saved=std::exchange(g_current_guest_thread_handle,100+i);
   assert(id()==100+i);g_current_guest_thread_handle=saved;
   assert(id()==mine&&id("3eqs37G74-s")==mine);
 });
 for(auto& worker:workers)worker.join();
 assert(id()==1&&guest_tls.size()==8);
 for(unsigned i=0;i<observed.size();++i)assert(observed[i]==2+i);
 g_current_guest_thread_handle=0x7fffffff;assert(id()==0x7fffffff);
 g_current_guest_thread_handle=0x80000000;assert(id()==0);
 g_current_guest_thread_handle=0x100000001ull;assert(id()==0); // No truncation alias.
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-ps5-thread-id-') as directory:
            cpp, exe = Path(directory)/'identity.cpp', Path(directory)/'identity.exe'
            cpp.write_text(source, encoding='utf-8')
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            built = subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(built.returncode,0,built.stdout+built.stderr)
            ran = subprocess.run([str(exe)],cwd=directory,capture_output=True,text=True,timeout=20)
            self.assertEqual(ran.returncode,0,ran.stdout+ran.stderr)

    def test_dispatch_and_execution_binding(self):
        text=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        dispatcher=execution.block(text,'bool TryInvokeBuiltinHle(')
        self.assertIn('if (TryGuestThreadIdOperation(symbol, result)) return true;',dispatcher)
        self.assertIn('g_current_guest_thread_handle, execution_thread_handle',text)
        self.assertGreaterEqual(text.count('g_current_guest_thread_handle = previous_thread_handle;'),3)
        self.assertIn('thread_local std::uint64_t g_current_guest_thread_handle{};',text)


if __name__ == '__main__':
    unittest.main()

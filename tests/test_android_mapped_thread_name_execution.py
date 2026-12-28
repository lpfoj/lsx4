"""Execute the mapped-thread entry with rename while its native bridge is active."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_android_ps5_terminal_exit_execution import method
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class MappedThreadName(unittest.TestCase):
    def test_bridge_name_is_owned_across_rename_and_termination(self):
        source = (ROOT / 'funnel-arm/src/core/libraries/kernel/threads/pthread.cpp').read_text(encoding='utf-8')
        snapshot = method(source, 'static std::string ExecutorMappedThreadNameSnapshot(')
        actual = method(source, 'static void RunAndroidMappedGuestThread(')
        control = actual.replace('RunAndroidMappedGuestThread(', 'BorrowedNameControl(', 1)
        control = control.replace('const std::string mapped_thread_name = ExecutorMappedThreadNameSnapshot(curthread);', '')
        control = control.replace('mapped_thread_name.c_str()', 'curthread->name.c_str()')
        code = r'''
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
using uint32_t=std::uint32_t;
namespace Libraries::Kernel{
struct PthreadAttrFlags{static constexpr int StackUser=1;};
struct Pthread{std::mutex lock;std::string name;void*(*start_routine)(void*)=nullptr;void*arg=nullptr;
 struct Attr{int flags=PthreadAttrFlags::StackUser;void*stackaddr_attr=nullptr;size_t stacksize_attr=0;}attr;
 struct Native{void Initialize(){}}native_thr;
};}
using namespace Libraries::Kernel;
thread_local Pthread*g_curthread=nullptr;
bool borrowed=false,rename_during_bridge=false;int exits=0,removes=0;std::string expected;
void require(bool b,const char*m){if(!b)throw std::runtime_error(m);}
bool False(int v){return !v;}bool ExecutorAndroidJitActive(){return true;}
static const char*ExecutorAndroidLogTag="test";static constexpr int ANDROID_LOG_INFO=1;
void __android_log_print(int,const char*,const char*,...){ }
void ExecutorTracePthreadLifecycle(const char*,Pthread*,const char*,const void*,const void*,void*ret=nullptr){}
void ExecutorTraceAndroidThreadArg(const char*,Pthread*,const void*,const void*,const char*){}
namespace Common{void SetCurrentThreadName(const char*){}enum class ThreadAffinityClass{GuestCompute};bool ApplyCurrentThreadAffinity(ThreadAffinityClass){return true;}}
namespace Core{void InitializeTLS(){}}
struct Debug{void AddCurrentThreadToGuestList(){}void RemoveCurrentThreadFromGuestList(){removes++;}}DebugState;
void ClearGuestThreadSignalMask(const char*,const char*){}
void WaitForInitialResume(Pthread*,const char*,const char*){}
void(*executor_lsx4_android_wait_guest_worker_slot)(void*,const char*)=nullptr;
uint32_t(*executor_lsx4_android_guest_thread_delay_us)(const char*)=nullptr;
void posix_pthread_exit_returning(void*){exits++;g_curthread=nullptr;}
void*bridge(void*p,void*,void*,const char*name){
 auto*t=static_cast<Pthread*>(p);
 // The old ABI lent this precise allocation across the guest call. Renaming
 // invalidates it; reject without dereferencing freed memory in the control.
 if(name==t->name.c_str()){borrowed=true;return nullptr;}
 require(std::string(name)==expected,"initial name changed");
 if(rename_during_bridge){
  std::atomic<bool>done=false;
  std::thread rename([&]{for(int i=0;i<10000;++i){std::scoped_lock guard(t->lock);t->name=std::string(1024+(i%128),char('a'+i%26));}done=true;});
  while(!done.load())require(std::string(name)==expected,"bridge name changed/freed during rename");
  rename.join();
 }else{std::scoped_lock guard(t->lock);t->name=std::string(8192,'r');require(std::string(name)==expected,"self-rename invalidated bridge argument");}
 return reinterpret_cast<void*>(77);
}
void*(*executor_lsx4_android_run_guest_thread)(void*,void*,void*,const char*)=bridge;
SNAPSHOT
ACTUAL
CONTROL
int main(){try{
 require(ExecutorMappedThreadNameSnapshot(nullptr)=="<unknown>","null snapshot");
 for(bool concurrent:{false,true}){
  Pthread worker;worker.name=std::string(256,'n');expected=worker.name;rename_during_bridge=concurrent;borrowed=false;
  RunAndroidMappedGuestThread(&worker);require(!borrowed,"production borrowed mutable name allocation");
  worker.name=expected;BorrowedNameControl(&worker);require(borrowed,"old borrowed-pointer control did not expose lifetime defect");
 }
 require(exits==4&&removes==4&&g_curthread==nullptr,"termination/TLS cleanup changed");
 std::cout<<"PASS self rename, 10000 concurrent renames, old borrowed-pointer negative control, original termination count\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what();return 1;}}
'''.replace('SNAPSHOT', snapshot).replace('ACTUAL', actual).replace('CONTROL', control)
        with tempfile.TemporaryDirectory(prefix='lsx4-mapped-name-') as raw:
            work = Path(raw)
            cpp, exe = work / 'test.cpp', work / ('test.exe' if os.name == 'nt' else 'test')
            cpp.write_text(code, encoding='utf-8')
            command, env, msvc = compiler_command()
            args = command + [str(cpp), '/Fe:' + str(exe), '/Fo:' + str(work / 'test.obj')] if msvc else command + [str(cpp), '-o', str(exe)]
            result = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())


if __name__ == '__main__':
    unittest.main()

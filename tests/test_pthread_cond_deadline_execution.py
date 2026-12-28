"""Execute production condvar Wait/Sleep against deterministic kernel primitives.

The clock/deadline implementation comes from time.h. Wait/Sleep and wake token
methods are extracted unchanged from production; only queue/semaphore scheduling
is controlled by the harness to exercise timeout/signal/cancel race outcomes.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'funnel-arm/src'


def compiler_command():
    for name in ('c++', 'g++', 'clang++'):
        if compiler := shutil.which(name):
            return [compiler, '-std=c++20', '-O2'], os.environ.copy(), False
    vcvars = Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / (
        'Microsoft Visual Studio/2022/Community/VC/Auxiliary/Build/vcvars64.bat'
    )
    if os.name == 'nt' and vcvars.is_file():
        result = subprocess.run(
            f'"{os.environ.get("COMSPEC", "cmd.exe")}" /d /s /c ""{vcvars}" >nul && set"',
            check=True, capture_output=True, text=True, encoding='mbcs'
        )
        env = os.environ.copy()
        for line in result.stdout.splitlines():
            if '=' in line and not line.startswith('='):
                key, value = line.split('=', 1)
                env[key.upper()] = value
        if compiler := shutil.which('cl.exe', path=env.get('PATH')):
            return [compiler, '/nologo', '/std:c++20', '/EHsc', '/O2'], env, True
    raise unittest.SkipTest('A host C++20 compiler is required')


PREAMBLE = r'''
#include <atomic>
#include <chrono>
#include <functional>
#include <iostream>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <type_traits>
#include <vector>
#if defined(_MSC_VER) && !defined(__clang__)
#define __attribute__(x)
#endif
#include "core/libraries/kernel/time.h"
using namespace Libraries::Kernel;
using namespace std::chrono;
#define __ANDROID__ 1
#define ASSERT_MSG(test, ...) do { if (!(test)) throw std::runtime_error("queue invariant"); } while (false)
#define THR_RELTIME reinterpret_cast<const OrbisKernelTimespec*>(std::intptr_t{-1})
constexpr int ORBIS_OK=0, POSIX_EINVAL=22, POSIX_ETIMEDOUT=60;
static void require(bool value, const char* reason) {
    if (!value) throw std::runtime_error(reason);
}
struct ProbeSemaphore {
    int calls=0, indefinite=0;
    bool clock_is_steady=false;
    std::function<bool(int)> schedule=[](int){return false;};
    std::vector<steady_clock::time_point> steady_deadlines;
    std::vector<system_clock::time_point> realtime_deadlines;
    void release() {}
    bool try_acquire() { return true; }
    void acquire() { ++indefinite; schedule(++calls); }
    template<class Clock, class Duration>
    bool try_acquire_until(std::chrono::time_point<Clock,Duration> deadline) {
        if constexpr (std::is_same_v<Clock,steady_clock>) {
            clock_is_steady=true;
            steady_deadlines.push_back(deadline);
        } else {
            clock_is_steady=false;
            realtime_deadlines.push_back(deadline);
        }
        return schedule(++calls);
    }
};
struct PthreadMutex;
struct Pthread {
    void* wchan=nullptr;
    PthreadMutex* mutex_obj=nullptr;
    bool will_sleep=false, cancelled=false, wake_sema_posted=false;
    int nwaiter_defer=0;
    Pthread* defer_waiters[4]{};
    const char* last_wake_site=nullptr;
    std::mutex wake_sema_mutex;
    ProbeSemaphore wake_sema;
    std::atomic<std::uint64_t> spurious_cond_wakes{0};
    std::string name="test";
    bool ShouldCancel() { return cancelled; }
/*PRODUCTION_SLEEP*/
};
static Pthread* g_curthread=nullptr;
struct PthreadMutex {
    bool owned=true;
    int unlocks=0, relocks=0, recursion=3, relock_result=0;
    int IsOwned(Pthread*) { return owned ? 0 : 77; }
    void CvUnlock(int* count) { *count=recursion; owned=false; ++unlocks; }
    int CvLock(int count) { require(count==recursion,"recursive depth"); owned=true; ++relocks; return relock_result; }
};
using PthreadMutexT=PthreadMutex*;
enum class ClockId { Realtime=0, Monotonic=4 };
struct PthreadCond {
    ClockId clock_id=ClockId::Realtime;
    bool has_user_waiters=false;
    int Wait(PthreadMutexT*,const OrbisKernelTimespec*,u64=0);
};
struct SleepQueue {};
static SleepQueue queue;
static int queue_locks=0;
static void SleepqLock(void*) { require(queue_locks++==0,"double queue lock"); }
static void SleepqUnlock(void*) { require(--queue_locks==0,"queue unlock"); }
static void SleepqAdd(void* cond,Pthread* thread) { thread->wchan=cond; }
static SleepQueue* SleepqLookup(void*) { return &queue; }
static bool SleepqRemove(SleepQueue*,Pthread* thread) { thread->wchan=nullptr; return false; }
static OrbisKernelTimespec guest_clock_now{100,750000000};
static int clock_result=0, clock_reads=0;
namespace Libraries::Kernel {
s32 PS4_SYSV_ABI sceKernelClockGettime(u32 id,OrbisKernelTimespec* out) {
    require(id==ORBIS_CLOCK_MONOTONIC,"selected guest clock");
    ++clock_reads; *out=guest_clock_now; return clock_result;
}
}
static void RecordCondWaitSnapshot(Pthread*,PthreadCond*,PthreadMutex*) {}
static void EraseCondWaitSnapshot(Pthread*,PthreadCond*) {}
static const std::string& ExecutorCondWakeProbeThread() { static std::string empty; return empty; }
static std::atomic_flag ExecutorCondWakeProbeContextDumped{};
static int (*executor_live_get_current_hle_call_site)(...)=nullptr;
static void (*executor_live_dump_current_hle_context)(...)=nullptr;
static void (*executor_live_mono_run_pending_signal_safe_point)()=nullptr;
static std::atomic<std::uint64_t> ExecutorCondWakeProbeGuestReturn{},ExecutorCondWakeProbeGeneration{};
static std::atomic<void*> ExecutorCondWakeProbeTarget{},ExecutorCondWakeProbeWaiter{},ExecutorCondWakeProbeMutex{};
static std::atomic_bool ExecutorCondWakeProbeQuiescent{},ExecutorCondWakeProbeWaiting{};
static void StartCondWakeProbeWatcher() {}
template<class... Args> static void TraceCondWakeProbe(Args...) {}
static bool ExecutorCondSpuriousBackoffDisabled() { return true; }
static void ExecutorCondPersistSpurious(const char*,std::uint64_t) {}
/*PRODUCTION_WAIT*/
'''

HARNESS = r'''
int main() {
 try {
    // A guest epoch100s maps to a host epoch200000s, never to wall-clock1970.
    const auto host=steady_clock::time_point{seconds{200000}};
    auto deadline=KernelWaitDeadline::Monotonic({101,250000000},{100,750000000},host);
    ProbeSemaphore probe;
    deadline.Wait(probe); deadline.Wait(probe);
    require(probe.steady_deadlines.size()==2,"steady route");
    require(probe.steady_deadlines[0]==host+milliseconds{500},"guest epoch conversion and borrow");
    require(probe.steady_deadlines[0]==probe.steady_deadlines[1],"deadline reused");
    KernelWaitDeadline::Monotonic({99,0},{100,0},host).Wait(probe);
    require(probe.steady_deadlines.back()==host,"expired monotonic");
    KernelWaitDeadline::Relative(0,host).Wait(probe);
    require(probe.steady_deadlines.back()==host,"zero relative");
    KernelWaitDeadline::Relative(std::numeric_limits<u64>::max(),host).Wait(probe);
    require(probe.steady_deadlines.back()==steady_clock::time_point::max(),"relative overflow saturation");
    KernelWaitDeadline::Monotonic({std::numeric_limits<s64>::max(),999999999},{0,0},host).Wait(probe);
    require(probe.steady_deadlines.back()==steady_clock::time_point::max(),"absolute overflow saturation");
    KernelWaitDeadline::Realtime({1700000000,123456700}).Wait(probe);
    require(probe.realtime_deadlines.back()==system_clock::time_point{duration_cast<system_clock::duration>(seconds{1700000000}+nanoseconds{123456700})},"realtime epoch");
    KernelWaitDeadline::Realtime({std::numeric_limits<s64>::max(),999999999}).Wait(probe);
    require(probe.realtime_deadlines.back()==system_clock::time_point::max(),"realtime saturation");

    // Execute actual Wait + actual Sleep: three unrelated wakes cannot restart a relative timer.
    {
      Pthread thread; g_curthread=&thread; PthreadMutex mutex; PthreadMutexT ptr=&mutex; PthreadCond cond;
      thread.wake_sema.schedule=[](int n) { return n<4; };
      require(cond.Wait(&ptr,THR_RELTIME,100000)==POSIX_ETIMEDOUT,"relative eventual timeout");
      require(thread.wake_sema.steady_deadlines.size()==4,"spurious retries exercised");
      for(auto d:thread.wake_sema.steady_deadlines) require(d==thread.wake_sema.steady_deadlines[0],"relative deadline restarted");
      require(mutex.owned && mutex.unlocks==1 && mutex.relocks==1 && !thread.wchan && !thread.mutex_obj,"timeout cleanup and mutex reacquisition");
    }
    {
      Pthread thread; g_curthread=&thread; PthreadMutex mutex; PthreadMutexT ptr=&mutex; PthreadCond cond;
      cond.clock_id=ClockId::Monotonic; OrbisKernelTimespec absolute{101,250000000};
      auto before=steady_clock::now();
      require(cond.Wait(&ptr,&absolute)==POSIX_ETIMEDOUT,"monotonic controlled timeout");
      auto after=steady_clock::now();
      auto d=thread.wake_sema.steady_deadlines.at(0);
      require(d>=before+milliseconds{500} && d<=after+milliseconds{500},"Wait honors condattr clock");
      require(clock_reads==1,"clock sampled once");
    }
    // A condition signal which removes the waiter wins even if the semaphore reports timeout.
    {
      Pthread thread; g_curthread=&thread; PthreadMutex mutex; PthreadMutexT ptr=&mutex; PthreadCond cond;
      thread.wake_sema.schedule=[&](int) { thread.wchan=nullptr; return false; };
      require(cond.Wait(&ptr,THR_RELTIME,0)==0,"signal versus timeout arbitration");
      require(mutex.owned && mutex.relocks==1,"signal relocks mutex");
    }
    {
      Pthread thread; g_curthread=&thread; PthreadMutex mutex; PthreadMutexT ptr=&mutex; PthreadCond cond;
      thread.wake_sema.schedule=[&](int) { thread.cancelled=true; return false; };
      require(cond.Wait(&ptr,THR_RELTIME,0)==0,"existing cancellation return");
      require(mutex.owned && mutex.relocks==1 && !thread.wchan && !thread.mutex_obj,"cancel cleanup");
    }
    {
      Pthread thread; g_curthread=&thread; PthreadMutex mutex; PthreadMutexT ptr=&mutex; PthreadCond cond;
      thread.wake_sema.schedule=[&](int) { thread.wchan=nullptr; return true; };
      require(cond.Wait(&ptr,nullptr)==0 && thread.wake_sema.indefinite==1,"indefinite route unchanged");
      require(!thread.wake_sema.clock_is_steady,"indefinite does not read clock");
    }
    {
      Pthread thread; g_curthread=&thread; PthreadMutex mutex; PthreadMutexT ptr=&mutex; PthreadCond cond;
      cond.clock_id=ClockId::Monotonic; OrbisKernelTimespec absolute{101,0}; clock_result=-1;
      require(cond.Wait(&ptr,&absolute)==POSIX_EINVAL,"clock failure returned");
      require(mutex.owned && mutex.unlocks==0 && !thread.wchan,"clock failure precedes queue mutation");
      clock_result=0;
    }
    require(queue_locks==0,"queue balanced");
    std::cout << "condvar deadline semantic checks passed\n";
    return 0;
 } catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
'''


class PthreadCondDeadlineExecutionTests(unittest.TestCase):
    def test_production_wait_deadline_and_races(self):
        header=(SRC/'core/libraries/kernel/threads/pthread.h').read_text(encoding='utf-8')
        condvar=(SRC/'core/libraries/kernel/threads/condvar.cpp').read_text(encoding='utf-8')
        members=header[header.index('    void WakeAll() {'):header.index('    int SetAffinity(')]
        wait=condvar[condvar.index('int PthreadCond::Wait('):condvar.index('int PS4_SYSV_ABI posix_pthread_cond_wait(')]
        source=PREAMBLE.replace('/*PRODUCTION_SLEEP*/',members).replace('/*PRODUCTION_WAIT*/',wait)+HARNESS
        command,env,msvc=compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-cond-deadline-') as tmp:
            path=Path(tmp); cpp=path/'semantic.cpp'; binary=path/('semantic.exe' if os.name=='nt' else 'semantic')
            cpp.write_text(source,encoding='utf-8')
            flags=[f'/I{SRC}',str(cpp),f'/Fe:{binary}'] if msvc else ['-I',str(SRC),str(cpp),'-o',str(binary)]
            build=subprocess.run(command+flags,cwd=tmp,env=env,capture_output=True,text=True,timeout=60)
            self.assertEqual(build.returncode,0,build.stdout+'\n'+build.stderr)
            run=subprocess.run([str(binary)],cwd=tmp,env=env,capture_output=True,text=True,timeout=10)
            self.assertEqual(run.returncode,0,run.stdout+'\n'+run.stderr)
            self.assertIn('semantic checks passed',run.stdout)


if __name__=='__main__':
    unittest.main()

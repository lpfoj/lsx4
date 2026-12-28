"""Execute production thread-termination/collection code under adversarial schedules.

The collector is deliberately run at publication and lock-release boundaries.
Freed objects remain as poisoned sentinels so a late unlock/native cleanup fails
deterministically instead of depending on allocator timing or a physical UAF.
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'funnel-arm/src'


def function(source, signature):
    start = source.index(signature)
    body = source.index('{', start)
    depth = 1
    end = body + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


PREAMBLE = r'''
#include <algorithm>
#include <atomic>
#include <barrier>
#include <cstdint>
#include <functional>
#include <iostream>
#include <limits>
#include <list>
#include <mutex>
#include <set>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
#include "common/scope_exit.h"
#define __ANDROID__ 1
using s32=std::int32_t;
constexpr s32 TidTerminated=1;
static void require(bool b,const char* why) { if(!b) throw std::runtime_error(why); }
#define ASSERT(x) require((x),"production assert")
#define UNREACHABLE() throw std::runtime_error("unreachable")
struct Pthread;
static void CollectAtBoundary();
static bool collecting=false, quarantine=false, join_at_notify=false;
static int native_cleanups=0, collected=0, trace_calls=0, clear_tcb=0;
struct Lifetime {
    bool reclaimed=false, cleanup_done=false, creator_done=true, notified=false;
};
struct ProbeMutex {
    Lifetime* life=nullptr;
    bool is_list=false, locked=false;
    void lock() { require(!life || !life->reclaimed,"locking reclaimed Pthread"); require(!locked,"double lock"); locked=true; }
    void unlock() {
        require(!life || !life->reclaimed,"unlocking reclaimed Pthread mutex");
        require(locked,"unbalanced unlock"); locked=false;
        if(is_list) CollectAtBoundary();
    }
};
enum class PthreadState { Running, Dead };
enum class ThreadFlags : unsigned { None=0, Detached=1, NeedSuspend=2 };
static ThreadFlags operator&(ThreadFlags a,ThreadFlags b) { return ThreadFlags(unsigned(a)&unsigned(b)); }
static bool False(ThreadFlags x) { return unsigned(x)==0; }
struct ProbeTid {
    Pthread* owner=nullptr;
    s32 value=2;
    void store(s32 v);
    void notify_all();
    operator s32() const { return value; }
};
struct Attr { Lifetime* life=nullptr; };
struct NativeThread {
    Lifetime* life=nullptr;
    void CleanupBeforeReturn() {
        require(!life->reclaimed,"native cleanup after reclamation");
        require(!life->cleanup_done,"signal stack cleaned twice");
        life->cleanup_done=true; ++native_cleanups;
        CollectAtBoundary();
    }
};
struct Pthread {
    Lifetime life;
    ProbeMutex lock{&life};
    ProbeTid tid{this};
    Attr attr{&life};
    NativeThread native_thr{&life};
    PthreadState state=PthreadState::Running;
    ThreadFlags flags=ThreadFlags::Detached;
    int refcount=1;
    void* start_routine=nullptr;
    void* arg=nullptr;
    void* ret=nullptr;
    std::string name="worker";
    bool ShouldCollect() { require(!life.reclaimed,"ShouldCollect after reclamation"); return refcount==0 && state==PthreadState::Dead && (flags&ThreadFlags::Detached)==ThreadFlags::Detached; }
};
static Pthread* g_curthread=nullptr;
static Pthread* g_host_bound_thread=nullptr;
namespace Core { static void SetTcbBase(void* p) { require(p==nullptr,"clear TCB"); ++clear_tcb; } }
namespace boost::container { template<class T,int N> using small_vector=std::vector<T>; }
struct ThreadState {
    ProbeMutex thread_list_lock{nullptr,true};
    std::atomic<int> active_threads{2};
    std::set<Pthread*> threads;
    std::list<Pthread*> gc_list;
    void Link(Pthread*,Pthread* t) { threads.insert(t); }
    void TryCollect(Pthread*);
    void RefDelete(Pthread*);
    void PublishThreadTermination(Pthread*);
    void Collect(Pthread*);
    void FreeStack(Attr* a) { require(a->life->cleanup_done && a->life->creator_done && a->life->notified,"guest stack recycled before owners finished"); }
    void Free(Pthread*,Pthread* t) {
        require(!t->lock.locked,"collector destroyed locked target mutex");
        require(t->life.cleanup_done && t->life.creator_done && t->life.notified,"Pthread reclaimed before final owner");
        t->life.reclaimed=true; ++collected;
    }
};
static ThreadState* state=nullptr;
struct ThrState { static ThreadState* Instance() { return state; } };
static void CollectAtBoundary() {
    if(collecting || !state || state->thread_list_lock.locked || state->gc_list.empty()) return;
    collecting=true; state->Collect(nullptr); collecting=false;
}
void ProbeTid::store(s32 v) {
    require(!owner->life.reclaimed,"termination store after free");
    require(owner->life.cleanup_done,"termination published before native cleanup");
    value=v; CollectAtBoundary();
}
void ProbeTid::notify_all() {
    require(!owner->life.reclaimed,"notify after free");
    owner->life.notified=true;
    if(join_at_notify) {
        // The notified joiner immediately detaches and invites collection.
        owner->lock.lock(); owner->flags=ThreadFlags::Detached; state->TryCollect(owner);
    }
    CollectAtBoundary();
    require(!owner->life.reclaimed,"joiner reclaimed target while notifier still uses it");
}
template<class... Args> static void ExecutorTracePthreadLifecycle(const char*,Pthread* t,Args...) {
    require(!t->life.reclaimed,"trace reads recycled Pthread"); ++trace_calls;
}
/*STATE_FUNCTIONS*/
static Pthread* FinalizeThreadState() {
    Pthread* curthread=g_curthread;
    const bool quarantine_fex_identity=quarantine;
/*FINALIZE_TAIL*/
}
/*FINISH*/
struct HostExit {};
[[noreturn]] static void test_pthread_exit(void*) { throw HostExit{}; }
#define pthread_exit test_pthread_exit
/*EXIT*/
#undef pthread_exit
/*TID_HELPER*/
static void CreatorRunsFastChild(Pthread* new_thread) {
    Pthread* curthread=nullptr;
    auto* thread_state=state;
/*CREATOR_PREFIX*/
    g_curthread=new_thread; g_host_bound_thread=new_thread;
    FinishThreadAndReturn();
    require(!new_thread->life.reclaimed,"fast child outlived creator pin");
    require(new_thread->life.cleanup_done,"creator sees finished child");
    // Stand-in for post-create trace/affinity/native-join reads.
    require(new_thread->name=="worker","creator reads changed identity");
    new_thread->life.creator_done=true;
}
static void CreatorSuppressesChild(Pthread* new_thread) {
    Pthread* curthread=nullptr;
    auto* thread_state=state;
/*CREATOR_PREFIX*/
/*SUPPRESSED*/
    require(!new_thread->life.reclaimed,"suppressed child lost creator pin");
    new_thread->life.creator_done=true;
}
static void Reset(ThreadState& s) {
    state=&s; quarantine=false; join_at_notify=false; collecting=false;
    collected=0; native_cleanups=0; trace_calls=0; clear_tcb=0;
}
'''

HARNESS = r'''
int main() {
 try {
    {
        ThreadState s; Reset(s); Pthread child; child.life.creator_done=false;
        CreatorRunsFastChild(&child);
        require(child.life.reclaimed && collected==1 && native_cleanups==1,"creator drops last reference exactly once");
        require(g_curthread==nullptr && g_host_bound_thread==nullptr && clear_tcb==1,"retired TLS bindings cleared");
    }
    {
        ThreadState s; Reset(s); Pthread child; child.flags=ThreadFlags::None;
        s.threads.insert(&child); g_curthread=&child; g_host_bound_thread=&child;
        join_at_notify=true; FinishThreadAndReturn();
        require(child.life.reclaimed && collected==1,"join at notify eventually collects");
        require(native_cleanups==1 && trace_calls==2,"cleanup and final trace remain live");
    }
    {
        ThreadState s; Reset(s); Pthread child; child.life.creator_done=false; quarantine=true;
        CreatorRunsFastChild(&child);
        require(!child.life.reclaimed && child.refcount==1 && collected==0,"FEX quarantine retains one identity reference");
        require(child.life.notified && child.life.cleanup_done,"quarantine still completes guest join contract");
    }
    {
        ThreadState s; Reset(s); Pthread child;
        s.threads.insert(&child); g_curthread=&child; g_host_bound_thread=&child;
        bool exited=false;
        try { ExitThread(); } catch(const HostExit&) { exited=true; }
        require(exited && child.life.reclaimed && native_cleanups==1,"native host callback exits after one cleanup and final release");
        require(g_curthread==nullptr && g_host_bound_thread==nullptr,"native callback retires binding");
    }
    {
        ThreadState s; Reset(s); Pthread child; child.life.creator_done=false;
        child.life.cleanup_done=true; // Suppressed child never allocated a native signal stack.
        CreatorSuppressesChild(&child);
        require(child.life.reclaimed && collected==1 && native_cleanups==0,"suppressed branch releases owner and creator without native cleanup");
    }
    {
        // Exercise actual TryCollect with immediate reclamation at list unlock.
        ThreadState s; Reset(s); Pthread child;
        child.life.cleanup_done=true; child.life.notified=true; child.tid.value=TidTerminated;
        child.state=PthreadState::Dead; child.refcount=0;
        child.lock.lock(); s.TryCollect(&child);
        require(child.life.reclaimed,"ready object collected at list unlock");
    }
    {
        constexpr int workers=16, count=10000;
        std::atomic<s32> last{TidTerminated}; std::barrier start(workers);
        std::vector<s32> ids(workers*count); std::vector<std::thread> threads;
        for(int t=0;t<workers;++t) threads.emplace_back([&,t]{
            start.arrive_and_wait();
            for(int i=0;i<count;++i) require(ReserveGuestThreadId(last,ids[t*count+i]),"early ID exhaustion");
        });
        for(auto& t:threads) t.join();
        std::sort(ids.begin(),ids.end());
        require(std::adjacent_find(ids.begin(),ids.end())==ids.end() && ids.front()==2 && ids.back()==workers*count+1,"unique monotonic guest IDs");
        last=std::numeric_limits<s32>::max()-1; s32 id=0;
        require(ReserveGuestThreadId(last,id) && id==std::numeric_limits<s32>::max(),"last valid guest ID");
        id=-123;
        require(!ReserveGuestThreadId(last,id) && id==-123 && last==std::numeric_limits<s32>::max(),"exhaustion must not wrap or reuse sentinel");
    }
    std::cout<<"production lifecycle: creator, join/notify, quarantine, collector unlock, TLS clear passed\n";
    std::cout<<"production TID: 160000 concurrent unique IDs and overflow boundary passed\n";
    return 0;
 } catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
'''


class PthreadLifetimeExecutionTests(unittest.TestCase):
    def test_production_collection_and_identity_schedules(self):
        pthread = (SRC/'core/libraries/kernel/threads/pthread.cpp').read_text(encoding='utf-8')
        state = (SRC/'core/libraries/kernel/threads/thread_state.cpp').read_text(encoding='utf-8')
        finalize = function(pthread, 'static Pthread* FinalizeThreadState()')
        tail = finalize[finalize.index('    auto* thread_state = ThrState::Instance();'):finalize.rfind('}')]
        start = pthread.index('#ifdef __ANDROID__\n    // One running-thread reference')
        end = pthread.index('    ExecutorTracePthreadLifecycle("linked"', start)
        creator = pthread[start:end] + '#endif\n'
        start = pthread.index('        new_thread->ret = nullptr;', pthread.index('int PS4_SYSV_ABI posix_pthread_create_name_np('))
        end = pthread.index('        ExecutorTracePthreadLifecycle("suppressed"', start)
        suppressed = pthread[start:end]
        funcs = '\n'.join(function(state, name) for name in (
            'void ThreadState::Collect(', 'void ThreadState::TryCollect(',
            'void ThreadState::RefDelete(', 'void ThreadState::PublishThreadTermination('
        ))
        cpp = (PREAMBLE.replace('/*STATE_FUNCTIONS*/', funcs)
               .replace('/*FINALIZE_TAIL*/', tail)
               .replace('/*FINISH*/', function(pthread, 'static void FinishThreadAndReturn()'))
               .replace('/*EXIT*/', function(pthread, 'static void ExitThread()'))
               .replace('/*TID_HELPER*/', function(pthread, 'static bool ReserveGuestThreadId('))
               .replace('/*SUPPRESSED*/', suppressed)
               .replace('/*CREATOR_PREFIX*/', creator) + HARNESS)
        command, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-thread-life-') as tmp:
            folder = Path(tmp); source = folder/'semantic.cpp'
            binary = folder/('semantic.exe' if os.name=='nt' else 'semantic')
            source.write_text(cpp, encoding='utf-8')
            flags = [f'/I{SRC}',str(source),f'/Fe:{binary}'] if msvc else ['-I',str(SRC),str(source),'-o',str(binary)]
            build = subprocess.run(command+flags,cwd=tmp,env=env,text=True,capture_output=True,timeout=60)
            self.assertEqual(build.returncode,0,build.stdout+'\n'+build.stderr)
            run = subprocess.run([str(binary)],cwd=tmp,env=env,text=True,capture_output=True,timeout=30)
            self.assertEqual(run.returncode,0,run.stdout+'\n'+run.stderr)
            self.assertIn('production lifecycle:',run.stdout)
            self.assertIn('160000 concurrent unique IDs',run.stdout)


if __name__=='__main__':
    unittest.main()

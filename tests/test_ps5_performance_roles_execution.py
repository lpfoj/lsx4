"""Execute explicit PS5 role lifetime and actual shared ADPF membership selection."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
HEADER=ROOT/'src/executor/ps5_desktop/performance_thread_roles.h'
HINT=(ROOT/'src/executor/android_performance_hint.cpp').read_text()
RUNTIME=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()

class Ps5PerformanceRoles(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def preamble(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cctype>
#include <cstdlib>
#include <string>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <vector>
using namespace Lsx4::Ps5Desktop;
'''

    def test_lifetime_bounded_slots_exact_tid_tokens_duplicate_and_concurrency(self):
        self.execute(self.preamble()+r'''
int main(){PerformanceThreadRoles roles;
 auto a=roles.Register(1,PerformanceThreadRole::GameMain);assert(a);
 assert(!roles.Register(1,PerformanceThreadRole::GuestWorker));
 assert(!roles.Register(0,PerformanceThreadRole::GuestWorker));
 assert(!roles.Register(2,PerformanceThreadRole::None));
 roles.Unregister(1,a+1);assert(roles.Read()[0].tid==1);
 roles.Unregister(1,a);auto b=roles.Register(1,PerformanceThreadRole::Command);assert(b>a);
 roles.Unregister(1,a);assert(roles.Read()[0].token==b);
 for(int tid=2;tid<=64;++tid)assert(roles.Register(tid,PerformanceThreadRole::GuestWorker));
 assert(!roles.Register(65,PerformanceThreadRole::GuestWorker));
 auto snapshot=roles.Read();roles.Unregister(1,b);assert(snapshot[0].tid==1);
 assert(roles.Register(65,PerformanceThreadRole::GuestWorker));
 auto filled=roles.Read();auto old_worker=filled[0];
 assert(old_worker.role==PerformanceThreadRole::GuestWorker);
 assert(roles.Register(999,PerformanceThreadRole::GameMain));
 roles.Unregister(old_worker.tid,old_worker.token);
 assert(roles.Read()[0].tid==999); // Stale scope cannot erase priority metadata.
 // Process registry scopes remove exact owners, nested refused scope is inert.
 {ScopedPerformanceThreadRole outer(100,PerformanceThreadRole::GameMain);
  {ScopedPerformanceThreadRole nested(100,PerformanceThreadRole::Command);}
  auto live=PerformanceThreadRoles::Process()->Read();
  assert(std::count_if(live.begin(),live.end(),[](auto&e){return e.tid==100&&e.role==PerformanceThreadRole::GameMain;})==1);
 }
 auto gone=PerformanceThreadRoles::Process()->Read();
 for(auto&e:gone)assert(e.tid!=100);
 std::atomic<bool> go{};std::vector<std::thread> workers;
 for(int i=0;i<16;++i)workers.emplace_back([&,i]{while(!go.load())std::this_thread::yield();
  for(int j=0;j<2000;++j){ScopedPerformanceThreadRole scope(1000+i,PerformanceThreadRole::GuestWorker);
   auto rows=PerformanceThreadRoles::Process()->Read();
   assert(std::count_if(rows.begin(),rows.end(),[&](auto&e){return e.tid==1000+i;})==1);}
 });go=true;for(auto&worker:workers)worker.join();
 auto end=PerformanceThreadRoles::Process()->Read();for(auto&e:end)assert(!e.tid);
}
''')

    def test_real_adpf_selects_main_command_and_bounded_active_dependencies_not_dead_tid(self):
        enum=execution.block(HINT,'enum class CriticalThreadRole {')+';'
        classifier=execution.block(HINT,'CriticalThreadRole ClassifyCriticalThread(')
        candidate=execution.block(HINT,'struct ThreadCandidate {')+';'
        select=execution.block(HINT,'ThreadSet FindCriticalThreads(')
        self.execute(self.preamble()+r'''
struct ThreadSet {std::vector<std::int32_t> tids,latency_tids;std::string description;};
struct State {std::unordered_map<std::int32_t,std::uint64_t> previous_cpu_ticks;};
struct dirent {char d_name[24]{};};
struct DIR {std::vector<dirent> entries;unsigned position{};};
std::unordered_map<int,std::string> names;std::unordered_map<int,std::uint64_t> ticks;
DIR* opendir(const char*){auto*p=new DIR;for(auto&[tid,name]:names){dirent e{};
 auto text=std::to_string(tid);std::copy(text.begin(),text.end(),e.d_name);p->entries.push_back(e);}return p;}
dirent* readdir(DIR*p){return p->position<p->entries.size()?&p->entries[p->position++]:nullptr;}
void closedir(DIR*p){delete p;}
std::string ReadThreadName(std::int32_t tid){auto it=names.find(tid);return it==names.end()?std::string{}:it->second;}
std::uint64_t ReadThreadCpuTicks(std::int32_t tid){auto it=ticks.find(tid);return it==ticks.end()?0:it->second;}
constexpr int SYS_gettid=0;int syscall(int){return 999;}
''' + enum+classifier+candidate+select+r'''
int main(){auto*roles=PerformanceThreadRoles::Process();State state;
 // Observed PS5 failure: all anonymous names => fallback contains only caller.
 names={{1,"ps4run-intent-a"},{2,"ps5-command"}};ticks={{1,50},{2,100}};
 auto old=FindCriticalThreads(state);assert(old.tids==std::vector<int>{999});
 auto main=roles->Register(1,PerformanceThreadRole::GameMain);
 auto command=roles->Register(2,PerformanceThreadRole::Command);
 auto dead=roles->Register(666,PerformanceThreadRole::GameMain); // NOT /proc/self/task
 std::vector<std::uint64_t> tokens;
 for(int i=10;i<22;++i){names[i]="ps4run-intent-a";ticks[i]=i;
  tokens.push_back(roles->Register(i,PerformanceThreadRole::GuestWorker));}
 auto selected=FindCriticalThreads(state);
 assert(selected.tids.size()==11&&selected.latency_tids==std::vector<int>({1,2}));
 assert(std::find(selected.tids.begin(),selected.tids.end(),666)==selected.tids.end());
 for(int i=13;i<22;++i)assert(std::find(selected.tids.begin(),selected.tids.end(),i)!=selected.tids.end());
 // Refresh ranks the SAME bounded dependencies by recent CPU activity.
 ticks[10]+=10000;auto refreshed=FindCriticalThreads(state);
 assert(refreshed.tids.size()==11&&std::find(refreshed.tids.begin(),refreshed.tids.end(),10)!=refreshed.tids.end());
 roles->Unregister(1,main);names.erase(1);auto stopped=FindCriticalThreads(state);
 assert(std::find(stopped.tids.begin(),stopped.tids.end(),1)==stopped.tids.end());
 // Existing named role classification still works, including graphics/audio.
 names[10]="UnityGfxDeviceW";names[11]="FMOD Mixer";
 auto named=FindCriticalThreads(state);assert(std::find(named.latency_tids.begin(),named.latency_tids.end(),10)!=named.latency_tids.end());
 roles->Unregister(2,command);roles->Unregister(666,dead);
 for(int i=10;i<22;++i)roles->Unregister(i,tokens[i-10]);
}
''')

    def test_runtime_registration_covers_real_native_lifetimes_not_hle_hits(self):
        job=execution.block(RUNTIME,'bool ExecuteGen5CommandJob(')
        self.assertIn('static thread_local const Lsx4::Ps5Desktop::ScopedPerformanceThreadRole',job)
        self.assertIn('PerformanceThreadRole::Command',job)

        start=RUNTIME.index('thread_name = std::move(thread_name)]()')
        worker=RUNTIME[start:RUNTIME.index('});',start)]
        self.assertLess(worker.index('ScopedPerformanceThreadRole'),worker.index('executor_lsx4_ps5_runtime_execute'))
        self.assertIn('DrainGuestThreadKeys',worker)
        self.assertIn('std::array<char, 16> host_name{}',worker)
        self.assertIn('pthread_setname_np(pthread_self(), host_name.data())',worker)
        self.assertNotIn('Common::SetCurrentThreadName',worker)
        main=execution.block(RUNTIME,'extern "C" int executor_lsx4_ps5_runtime_launch_eboot(')
        self.assertIn('PerformanceThreadRole::GameMain',main)
        self.assertIn('#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)',main)
        generic=execution.block(RUNTIME,'std::uint64_t InvokeRuntimeHle(')
        self.assertNotIn('PerformanceThreadRole',generic)
        self.assertNotIn('PerformanceThreadRole',execution.block(RUNTIME,'std::int32_t DispatchPs5FexHle('))
        self.assertIn('std::min(MaxDependencyThreads, dependency_threads.size())',HINT)
        self.assertIn('current_nice > -4',HINT)
        self.assertNotIn('CriticalThreadNiceTarget',HINT)

if __name__=='__main__':unittest.main()

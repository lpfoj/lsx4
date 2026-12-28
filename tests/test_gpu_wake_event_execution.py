"""Execute GPU wake event and exact Liverpool publication/wait/cleanup bodies.

Android syscall handling runs against deterministic kernel compare-and-enqueue;
host threads force predicate-to-sleep and heterogeneous-waiter schedules. No
device, real-time sleep or polling-based recovery is involved.
"""
from pathlib import Path
import os,subprocess,tempfile,unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT=Path(os.environ.get('LSX4_GPU_WAKE_ROOT',Path(__file__).resolve().parents[1]))
SOURCE_DIR=Path(os.environ.get('LSX4_GPU_WAKE_CANDIDATE',ROOT/'funnel-arm/src/video_core/amdgpu'))
COMMON_DIR=Path(os.environ.get('LSX4_GPU_WAKE_COMMON',ROOT/'funnel-arm/src/common'))

def source(name):
    candidate=SOURCE_DIR/(name+'.candidate')
    return (candidate if candidate.is_file() else SOURCE_DIR/name).read_text()

def extract(text,signature):
    a=text.index(signature);p=text.index('{',a);q=p+1;depth=1
    while depth:
        depth+=(text[q]=='{')-(text[q]=='}');q+=1
    return text[a:q]

PRIMITIVE = r"""
#include <atomic>
#include <condition_variable>
#include <cstdarg>
#include <cstdint>
#include <deque>
#include <functional>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <thread>
#include <vector>
#define __ANDROID__ 1
#include "single_consumer_event.h"
static void require(bool ok,const char* why){if(!ok)throw std::runtime_error(why);}
namespace Kernel {
 struct Node {std::condition_variable cv; bool woke=false;};
 std::mutex mutex;
 std::condition_variable registered;
 std::deque<Node*> nodes;
 int waits=0,wakes=0,rejected=0,registered_count=0;
 int inject_error=0,inject_spurious=0;
 std::function<void()> before_compare;
 void Reset(){
  std::scoped_lock l(mutex);require(nodes.empty(),"active waiter on reset");
  waits=wakes=rejected=registered_count=inject_error=inject_spurious=0;before_compare={};
 }
 void UntilRegistered(int n){
  std::unique_lock l(mutex);registered.wait(l,[&]{return registered_count>=n;});
 }
}
extern "C" long syscall(long number,...){
 require(number==SYS_futex,"syscall number");
 va_list args;va_start(args,number);
 auto* address=va_arg(args,std::uint32_t*);int op=va_arg(args,int);
 int expected=va_arg(args,int);va_end(args);
 if(op==FUTEX_WAKE_PRIVATE){
  std::scoped_lock l(Kernel::mutex);++Kernel::wakes;
  require(expected==1,"only one dedicated GPU consumer may wake");
  if(!Kernel::nodes.empty()){
   auto* n=Kernel::nodes.front();Kernel::nodes.pop_front();
   n->woke=true;n->cv.notify_one();
  }
  errno=EPERM;return 1; // Deliberately clobber errno even on success.
 }
 require(op==FUTEX_WAIT_PRIVATE && expected==0,"wait requires pending=0");
 if(Kernel::before_compare){
  auto hook=std::move(Kernel::before_compare);Kernel::before_compare={};hook();
 }
 std::unique_lock l(Kernel::mutex);++Kernel::waits;
 if(Kernel::inject_error){errno=Kernel::inject_error;Kernel::inject_error=0;return -1;}
 if(Kernel::inject_spurious){--Kernel::inject_spurious;errno=EIO;return 0;}
 if(reinterpret_cast<std::atomic<std::uint32_t>*>(address)->load()!=0){
  ++Kernel::rejected;errno=EAGAIN;return -1;
 }
 Kernel::Node node;Kernel::nodes.push_back(&node);++Kernel::registered_count;
 Kernel::registered.notify_all();
 node.cv.wait(l,[&]{return node.woke;});
 errno=EIO;return 0;
}
int main(){
 try{
  {
   Kernel::Reset();Common::SingleConsumerEvent event;
   bool ready=true;errno=EBADF;event.Notify();require(errno==EBADF,"notify preserves errno");
   event.Wait([&]{return ready;});require(Kernel::waits==0,"already ready must not park");
   std::cout<<"PASS ready-before-wait and Notify errno preservation\n";
  }
  {
   Kernel::Reset();Common::SingleConsumerEvent event;bool ready=false;int checks=0;
   Kernel::before_compare=[&]{ready=true;event.Notify();};errno=ENOTTY;
   event.Wait([&]{++checks;return ready;});
   require(checks==2 && Kernel::rejected==1 && errno==ENOTTY,"predicate-to-futex publication");
   std::cout<<"PASS publication after false predicate -> EAGAIN -> recheck, errno preserved\n";
  }
  {
   Kernel::Reset();Common::SingleConsumerEvent event;std::atomic<bool> ready=false;
   std::atomic<int> seen=0;int payload=0;
   std::thread gpu([&]{errno=ERANGE;event.Wait([&]{return ready.load(std::memory_order_acquire);});
     require(errno==ERANGE,"wait preserves errno");seen=payload;});
   Kernel::UntilRegistered(1);payload=12345;ready.store(true,std::memory_order_release);event.Notify();gpu.join();
   require(seen==12345,"new queue payload visibility");
   std::cout<<"PASS blocked consumer receives release/acquire payload and preserves errno\n";
  }
  for(int inject:{EINTR,EAGAIN,0}){
   Kernel::Reset();Common::SingleConsumerEvent event;int checks=0;
   if(inject)Kernel::inject_error=inject;else Kernel::inject_spurious=1;
   event.Wait([&]{return ++checks==2;});
   require(checks==2 && Kernel::waits==1,"spurious/interrupted wait must recheck predicate");
  }
  std::cout<<"PASS EINTR, EAGAIN and spurious-success outcomes recheck without authorizing work\n";
  {
   Kernel::Reset();Common::SingleConsumerEvent event;bool ready=false;int checks=0;
   event.Wait([&]{
     ++checks;
     if(checks==1){ready=true;event.Notify();return false;}
     return ready;
   });
   require(Kernel::rejected==1 && checks==2,"publication within predicate window");
   std::cout<<"PASS concurrent publication during predicate evaluation remains pending\n";
  }
  {
   Kernel::Reset();Common::SingleConsumerEvent event;int checks=0;
   event.Notify();event.Notify();event.Notify();
   Kernel::inject_spurious=1;
   event.Wait([&]{return ++checks==2;});
   require(checks==2 && Kernel::waits==1,"stale pending signal cannot authorize work");
   std::cout<<"PASS coalesced stale notifications do not bypass false work predicate\n";
  }
  {
   Kernel::Reset();Common::SingleConsumerEvent event;
   Kernel::inject_error=EFAULT;bool caught=false;errno=EDOM;
   try{event.Wait([]{return false;});}catch(const std::system_error& e){caught=e.code().value()==EFAULT;}
   require(caught && errno==EDOM,"unexpected futex failure must not spin");
   std::cout<<"PASS unexpected kernel error propagates, no silent busy loop\n";
  }
  // Each publication channel uses the same primitive and its own readiness bit.
  // The separate producer CV is deliberately asleep; it is not eligible for a
  // futex wake and cannot steal the single GPU wake.
  for(int reason=0;reason<5;++reason){
   Kernel::Reset();Common::SingleConsumerEvent event;std::atomic<unsigned> reasons=0;
   std::mutex producer_mutex;std::condition_variable producer_cv;
   std::atomic<bool> producer_registered=false;bool producer_ready=false;
   std::thread producer([&]{std::unique_lock l(producer_mutex);producer_registered=true;producer_registered.notify_one();producer_cv.wait(l,[&]{return producer_ready;});});
   producer_registered.wait(false);
   std::thread gpu([&]{event.Wait([&]{return reasons.load(std::memory_order_acquire)!=0;});});
   Kernel::UntilRegistered(1);reasons.store(1u<<reason,std::memory_order_release);event.Notify();gpu.join();
   {std::scoped_lock l(producer_mutex);producer_ready=true;}producer_cv.notify_all();producer.join();
   require(Kernel::wakes==1,"only dedicated GPU wake");
  }
  std::cout<<"PASS queue/command/stop/terminal/memory readiness with unrelated producer CV asleep\n";
  {
   Kernel::Reset();Common::SingleConsumerEvent event;std::atomic<int> produced=0,ack=0;
   std::thread gpu([&]{for(int i=1;i<=500;++i){event.Wait([&]{return produced.load(std::memory_order_acquire)>=i;});ack.store(i);ack.notify_one();}});
   for(int i=1;i<=500;++i){produced.store(i,std::memory_order_release);event.Notify();auto v=ack.load();while(v<i){ack.wait(v);v=ack.load();}}
   gpu.join();require(ack==500,"handoff sequence");
   std::cout<<"PASS 500 ordered event handoffs without sleeps, timeout recovery or polling\n";
  }
  return 0;
 }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
"""

INTEGRATION_BODY = r"""
#include <array>
#include <queue>
#include <semaphore>
#include <stop_token>
#include <utility>
using u32=std::uint32_t;using u64=std::uint64_t;using VAddr=u64;
#define ASSERT(x) require(x,"production invariant")
namespace Common{
 struct Policy{int cpu_gpu_dual_thread=2,cpu_gpu_sync=2;};static Policy policy;
 static Policy GetCpuTuningPolicy(){return policy;}
 enum class CpuTuningEvent{CpuGpuSyncs};static void NoteCpuTuningEvent(CpuTuningEvent){}
 template<class T>using UniqueFunction=std::function<T()>;
}
namespace vk{enum class Result{eTimeout};}
static std::atomic<u32> executor_active_parked_waits{1};
static int destroyed[16]{};
struct Task{
 struct Handle{int id=0;explicit operator bool()const{return id!=0;}void destroy(){++destroyed[id];}};
};
struct Queue{
 struct Submits{
  std::deque<std::pair<Task::Handle,u64>> q;
  void emplace(Task::Handle t,u64 epoch){q.emplace_back(t,epoch);}
  bool empty()const{return q.empty();}
  Task::Handle front(){return q.front().first;}
  void pop(){q.pop_front();}
 }submits;
 int ccb_buffer_offset=7,dcb_buffer_offset=9;
};
struct FakeRasterizer{
 std::atomic<bool> terminal{false};
 void MarkDeviceTerminal(vk::Result,const char*){terminal=true;}
 void FlushPendingGnmDmaTransfers(){}
};
struct ProcessThread{
 std::stop_source stop;bool joined=false;std::thread* thread=nullptr;
 void request_stop(){stop.request_stop();}void join(){if(thread&&thread->joinable())thread->join();joined=true;}
};
struct Liverpool{
 static constexpr u32 NumTotalQueues=2,GfxQueueId=0;
 static constexpr u32 AdaptiveCpuGpuQueueHighWater=64,AdaptiveCpuGpuQueueLowWater=32;
 std::mutex submit_mutex;
 std::condition_variable_any submit_cv;
 Common::SingleConsumerEvent gpu_wake_event;
 std::array<Queue,2> mapped_queues{};
 std::atomic<u32> num_commands{0},num_submits{0},num_mapped_queues{1};
 std::atomic<bool> submit_done{false};
 std::atomic<u64> submit_ready_mask{0},executor_wait_event_generation{1};
 u64 executor_parked_memory_wait_mask=0;
 bool executor_completion_flush_pending=false;
 int clear_parked=0;
 u64 published_command_epoch=0,completed_command_epoch=0;
 std::queue<std::pair<u64,Common::UniqueFunction<void>>> command_queue;
 FakeRasterizer renderer;FakeRasterizer* rasterizer=&renderer;
 ProcessThread process_thread;
 bool IsRendererTerminal()const{return renderer.terminal.load();}
 bool IsGpuThread()const{return false;}
 void ClearParkedMemoryWaitsForExecutor(){executor_parked_memory_wait_mask=0;++clear_parked;}
 void NotifyMemoryPublicationForExecutor(VAddr,u64)noexcept;
 bool PublishSubmit(u32,Task::Handle,u32*);
 void ProcessCommands();void MarkRendererTerminal(const char*)noexcept;void Shutdown();
 /*SUBMITDONE*/
 /*SEND*/
 void WaitWork(){const auto stoken=process_thread.stop.get_token();/*INITIALWAIT*/}
 void WaitMemory(u64 observed_wait_generation){const auto stoken=process_thread.stop.get_token();/*GPUWAIT*/}
 void CancelAtStop(){
  const auto stoken=process_thread.stop.get_token();
  std::array<Task::Handle,NumTotalQueues> active_tasks{mapped_queues[0].submits.front(),{}};
  std::array<u64,NumTotalQueues> active_task_command_epochs{17,0};
  while(num_submits||num_commands){
   ProcessCommands();
   const bool renderer_terminal=IsRendererTerminal()||stoken.stop_requested();
   /*CANCEL*/
  }
  require(!active_tasks[0] && active_task_command_epochs[0]==0,"active aliases cleared");
 }
};
/*METHODS*/
"""

INTEGRATION_MAIN = r"""
int main(){try{
 {
  Kernel::Reset();Liverpool l;std::thread gpu([&]{l.WaitWork();});Kernel::UntilRegistered(1);
  u32 count=0;require(l.PublishSubmit(1,Task::Handle{1},&count),"publish accepted");gpu.join();
  require(count==1&&l.num_mapped_queues==2&&l.mapped_queues[1].submits.front().id==1,"published queue visible");
  std::cout<<"PASS actual PublishSubmit wakes idle consumer with full metadata visibility\n";
 }
 {
  Kernel::Reset();Liverpool l;std::thread gpu([&]{l.WaitWork();});Kernel::UntilRegistered(1);
  l.SubmitDone();gpu.join();require(l.submit_done && l.mapped_queues[0].dcb_buffer_offset==0,"submitdone publication");
  std::cout<<"PASS actual SubmitDone wake and buffer-offset publication\n";
 }
 for(int mode=0;mode<3;++mode){
  Kernel::Reset();Liverpool l;Common::policy.cpu_gpu_sync=mode==1?0:2;
  std::atomic<int> work=0;
  std::thread gpu([&]{l.WaitWork();l.ProcessCommands();});Kernel::UntilRegistered(1);
  if(mode==0)l.SendCommand<true>([&]{++work;});else l.SendCommand([&]{++work;});
  gpu.join();require(work==1&&l.num_commands==0&&l.completed_command_epoch==1,"command execution and release");
 }
 std::cout<<"PASS all three actual SendCommand branches + ProcessCommands callback/epoch/sem release\n";
 {
  Kernel::Reset();Liverpool l;executor_active_parked_waits=0;
  std::thread gpu([&]{l.WaitWork();});Kernel::UntilRegistered(1);
  l.MarkRendererTerminal("test");gpu.join();require(l.IsRendererTerminal(),"terminal publication");
  executor_active_parked_waits=1;
  std::cout<<"PASS actual Liverpool terminal entry wakes idle consumer without memory watchers\n";
 }
 {
  Kernel::Reset();Liverpool l;l.executor_parked_memory_wait_mask=1;
  std::thread gpu([&]{l.WaitMemory(1);});Kernel::UntilRegistered(1);
  l.NotifyMemoryPublicationForExecutor(0x200000000,4);gpu.join();
  require(l.executor_wait_event_generation==2,"exact generation retained");
  std::cout<<"PASS actual memory notification and actual parked predicate\n";
 }
 {
  Kernel::Reset();Liverpool l;l.executor_parked_memory_wait_mask=1;
  l.num_submits=2;l.mapped_queues[0].submits.emplace(Task::Handle{2},0);l.mapped_queues[0].submits.emplace(Task::Handle{3},0);
  std::thread gpu([&]{l.WaitMemory(1);l.CancelAtStop();});Kernel::UntilRegistered(1);
  l.process_thread.thread=&gpu;
  // Execute the unchanged candidate destructor body (renamed for the harness).
  l.Shutdown();
  require(destroyed[2]==1&&destroyed[3]==1&&l.num_submits==0&&l.mapped_queues[0].submits.empty(),"stop cancels each handle once");
  require(l.process_thread.joined,"join requested after notification");
  std::cout<<"PASS actual parked stop wake + existing cancellation block; active/front alias destroyed once\n";
 }
 std::cout<<"PASS production event integration\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
"""

LOW_WATER = r"""
#include <atomic>
#include <condition_variable>
#include <functional>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <thread>
namespace Common{struct Policy{int cpu_gpu_sync=1;};Policy GetCpuTuningPolicy(){return{};}}
void require(bool b,const char*s){if(!b)throw std::runtime_error(s);}
struct TracedMutex{
 std::mutex mutex;std::atomic<bool> contended=false;
 void lock(){if(!mutex.try_lock()){contended=true;contended.notify_all();mutex.lock();}}
 void unlock(){mutex.unlock();}
};
struct HookCv{
 std::condition_variable_any cv;std::function<void()> before_registration;
 template<class L,class P>void wait(L&l,P p){while(!p()){
  if(before_registration){auto f=std::move(before_registration);before_registration={};f();}
  cv.wait(l);
 }}
 void notify_all(){cv.notify_all();}
};
struct Liverpool{
 TracedMutex submit_mutex;HookCv submit_cv;
 std::atomic<unsigned> num_submits{33};static constexpr unsigned AdaptiveCpuGpuQueueLowWater=32;
 bool IsRendererTerminal()const{return false;}
 void Producer(){std::unique_lock lock{submit_mutex};/*WAIT*/}
 void Retire(){num_submits.fetch_sub(1,std::memory_order_release);/*NOTIFY*/}
};
int main(){
 Liverpool l;std::atomic<bool> predicate_failed=false,allow_registration=false,returned=false;
 l.submit_cv.before_registration=[&]{predicate_failed=true;predicate_failed.notify_all();allow_registration.wait(false);};
 std::thread producer([&]{l.Producer();returned=true;});
 predicate_failed.wait(false);
 std::thread gpu([&]{l.Retire();});
 // The notifier must stop at submit_mutex while Main is between predicate and
 // actual registration. No elapsed-time assumption or scheduling retry is used.
 l.submit_mutex.contended.wait(false);
 require(l.num_submits==32&&!returned,"low-water update reached predicate/park window");
 allow_registration=true;allow_registration.notify_all();
 gpu.join();producer.join();require(returned&&l.num_submits==32,"must wake without drain to zero");
 std::cout<<"PASS actual low-water notify handshake: forced predicate-to-registration race wakes at32, no full drain\n";
}
"""


class GpuWakeEventExecution(unittest.TestCase):
    def compile_run(self,code):
        with tempfile.TemporaryDirectory(prefix='lsx4-gpu-wake-') as temporary:
            folder=Path(temporary)
            for rel,data in {
                'linux/futex.h':'#pragma once\n#define FUTEX_WAIT_PRIVATE 128\n#define FUTEX_WAKE_PRIVATE 129\n',
                'sys/syscall.h':'#pragma once\n#define SYS_futex 202\n',
                'unistd.h':'#pragma once\nextern "C" long syscall(long,...);\n',
            }.items():
                p=folder/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data)
            p=folder/'test.cpp';p.write_text(code);exe=folder/'test.exe'
            cmd,env,msvc=compiler_command()
            args=cmd+['/I'+str(folder),'/I'+str(COMMON_DIR),str(p),'/Fe:'+str(exe),'/Fo:'+str(folder/'test.obj')] if msvc else cmd+['-I'+str(folder),'-I'+str(COMMON_DIR),str(p),'-pthread','-o',str(exe)]
            r=subprocess.run(args,cwd=folder,env=env,text=True,capture_output=True)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            r=subprocess.run([str(exe)],cwd=folder,text=True,capture_output=True,timeout=20)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)

    def test_android_event_kernel_interleavings(self):
        self.compile_run(PRIMITIVE)

    def test_actual_liverpool_publication_and_parked_stop(self):
        cpp=source('liverpool.cpp');header=source('liverpool.h')
        notify=extract(cpp,'void Liverpool::NotifyMemoryPublicationForExecutor(')
        publish=extract(cpp,'bool Liverpool::PublishSubmit(')
        process=extract(cpp,'void Liverpool::ProcessCommands()')
        terminal=extract(cpp,'void Liverpool::MarkRendererTerminal(')
        submitdone=extract(header,'void SubmitDone() noexcept')
        send=extract(header,'template <bool wait_done = false>')
        gpuwait=extract(cpp,'gpu_wake_event.Wait([this, observed_wait_generation, &stoken]')+');'
        initial=extract(cpp,'gpu_wake_event.Wait([this, &stoken]')+');'
        cancel=extract(cpp,'if (renderer_terminal) {')
        shutdown=extract(cpp,'Liverpool::~Liverpool()').replace('Liverpool::~Liverpool()','void Liverpool::Shutdown()')
        body=INTEGRATION_BODY.replace('/*SUBMITDONE*/',submitdone).replace('/*SEND*/',send).replace('/*INITIALWAIT*/',initial).replace('/*GPUWAIT*/',gpuwait).replace('/*CANCEL*/',cancel).replace('/*METHODS*/','\n'.join([notify,publish,process,terminal,shutdown]))
        self.compile_run(PRIMITIVE[:PRIMITIVE.index('int main(){')]+body+INTEGRATION_MAIN)

    def test_actual_intermediate_low_water_wake(self):
        cpp=source('liverpool.cpp')
        start=cpp.index('} else if (!IsGpuThread() && cpu_policy.cpu_gpu_sync == 1')
        wait=extract(cpp[start:],'submit_cv.wait(lock, [this]')+');'
        start=cpp.index('if (Common::GetCpuTuningPolicy().cpu_gpu_sync == 1)',cpp.index('remaining_submits =\n'))
        notify=extract(cpp[start:],'if (Common::GetCpuTuningPolicy().cpu_gpu_sync == 1)')
        self.compile_run(LOW_WATER.replace('/*WAIT*/',wait).replace('/*NOTIFY*/',notify))

if __name__=='__main__':unittest.main()

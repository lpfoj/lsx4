"""Run production CPU/GPU completion bridge bodies with deferred label publications."""
from pathlib import Path
import os,subprocess,sys,tempfile,unittest
ROOT=Path(os.environ.get('LSX4_PM4_ORDER_ROOT',Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(ROOT))
from tests.test_pthread_cond_deadline_execution import compiler_command
SOURCE=Path(os.environ.get('LSX4_PM4_ORDER_SOURCE',ROOT/'funnel-arm/src/video_core/amdgpu/liverpool.cpp'))
def extract(s,sig):
 a=s.index(sig);b=s.index('{',a);e=b+1;depth=1
 while depth:depth+=(s[e]=='{')-(s[e]=='}');e+=1
 return s[a:e]
PRELUDE=r'''
#include <algorithm>
#include <array>
#include <cstdint>
#include <functional>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>
using u64=uint64_t;using u32=uint32_t;
static void require(bool c,const char*m){if(!c)throw std::runtime_error(m);}
#define ASSERT(c) require(c,"invalid queue")
#define ANDROID_LOG_INFO 0
template<typename...T> void __android_log_print(T...){}
bool dependency_only=false;
bool ExecutorDependencyOnlyHostFlushEnabled(){return dependency_only;}
enum class PM4ItOpcode {WriteData,DmaData,MemSemaphore,CondExec,Rewind,
 IndirectBuffer,IndirectBufferConst,EventWrite,DrawIndex2,DispatchDirect,SetContextReg,EventWriteEop,
 SetConfigReg,SetShReg,SetUconfigReg,DrawIndexAuto,WaitRegMem,Nop};
struct Scheduler {
 u64 current_tick=10;
 u64 CurrentTick()const{return current_tick;}
 std::map<u64,std::vector<std::function<void()>>> published;
 std::vector<u64> waits;
 void WaitRetirement(u64 tick){waits.push_back(tick);
  while(!published.empty()&&published.begin()->first<=tick){
   auto callbacks=std::move(published.begin()->second);published.erase(published.begin());
   for(auto& callback:callbacks)callback();
  }
 }
};
struct Rasterizer {Scheduler scheduler;std::vector<u64>barriers;
 Scheduler& GetScheduler(){return scheduler;}
 void CompletionWaitBarrier(u64 tick){barriers.push_back(tick);}
};
struct Liverpool {
 static constexpr u32 NumTotalQueues=57;
 std::array<u64,NumTotalQueues>executor_pm4_host_completion_ticks{};
 std::array<bool,NumTotalQueues>executor_pm4_gds_cp_sync_pending{};
 Rasterizer r;Rasterizer*rasterizer=&r;bool terminal=false;u32 flushes=0,publishes=0;
 std::map<u64,std::vector<std::function<void()>>> pending;
 bool IsRendererTerminal()const{return terminal;}
 void OrderGpuWorkAfterCompletionForExecutor(u64,u32);
 void SynchronizePm4HostAccessForExecutor(u32);
 void FlushGpuCompletionBatchForExecutor(bool force,bool sync){
  require(force&&sync,"host boundary must publish before retirement wait");++flushes;
  PublishGpuCompletionBatchForExecutor();
 }
 void PublishGpuCompletionBatchForExecutor(){
  ++publishes;
  for(auto&[tick,callbacks]:pending){auto&dst=r.scheduler.published[tick];
   for(auto&callback:callbacks)dst.push_back(std::move(callback));}
  pending.clear();
 }
};
'''
MAIN=r'''
int main(int argc,char**argv){try{
 const std::string test=argv[1];
 if(test=="release"){
  Liverpool p;int label=0,release=0;
  p.pending[5].push_back([&]{label=1;});p.OrderGpuWorkAfterCompletionForExecutor(5,0);
  p.SynchronizePm4HostAccessForExecutor(0);release=1;
  require(!release||label==1,"CPU release overtook the GPU wait and label publication");
 }
 if(test=="reset"){
  Liverpool p;int label=0;p.pending[5].push_back([&]{label=1;});
  p.OrderGpuWorkAfterCompletionForExecutor(5,0);p.SynchronizePm4HostAccessForExecutor(0);label=0;
  p.FlushGpuCompletionBatchForExecutor(true,true);p.r.scheduler.WaitRetirement(5);
  require(label==0,"late GPU sidecar overwrote subsequent PM4 reset");
 }
 if(test=="fastpath"){
  Liverpool p;p.OrderGpuWorkAfterCompletionForExecutor(5,0);p.OrderGpuWorkAfterCompletionForExecutor(9,0);
  p.OrderGpuWorkAfterCompletionForExecutor(7,0);
  require(p.flushes==0&&p.r.scheduler.waits.empty(),"GPU work must remain batched");
  p.SynchronizePm4HostAccessForExecutor(0);
  require(p.r.scheduler.waits==std::vector<u64>{9},"coalesce to last queue dependency");
  p.SynchronizePm4HostAccessForExecutor(0);require(p.flushes==1,"consume dependency once");
 }
 if(test=="queues"){
  Liverpool p;p.OrderGpuWorkAfterCompletionForExecutor(5,0);p.OrderGpuWorkAfterCompletionForExecutor(8,56);
  p.SynchronizePm4HostAccessForExecutor(1);require(p.flushes==0,"independent queue must not wait");
  p.SynchronizePm4HostAccessForExecutor(0);p.SynchronizePm4HostAccessForExecutor(56);
  require(p.r.scheduler.waits==std::vector<u64>({5,8}),"graphics and final compute queue retain independent dependencies");
 }
 if(test=="read"){
  Liverpool p;int indirect=0;p.pending[4].push_back([&]{indirect=42;});
  p.OrderGpuWorkAfterCompletionForExecutor(4,2);
  // A different task/IB on the same hardware queue consumes the persistent dependency.
  p.SynchronizePm4HostAccessForExecutor(2);require(indirect==42,"host indirect fetch observed pre-wait memory");
 }
 if(test=="inert"){
  Liverpool p;p.OrderGpuWorkAfterCompletionForExecutor(0,0);p.SynchronizePm4HostAccessForExecutor(0);
  p.terminal=true;p.OrderGpuWorkAfterCompletionForExecutor(4,0);p.SynchronizePm4HostAccessForExecutor(0);
  p.terminal=false;p.rasterizer=nullptr;p.OrderGpuWorkAfterCompletionForExecutor(4,0);
  p.SynchronizePm4HostAccessForExecutor(0);require(p.flushes==0&&p.r.barriers.empty(),"terminal/empty paths must be inert");
 }
 std::cout<<"PASS "<<test<<'\n';return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 23;}}
'''
class Execution(unittest.TestCase):
 def test_actual_host_ordering_bodies(self):
  source=SOURCE.read_text();order=extract(source,'void Liverpool::OrderGpuWorkAfterCompletionForExecutor(')
  if 'void Liverpool::SynchronizePm4HostAccessForExecutor(' in source:
   bridge=extract(source,'void Liverpool::SynchronizePm4HostAccessForExecutor(')
  else:

   order=order.replace('const u64 gpu_tick)', 'const u64 gpu_tick, const u32 qid)')
   bridge='void Liverpool::SynchronizePm4HostAccessForExecutor(const u32) {}'
  code=PRELUDE+'\n'+order+'\n'+bridge+'\n'+MAIN
  with tempfile.TemporaryDirectory(prefix='lsx4-host-order-')as temp:
   p=Path(temp);src=p/'test.cpp';exe=p/('test.exe'if os.name=='nt'else'test');src.write_text(code)
   cmd,env,msvc=compiler_command();args=cmd+[str(src),'/Fe:'+str(exe),'/Fo:'+str(p/'test.obj')]if msvc else cmd+[str(src),'-o',str(exe)]
   run=subprocess.run(args,cwd=p,env=env,capture_output=True,text=True);self.assertEqual(run.returncode,0,run.stdout+run.stderr)
   for case in ['release','reset','fastpath','queues','read','inert']:
    with self.subTest(case=case):
     run=subprocess.run([str(exe),case],capture_output=True,text=True,timeout=15)
     self.assertEqual(run.returncode,0,run.stdout+run.stderr);print(run.stdout.strip())
 def test_packet_boundaries_are_wired_for_both_queues(self):
  source=SOURCE.read_text()
  self.assertIn('OrderGpuWorkAfterCompletionForExecutor(sidecar_dependency_tick, 0);',source)
  self.assertIn('OrderGpuWorkAfterCompletionForExecutor(sidecar_dependency_tick, vqid + 1);',source)
  self.assertIn('ExecutorPm4UsesHostMemory(opcode, header, packet_words, false)',source)
  self.assertIn('ExecutorPm4UsesHostMemory(opcode, header, packet_total_words, true)',source)
  classification=extract(source,'static bool ExecutorPm4UsesHostMemory(')
  for name in ['WriteData','DmaData','MemSemaphore','CondExec','Rewind','IndirectBuffer','IndirectBufferConst','EventWrite']:
   self.assertIn('case PM4ItOpcode::'+name+':',classification)
  for name in ['DrawIndex2','DispatchDirect','SetContextReg','EventWriteEop']:
   self.assertNotIn('case PM4ItOpcode::'+name+':',classification)
if __name__=='__main__':unittest.main()

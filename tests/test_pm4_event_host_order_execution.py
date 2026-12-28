"""Execute the production packet classifier and ordering bridge with delayed labels."""
from pathlib import Path
import os,subprocess,sys,tempfile,unittest
ROOT=Path(os.environ.get('LSX4_PM4_ORDER_ROOT',Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(ROOT))
from tests.test_pm4_host_completion_order_execution import PRELUDE,extract,compiler_command
SOURCE=Path(os.environ.get('LSX4_PM4_ORDER_SOURCE',ROOT/'funnel-arm/src/video_core/amdgpu/liverpool.cpp'))
PACKETS=r'''
enum class EventType : u32 {SoVgtStreamoutFlush=31,PixelPipeStatDump=57};
enum class EventIndex : u32 {Other=0,ZpassDone=1,CacheFlush=7};
template<unsigned Shift,unsigned Bits,class T> struct Field {
 u32 raw;T Value()const{return static_cast<T>((raw>>Shift)&((1u<<Bits)-1));}
};
struct PM4Header{u32 header;};
struct PM4CmdEventWrite {
 u32 header;union {u32 event_control;Field<0,6,EventType>event_type;Field<8,4,EventIndex>event_index;};
};
static_assert(sizeof(PM4CmdEventWrite)==8);
'''
MAIN=r'''
int main(int argc,char**argv){try{
 const std::string test=argv[1];PM4CmdEventWrite packet{};
 const auto*header=reinterpret_cast<const PM4Header*>(&packet);
 if(test=="event_matrix"){
  for(u32 engine=0;engine<2;++engine)for(u32 index=0;index<16;++index)for(u32 type=0;type<64;++type){
   packet.event_control=(index<<8)|type;
   const bool memory=!engine&&index==1&&type==57;
   require(ExecutorPm4UsesHostMemory(PM4ItOpcode::EventWrite,header,2,engine)==memory,
    "non-memory EVENT_WRITE unnecessarily serializes parser and GPU");
  }
 }
 if(test=="memory_packets"){
  for(auto opcode:{PM4ItOpcode::WriteData,PM4ItOpcode::DmaData,PM4ItOpcode::MemSemaphore,
      PM4ItOpcode::CondExec,PM4ItOpcode::Rewind,PM4ItOpcode::IndirectBuffer,PM4ItOpcode::IndirectBufferConst})
   for(bool engine:{false,true})require(ExecutorPm4UsesHostMemory(opcode,nullptr,0,engine),"host access lost its ordering fence");
  for(auto opcode:{PM4ItOpcode::DrawIndex2,PM4ItOpcode::DispatchDirect,PM4ItOpcode::SetContextReg,PM4ItOpcode::EventWriteEop})
   for(bool engine:{false,true})require(!ExecutorPm4UsesHostMemory(opcode,nullptr,0,engine),"device command became a host barrier");
 }
 if(test=="short_packet"){
  require(ExecutorPm4UsesHostMemory(PM4ItOpcode::EventWrite,nullptr,1,false),"short graphics event must remain conservative without reading payload");
  require(!ExecutorPm4UsesHostMemory(PM4ItOpcode::EventWrite,nullptr,0,true),"compute event is inert and must not inspect payload");
 }
 if(test=="deferred_release"){
  for(u32 q:{0u,1u,56u}){
   Liverpool p;int label=0;p.pending[5].push_back([&]{label=1;});p.OrderGpuWorkAfterCompletionForExecutor(5,q);
   packet.event_control=31; // Streamout-flush event has no host memory side effect.
   if(ExecutorPm4UsesHostMemory(PM4ItOpcode::EventWrite,header,2,q!=0))p.SynchronizePm4HostAccessForExecutor(q);
   require(p.flushes==0&&label==0&&p.executor_pm4_host_completion_ticks[q]==5,
     "inert event must retain, rather than consume, the queue's pending dependency");
   if(ExecutorPm4UsesHostMemory(PM4ItOpcode::WriteData,nullptr,0,q!=0))p.SynchronizePm4HostAccessForExecutor(q);
   require(label==1&&p.r.scheduler.waits==std::vector<u64>{5},"subsequent host release overtook GPU completion");
   label=0;p.FlushGpuCompletionBatchForExecutor(true,true);p.r.scheduler.WaitRetirement(5);
   require(label==0,"late completion overwrote a subsequent host reset");
  }
 }
 if(test=="statistics_write"){
  Liverpool p;int label=0;p.pending[8].push_back([&]{label=1;});p.OrderGpuWorkAfterCompletionForExecutor(8,0);
  packet.event_control=(1<<8)|57;
  if(ExecutorPm4UsesHostMemory(PM4ItOpcode::EventWrite,header,4,false))p.SynchronizePm4HostAccessForExecutor(0);
  require(label==1&&p.flushes==1,"graphics statistics store overtook GPU completion");
 }
 std::cout<<"PASS "<<test<<'\n';return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 23;}}
'''
class Execution(unittest.TestCase):
 def test_actual_event_classifier_and_host_ordering(self):
  source=SOURCE.read_text(encoding='utf-8')
  classifier=extract(source,'static bool ExecutorPm4UsesHostMemory(')
  if 'const PM4Header* header' not in classifier:
   classifier=classifier.replace('const PM4ItOpcode opcode)','const PM4ItOpcode opcode, const PM4Header*, const size_t, const bool)')


  dma_default='bool ExecutorGpuOnlyGdsFillPacket(const PM4Header*, size_t) { return false; }\n'

  dma_default+='bool ExecutorDeferredOcclusionQueryDumpEnabled() { return false; }\n'
  dma_default+='bool ExecutorGpuGdsDmaPacket(const PM4Header*, size_t) { return false; }\n'
  dma_default+='bool ExecutorInertRegisterDmaPacket(const PM4Header*, size_t) { return false; }\n'
  code=PRELUDE+PACKETS+dma_default+classifier+extract(source,'void Liverpool::OrderGpuWorkAfterCompletionForExecutor(')+extract(source,'void Liverpool::SynchronizePm4HostAccessForExecutor(')+MAIN
  with tempfile.TemporaryDirectory(prefix='lsx4-event-order-')as temp:
   p=Path(temp);src=p/'test.cpp';exe=p/('test.exe'if os.name=='nt'else'test');src.write_text(code,encoding='utf-8')
   cmd,env,msvc=compiler_command();args=cmd+[str(src),'/Fe:'+str(exe),'/Fo:'+str(p/'test.obj')]if msvc else cmd+[str(src),'-o',str(exe)]
   run=subprocess.run(args,cwd=p,env=env,capture_output=True,text=True);self.assertEqual(run.returncode,0,run.stdout+run.stderr)
   for case in ['event_matrix','memory_packets','short_packet','deferred_release','statistics_write']:
    with self.subTest(case=case):
     run=subprocess.run([str(exe),case],capture_output=True,text=True,timeout=15)
     self.assertEqual(run.returncode,0,run.stdout+run.stderr);print(run.stdout.strip())
if __name__=='__main__':unittest.main()

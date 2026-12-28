"""Execute the real all-parked consumer branch with deferred GPU retirement."""
from pathlib import Path
import os,subprocess,tempfile,unittest

ROOT=Path(os.environ.get('LSX4_PARKED_COMPLETION_TEST_ROOT',Path(__file__).resolve().parents[1]))

def branch(source):
    start=source.index('if (executor_parked_memory_wait_mask != 0) {',source.index('void Liverpool::Process(std::stop_token stoken)'))
    pos=source.index('{',start)+1;depth=1
    while depth:
        depth+=(source[pos]=='{')-(source[pos]=='}');pos+=1
    return source[start:pos]

PREAMBLE=r'''
#include <atomic>
#include <vector>
#include <chrono>
#include <cassert>
using u64=unsigned long long;using u32=unsigned;
struct StopToken{bool stop_requested()const{return false;}};
struct Liverpool{
 u64 executor_parked_memory_wait_mask=1,executor_deferred_wait_flush_mask=0;
 bool executor_completion_flush_pending=false,recorded_gpu_work=false;
 std::vector<int> executor_completion_batch,executor_typed_completion_batch;
 std::atomic<u64> executor_wait_event_generation{0},submit_ready_mask{0};
 std::atomic<u32> num_commands{0};
 u64 executor_parked_event_sleep_count=0,executor_parked_event_sleep_ns=0,executor_parked_event_wake_count=0;
 unsigned flushes=0,publications=0,submits=0,sleeps=0;
 bool submitted=false,published=false,retired=false,external_producer=false;
 unsigned label=0;u64 gpu_tick=5966;
 bool IsRendererTerminal()const{return false;}
 u64 ParkedQueueMaskForExecutor()const{return executor_parked_memory_wait_mask;}
 void RefreshParkedMemoryWaitsForExecutor(){if(label==1){executor_parked_memory_wait_mask=0;submit_ready_mask=1;}}
 void FlushGpuCompletionBatchForExecutor(bool force,bool synchronization_wait){
  assert(force&&synchronization_wait);assert(label==0&&!retired);
  ++flushes;
  if(!executor_completion_batch.empty()||!executor_typed_completion_batch.empty()||recorded_gpu_work){published=true;++publications;}
  executor_completion_batch.clear();executor_typed_completion_batch.clear();
  if(recorded_gpu_work){submitted=true;++submits;recorded_gpu_work=false;}
  executor_completion_flush_pending=false;
 }
 struct Wake{Liverpool* p;template<class P>void Wait(P predicate){
  ++p->sleeps;assert(p->label==0&&!p->retired);
  // A condition-variable wait cannot submit or publish GPU work. Only an
  // already-published callback whose actual tick retires can release it.
  assert(p->external_producer||(p->published&&p->submitted));
  p->gpu_tick=5967;p->retired=true;p->label=1;++p->executor_wait_event_generation;
  assert(predicate());
 }}gpu_wake_event{this};
 u64 Run(u64 initial_ready=0){
  StopToken stoken;const u64 valid_queue_mask=3;u64 ready_mask=initial_ready;
  for(unsigned iteration=0;iteration<3;++iteration){
   if(ready_mask==0){PRODUCTION_BRANCH}
   break;
  }
  return ready_mask;
 }
};
int main(){
 // Vivo: graphics parked before compute produced three completion writes.
 // The old deferred-wait bit remains zero; none of tick 5967 was submitted.
 for(bool typed:{false,true}){
  Liverpool p;p.recorded_gpu_work=true;p.executor_completion_flush_pending=true;
  (typed?p.executor_typed_completion_batch:p.executor_completion_batch)={1,1,1};
  assert(p.Run()==1);assert(p.flushes==1&&p.publications==1&&p.submits==1&&p.sleeps==1);
  assert(p.retired&&p.label==1&&p.gpu_tick==5967);
 }
 // Callback-only completion targets an already-submitted tick. Publish it
 // without manufacturing another submission or completing it on the CPU.
 for(bool typed:{false,true}){
  Liverpool p;p.submitted=true;
  (typed?p.executor_typed_completion_batch:p.executor_completion_batch)={1};
  assert(p.Run()==1);assert(p.flushes==1&&p.publications==1&&p.submits==0&&p.retired);
 }
 // Preserve the existing explicit deferred-flush path.
 {Liverpool p;p.recorded_gpu_work=true;p.executor_deferred_wait_flush_mask=1;
  assert(p.Run()==1);assert(p.flushes==1&&p.submits==1&&p.executor_deferred_wait_flush_mask==0);}
 // No pending GPU work: an external memory producer alone owns the wake.
 {Liverpool p;p.external_producer=true;assert(p.Run()==1);assert(p.flushes==0&&p.submits==0);}
 // A runnable queue keeps its coalescing; the all-parked branch is not entered.
 {Liverpool p;p.recorded_gpu_work=true;p.executor_completion_flush_pending=true;p.executor_completion_batch={1,1,1};
  assert(p.Run(2)==2);assert(p.flushes==0&&p.sleeps==0&&p.label==0&&p.executor_completion_batch.size()==3);}
 // No parked memory queue: retain existing batching and observation rules.
 {Liverpool p;p.executor_parked_memory_wait_mask=0;p.executor_completion_flush_pending=true;
  assert(p.Run()==0);assert(p.flushes==0&&p.sleeps==0&&p.label==0);}
}
'''

class ParkedCompletionPublication(unittest.TestCase):
    def test_all_parked_branch_publishes_later_producer_before_sleep(self):
        source=(ROOT/'funnel-arm/src/video_core/amdgpu/liverpool.cpp').read_text(encoding='utf-8')
        code=PREAMBLE.replace('PRODUCTION_BRANCH',branch(source))
        from tools.run_host_tests_with_sdk import compiler_command
        command,environment,msvc=compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-parked-completion-') as temporary:
            path=Path(temporary);unit=path/'test.cpp';exe=path/('test.exe' if os.name=='nt' else 'test')
            unit.write_text(code,encoding='utf-8')
            args=command+(['/utf-8',str(unit),'/Fe:'+str(exe),'/Fo:'+str(path/'test.obj')] if msvc else [str(unit),'-o',str(exe)])
            compiled=subprocess.run(args,env=environment,cwd=path,capture_output=True,text=True)
            self.assertEqual(compiled.returncode,0,compiled.stdout+compiled.stderr)
            executed=subprocess.run([str(exe)],cwd=path,capture_output=True,text=True,timeout=15)
            self.assertEqual(executed.returncode,0,executed.stdout+executed.stderr)

if __name__=='__main__':unittest.main()

"""Execute production completion-wait and retirement bodies against ordered labels."""
from pathlib import Path
import os,subprocess,tempfile,unittest,sys
ROOT=Path(os.environ.get('LSX4_COMPLETION_ROOT',Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(ROOT))
from tests.test_pthread_cond_deadline_execution import compiler_command
SOURCE=Path(os.environ.get('LSX4_COMPLETION_SOURCE',ROOT/'funnel-arm/src/video_core/amdgpu/liverpool.cpp'))
def extract(text,signature):
 a=text.index(signature);p=text.index('{',a);q=p+1;depth=1
 while depth:depth+=(text[q]=='{')-(text[q]=='}');q+=1
 return text[a:q]
PRELUDE=r'''
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>
using u8=uint8_t;using u32=uint32_t;using u64=uint64_t;using VAddr=u64;
#define __ANDROID__ 1
#define ANDROID_LOG_INFO 4
#define __android_log_print(...) ((void)0)
#define ASSERT_MSG(c,...) require(c,"assertion")
constexpr u64 operator""_KB(unsigned long long x){return x*1024;}
static void require(bool c,const char*m){if(!c)throw std::runtime_error(m);}
namespace Common {template<class T> T AlignDown(T n,T align){return n/align*align;}}
namespace VideoCore {static bool IsReadbackOptimizationStatsEnabled(){return false;}}
enum class Pm4Engine:u8{Graphics,Compute,Constant};
struct PM4CmdWaitRegMem {
 enum class MemSpace {Register,Memory};struct Field {MemSpace value;MemSpace Value()const{return value;}};
 Field mem_space{MemSpace::Memory};u64 address=0x1000;u32 ref=1,mask=0xffffffff;
 template<class T>T Address()const{return reinterpret_cast<T>(address);}
};
static bool TestWaitRegMemValue(const PM4CmdWaitRegMem&w,u32 value){return (value&w.mask)==w.ref;}
struct Pm4SubmissionState {
 struct CompletionWrite {u64 address,value,gpu_tick;u32 num_bytes;Pm4Engine engine;};
 std::map<u64,std::vector<CompletionWrite>>completion_writes;
};
using Pm4SubmissionStatePtr=std::shared_ptr<Pm4SubmissionState>;
/*PRODUCTION_KEY*/
struct Memory {std::vector<VAddr>aliases;int queries=0;
 bool FindMappedBackingAliases(VAddr,u64,std::vector<VAddr>&out){++queries;out=aliases;return !out.empty();}};
namespace Core {namespace Memory {static ::Memory instance;static ::Memory* Instance(){return &instance;}}}
struct Rasterizer {std::vector<VAddr>opened;
 void UntrackPendingCompletionRead(VAddr a,u64){opened.push_back(a);}};
struct Liverpool {
 std::mutex executor_pending_completion_mutex;
 std::map<ExecutorPendingCompletionWrite,u32>executor_pending_completion_writes;
 std::map<ExecutorPendingCompletionWrite,u32>executor_pending_completion_watched_writes;
 std::map<VAddr,u32>executor_pending_completion_page_refs;
 Rasterizer r;Rasterizer*rasterizer=&r;std::vector<VAddr>resolved;u32 notifications=0;
 u64 ConsumeCompletionWaitForExecutor(const Pm4SubmissionStatePtr&,Pm4Engine,const PM4CmdWaitRegMem&);
 void CompletePendingCompletionWriteForExecutor(VAddr,u64,Pm4Engine,u32,u64);
 bool ResolvePendingCompletionReadForExecutor(VAddr a,u64 n){
  require(n==4,"must resolve only the observed word");resolved.push_back(a);return true;
 }
 void NotifyMemoryPublicationForExecutor(VAddr,u64){++notifications;}
 void add(u64 a,u64 v,u64 tick,u32 bytes=4){++executor_pending_completion_writes[{a,v,tick,bytes,Pm4Engine::Graphics}];}
};
'''
MAIN=r'''
int main(int argc,char**argv){try{
 const std::string which=argc>1?argv[1]:"all";
 auto state=std::make_shared<Pm4SubmissionState>();PM4CmdWaitRegMem wait;
 if(which=="all"||which=="stale"){
  Liverpool p;
  state->completion_writes[0x1000].push_back({0x1000,1,5,4,Pm4Engine::Graphics});
  require(p.ConsumeCompletionWaitForExecutor(state,Pm4Engine::Graphics,wait)==0,
          "retired submission history must not authorize a reset/recycled CPU label");
  require(p.resolved.empty(),"no outstanding writes must not wait");
 }
 state->completion_writes.clear();
 if(which=="all"||which=="reset"){
  Liverpool p;p.add(0x1000,1,5);p.add(0x1000,0,6);
  state->completion_writes[0x1000].push_back({0x1000,0,6,4,Pm4Engine::Graphics});
  require(p.ConsumeCompletionWaitForExecutor(state,Pm4Engine::Graphics,wait)==0,
          "older matching publication must not overtake a later reset");
  require(p.resolved==std::vector<VAddr>{0x1000},"conflict must publish before CPU backing test");
 }
 state->completion_writes.clear();
 if(which=="all"||which=="matching"){
  Liverpool p;p.add(0x1000,1,5);p.add(0x1000,1,6);Core::Memory::instance.queries=0;
  require(p.ConsumeCompletionWaitForExecutor(state,Pm4Engine::Graphics,wait)==6,
          "all matching pending writes use the last dependency");
  require(p.resolved.empty()&&Core::Memory::instance.queries==0,"ordinary path remains GPU-only and allocation-free");
 }
 if(which=="all"||which=="overlap"){
  Liverpool p;p.add(0x1000,0x100000000ULL,7,8);wait.address=0x1004;
  require(p.ConsumeCompletionWaitForExecutor(state,Pm4Engine::Graphics,wait)==7,"upper dword of a 64-bit label");
  p.add(0x1004,0,8);
  require(p.ConsumeCompletionWaitForExecutor(state,Pm4Engine::Graphics,wait)==0&&p.resolved.back()==0x1004,"partial overlapping reset");
 }
 if(which=="all"||which=="alias"){
  Liverpool p;wait.address=0x2000;p.add(0x1000,1,9);Core::Memory::instance.aliases={0x2000,0x1000};
  require(p.ConsumeCompletionWaitForExecutor(state,Pm4Engine::Graphics,wait)==9,"physical alias matching");
  p.add(0x1000,0,10);
  require(p.ConsumeCompletionWaitForExecutor(state,Pm4Engine::Graphics,wait)==0&&p.resolved.back()==0x1000,"physical alias reset ordering");
  Core::Memory::instance.aliases.clear();
 }
 if(which=="all"||which=="duplicates"){
  Liverpool p;const ExecutorPendingCompletionWrite key{0x1000,1,5,8,Pm4Engine::Graphics};
  p.executor_pending_completion_writes[key]=2;p.executor_pending_completion_watched_writes[key]=2;
  p.executor_pending_completion_page_refs[0x1000]=2;
  p.CompletePendingCompletionWriteForExecutor(0x1000,1,Pm4Engine::Graphics,8,5);
  require(p.executor_pending_completion_writes[key]==1&&p.r.opened.empty(),"duplicate publication retains identity/protection until its final callback");
  p.CompletePendingCompletionWriteForExecutor(0x1000,1,Pm4Engine::Graphics,8,5);
  require(p.executor_pending_completion_writes.empty()&&p.executor_pending_completion_watched_writes.empty()&&
          p.executor_pending_completion_page_refs.empty()&&p.r.opened==std::vector<VAddr>{0x1000},"final duplicate retires all retained watchers once");
  require(p.notifications==2,"both actual writes notify waiters");
 }
 std::cout<<"PASS stale history, ordered reset, matching fast path, overlapping 64-bit label, physical aliases, duplicate retirement\n";
 return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 23;}}
'''
class Execution(unittest.TestCase):
 def test_actual_publication_bodies(self):
  source=SOURCE.read_text();header=(ROOT/'funnel-arm/src/video_core/amdgpu/liverpool.h').read_text();prelude=PRELUDE.replace('/*PRODUCTION_KEY*/',extract(header,'struct ExecutorPendingCompletionWrite {')+';');code=prelude+'\n'+extract(source,'u64 Liverpool::ConsumeCompletionWaitForExecutor(')+'\n'+extract(source,'void Liverpool::CompletePendingCompletionWriteForExecutor(')+'\n'+MAIN
  with tempfile.TemporaryDirectory(prefix='lsx4-completion-')as temp:
   p=Path(temp);src=p/'probe.cpp';exe=p/('probe.exe'if os.name=='nt'else'probe');src.write_text(code)
   cmd,env,msvc=compiler_command()
   args=cmd+[str(src),'/Fe:'+str(exe),'/Fo:'+str(p/'probe.obj')]if msvc else cmd+[str(src),'-o',str(exe)]
   r=subprocess.run(args,cwd=p,env=env,capture_output=True,text=True)
   self.assertEqual(r.returncode,0,r.stdout+r.stderr)
   for case in ['stale','reset','matching','overlap','alias','duplicates']:
    with self.subTest(case=case):
     r=subprocess.run([str(exe),case],capture_output=True,text=True,timeout=15)
     self.assertEqual(r.returncode,0,r.stdout+r.stderr);print('PASS',case)
if __name__=='__main__':unittest.main()

"""Execute the bounded PS5 command worker; no phone or game launch."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
PREAMBLE = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (
    ROOT/'src/executor/ps5_desktop/gen5_command_worker.h').as_posix() + '"\n' + r'''
#include <atomic>
#include <cassert>
#include <chrono>
#include <memory>
#include <vector>
#include <stdexcept>
using namespace Lsx4::Ps5Desktop;
struct Job { unsigned id{}; std::unique_ptr<unsigned> payload;
 Job(unsigned n):id(n),payload(std::make_unique<unsigned>(n)){}
 Job(Job&&)=default; Job&operator=(Job&&)=default; Job(const Job&)=delete; };
using Worker=Gen5CommandWorker<Job,2,16>;
struct Model {
 std::mutex mutex; std::condition_variable changed;
 bool entered{},release{}; unsigned fail{},throws{};
 std::vector<unsigned> executed,completed;
 static bool Execute(void*p,Job&j){auto&m=*static_cast<Model*>(p);
  std::unique_lock lock(m.mutex);assert(j.payload&&*j.payload==j.id);
  m.executed.push_back(j.id);m.entered=true;m.changed.notify_all();
  m.changed.wait(lock,[&]{return m.release;});
  if(j.id==m.throws)throw std::runtime_error("failure");
  if(j.id==m.fail)return false;
  m.completed.push_back(j.id);return true;}
 void Wait(){std::unique_lock l(mutex);changed.wait(l,[&]{return entered;});}
 void Release(){std::lock_guard l(mutex);release=true;changed.notify_all();}
};
'''


class CommandWorker(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_whole_ps4_runtime_tokens_unchanged_from_installed_source(self):
        import re, subprocess, tempfile
        archived=Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-codex-aaa-builds-20261014\sons-canonical-image-update-20261017\source-frozen\runtime_api.cpp')
        if not archived.exists():
            self.skipTest('Independently hashed installed source is host-local')
        compiler,env,msvc=support.compiler_command()
        tokens=[]
        with tempfile.TemporaryDirectory(prefix='lsx4-worker-ps4-') as directory:
            cpp=Path(directory)/'compare.cpp'
            for path in (archived, ROOT/'src/executor/ps5_desktop/runtime_api.cpp'):


                source=path.read_text()



                source=source.replace('__LINE__','LSX4_DIAGNOSTIC_SOURCE_LINE')
                cpp.write_text(re.sub(r'^\s*#\s*include[^\n]*','',source,flags=re.M))
                args=['/EP','/D__ANDROID__',str(cpp)] if msvc else ['-E','-P','-D__ANDROID__',str(cpp)]
                result=subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]',result.stdout))
        if tokens[0]!=tokens[1]:
            first=next((i for i,(a,b) in enumerate(zip(*tokens)) if a!=b),min(map(len,tokens)))
            self.fail(f'PS4 token difference at {first}: '+repr([t[max(0,first-12):first+20] for t in tokens]))

    def test_actual_cached_access_and_gpu_admission_reject_reused_owner(self):
        text=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        include='#define LSX4_PS5_DESKTOP_PATH 1\n#define __ANDROID__ 1\n#include "'+(
            ROOT/'src/executor/ps5_desktop/gen5_command_job.h').as_posix()+'"\n'
        registry=support.block(text,'struct RegisteredMapping {')+';\n'
        registry+=support.block(text,'class GuestMappingRegistry {')+';\n'
        functions='\n'.join(support.block(text,n) for n in (
            'bool RangeIsRepresentable(', 'bool RangeContains(', 'bool HasAccessLocked('))
        cache=text[text.index('struct GuestAccessCacheEntry {'):text.index('bool CacheGuestAccess(',text.index('struct GuestAccessCacheEntry {'))]
        context=support.block(text,'class GpuGuestMemoryContext {')
        ctor=support.block(context,'GpuGuestMemoryContext()')
        dtor=support.block(context,'~GpuGuestMemoryContext()')
        owns=support.block(context,'bool Owns(')
        self.execute(include+r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstdlib>
#include <limits>
#include <map>
#include <mutex>
#include <string>
#include <thread>
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
'''+registry+r'''
struct{std::mutex mutex;GuestMappingRegistry mappings;std::atomic<bool>shutdown_requested{};
 size_t active_gpu_memory_contexts{};}g_runtime;
struct{bool ExposeVirtual(uint64_t,size_t){return true;}}g_ps5_immutable_pages;
// Protected-output host exposure is independently tested by the real runtime
// integration suite. This permission-cache fixture must model its fallible
// admission seam rather than omit the new production call.
bool exposure_allowed=true;unsigned exposures{};
bool Ps5OutputBeforeHostExposureLocked(uint64_t address,uint64_t bytes){
 assert(address&&bytes);++exposures;return exposure_allowed;}
'''+functions+cache+'\nclass GpuGuestMemoryContext{public:\n'+ctor+dtor+owns+r'''
 uint64_t admitted_generation_{};
};
int main(){using namespace Lsx4::Ps5Desktop;
 uint64_t value=19;const auto address=reinterpret_cast<uint64_t>(&value);
 g_runtime.mappings.Insert({address,8,3,"original",true});
 Gen5CommandJob job;job.admission_generation=g_runtime.mappings.Generation();
 {Gen5CommandJobScope scope(job);GpuGuestMemoryContext c;
  assert(c.admitted_generation_==job.admission_generation&&g_runtime.active_gpu_memory_contexts==1);
  exposure_allowed=false;assert(!HasAccessLocked(address,8,3)&&exposures==1);exposure_allowed=true;
  assert(HasAccessLocked(address,8,3)&&CacheGuestAccessLocked(address,8,3));
  assert(HasFastCachedAccess(address,8,3)&&HasCachedAccess(address,8,3));
  assert(!HasCachedAccess(address,9,1));
  assert(g_runtime.mappings.EraseExact(address,8,true)==1);
  g_runtime.mappings.Insert({address,8,3,"unrelated replacement",true});
  assert(!c.Owns(g_runtime.mappings.Find(address,8,1)));
  assert(!HasAccessLocked(address,8,1)&&!HasFastCachedAccess(address,8,1));
  assert(!HasCachedAccess(address,8,1)&&!CacheGuestAccessLocked(address,8,1));
 }
 assert(g_runtime.active_gpu_memory_contexts==0);
 // A non-queued access may cache the new owner. A later old queued job must
 // reject even THAT current-generation fast/page/ring cache entry.
 assert(CacheGuestAccessLocked(address,8,3));
 {Gen5CommandJobScope scope(job);GpuGuestMemoryContext c;
  assert(c.admitted_generation_==job.admission_generation);
  assert(!c.Owns(g_runtime.mappings.Find(address,8,1)));
  assert(!HasFastCachedAccess(address,8,1)&&!HasCachedAccess(address,8,1));
  assert(!CacheGuestAccessLocked(address,8,1));}
 job.admission_generation=g_runtime.mappings.Generation();
 {Gen5CommandJobScope scope(job);GpuGuestMemoryContext c;
  assert(c.Owns(g_runtime.mappings.Find(address,8,1))&&HasCachedAccess(address,8,1));
  g_runtime.shutdown_requested=true;assert(!c.Owns(g_runtime.mappings.Find(address,8,1)));}
 g_runtime.shutdown_requested=false;
 assert(g_runtime.mappings.EraseExact(address,8,true)==1);
 g_runtime.mappings.Insert({address,8,1,"read only",true});
 job.admission_generation=g_runtime.mappings.Generation();
 {Gen5CommandJobScope scope(job);assert(!HasAccessLocked(address,8,2));
  assert(!HasCachedAccess(address,8,2)&&!CacheGuestAccessLocked(address,8,2));
  assert(CacheGuestAccessLocked(address,8,1));}
 assert(g_runtime.active_gpu_memory_contexts==0);
}
''')

    def test_owned_commands_partial_spans_writes_and_mapping_owner_ceiling(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(
            ROOT/'src/executor/ps5_desktop/gen5_command_job.h').as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){Gen5CommandJob j;j.address=0x10000;j.admission_generation=7;j.words={1,2,3,4};
 uint32_t out=99;assert(j.Read(j.address+4,&out,4)==true&&out==2);
 assert(!j.Read(j.address+16,&out,4).has_value());assert(out==2);
 assert(j.Read(j.address-1,&out,4)==false&&out==2);
 assert(j.Read(j.address+15,&out,4)==false&&out==2);
 assert(j.Read(UINT64_MAX-1,&out,4)==false&&out==2);
 uint32_t value=37;j.ObserveWrite(j.address+8,&value,4);assert(j.words[2]==37);
 assert(Gen5CommandAdmitsOwner(999)&&Gen5CommandAdmissionGeneration()==0);
 {Gen5CommandJobScope scope(j);assert(Gen5CommandAdmissionGeneration()==7);
  assert(!Gen5CommandAdmitsOwner(0)&&Gen5CommandAdmitsOwner(7)&&!Gen5CommandAdmitsOwner(8));
  Gen5CommandJob nested;nested.admission_generation=3;
  {Gen5CommandJobScope inner(nested);assert(!Gen5CommandAdmitsOwner(4));}
  assert(Gen5CommandAdmissionGeneration()==7);}
 assert(Gen5CommandAdmissionGeneration()==0);
}
''')

    def adapter(self):
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        include=lambda name: '#include "'+(ROOT/'src/executor/ps5_desktop'/name).as_posix()+'"\n'
        prefix='#define LSX4_PS5_DESKTOP_PATH 1\n#define __ANDROID__ 1\n'
        prefix+=include('gen5_command_worker.h')+include('gen5_command_job.h')
        prefix+=r'''
#include <atomic>
#include <cassert>
#include <span>
#include <string>
namespace Lsx4::Translation {struct HleBridgeRequest {std::array<uint64_t,6>integer_arguments{};};}
bool selected=true,native=true,reference_selected=false;
namespace Lsx4::Ps5Desktop {
bool Ps5TitleScopedDiagnosticEnabled(const char*p){
 if(std::string(p)=="diag-ps5-reference-combat-flow-scoped")return reference_selected;
 assert(std::string(p)=="diag-ps5-command-worker-scoped");return selected;}
struct NativeAgcQueues {static bool Valid(uint32_t q){return q==0||(q>=0x20&&q<0x58);}};
enum class PerformanceThreadRole {Command};
struct ScopedPerformanceThreadRole {ScopedPerformanceThreadRole(int,PerformanceThreadRole){}};
}
using Ps5CommandJob=Lsx4::Ps5Desktop::Gen5CommandJob;
using Ps5CommandWorker=Lsx4::Ps5Desktop::Gen5CommandWorker<Ps5CommandJob>;
Ps5CommandWorker g_gen5_command_worker;
struct SuspendGateProbe {
 Lsx4::Ps5Desktop::Gen5SuspendPoint point;
 std::atomic<unsigned>acquisitions{};
 bool Acquire(Lsx4::Ps5Desktop::Gen5SuspendPoint::Owner&owner){
  ++acquisitions;return point.Acquire(owner);}
 void Stop(){point.Stop();}void ResetSession(){point.ResetSession();}
}g_gen5_suspend_point;
struct {void Stop(){}}g_gen5_submission_worker;
std::atomic<bool>g_gen5_submission_worker_active{};
bool DrainGen5SubmissionCompletions(){return true;}
std::atomic<unsigned> resets{};
struct {std::mutex mutex;bool initialized=true;std::atomic<bool>shutdown_requested{};
 struct {void SuspendGraphics(){++resets;}}agc_native_queues;
 struct {uint64_t Generation(){return 7;}}mappings;}g_runtime;
std::mutex g_gen5_command_admission_mutex,g_agc_submit_mutex;
thread_local bool g_gen5_direct_submit{};
std::atomic<unsigned>leases{},flushes{},stops{},sync{},real_completed{};
struct Ps5ExecutionLease {bool active{};void EnterLocked(){++leases;active=true;}
 ~Ps5ExecutionLease(){if(active)--leases;}};
constexpr unsigned LSX4_PS5_GUEST_READ=1,ANDROID_LOG_ERROR=1,ANDROID_LOG_INFO=2;
template<class...A>void __android_log_print(A...){}template<class...A>void __android_log_write(A...){}
int pthread_self(){return 1;}int pthread_setname_np(int,const char*){return 0;}
int gettid(){return 1;}
bool UseFullGen5Graphics(){return native;}
uint64_t OrbisError(uint32_t x){return x;}
void SetRuntimeStatus(const char*){++stops;}void ClearRuntimePauseForShutdown(){}
void FlushDeferredGen5Colors(){++flushes;}
std::array<uint32_t,4>command{11,22,33,44};
std::array<uint64_t,2>packet{reinterpret_cast<uint64_t>(command.data()),4};
bool readable=true;
bool HasLocalGuestAccessLocked(uint64_t a,size_t n,unsigned r){return readable&&r==1&&
 a==reinterpret_cast<uint64_t>(command.data())&&n==sizeof(command);}
template<class T>bool TryReadGuestValue(uint64_t a,T&out){
 auto base=reinterpret_cast<uint64_t>(packet.data());
 if(a<base||a-base>sizeof(packet)||sizeof(T)>sizeof(packet)-(a-base))return false;
 std::memcpy(&out,reinterpret_cast<const void*>(a),sizeof(T));return true;}
std::mutex gate;std::condition_variable changed;bool entered{},release{},fail{};
std::atomic<unsigned>gpu_points_entered{},gpu_points_released{},gpu_points_retired{};
bool gpu_failure{};
bool CompleteGen5SuspendPoint(){
 const auto point=++gpu_points_entered;
 std::unique_lock lock(gate);changed.notify_all();
 changed.wait(lock,[&]{return gpu_points_released.load()>=point;});
 if(gpu_failure)return false;
 ++gpu_points_retired;return true;}
bool ExecuteGen5SuspendPoint(Lsx4::Ps5Desktop::Gen5SuspendPoint::Owner&point){
 const bool ok=!point||CompleteGen5SuspendPoint();
 if(ok)++resets;return ok;}
void wait_gpu(unsigned point){std::unique_lock lock(gate);
 changed.wait(lock,[&]{return gpu_points_entered.load()>=point;});}
void retire_gpu(unsigned point){std::lock_guard lock(gate);gpu_points_released=point;changed.notify_all();}
std::vector<unsigned>executed;
bool TryAgcDriverSubmitDcb(const Lsx4::Translation::HleBridgeRequest&,uint64_t&r,uint32_t q){
 if(auto*j=Lsx4::Ps5Desktop::g_active_gen5_command_job){
  assert(leases==1&&j->queue==q&&j->admission_generation==7);
  std::unique_lock l(gate);entered=true;changed.notify_all();changed.wait(l,[]{return release;});
  executed.push_back(j->words[0]);assert(j->words[0]==11);if(fail){r=9;return true;}
 }else {assert(g_gen5_direct_submit);++sync;}
 ++real_completed;r=0;return true;}
void wait(){std::unique_lock l(gate);changed.wait(l,[]{return entered;});}
void resume(){std::lock_guard l(gate);release=true;changed.notify_all();}
'''
        for name in ('bool DrainGen5CommandWorker()', 'void ShutdownGen5CommandWorker()',
                     'bool ExecuteGen5CommandJob(', 'bool TryAgcDriverQueueDcb(',
                     'bool QueueGen5SuspendPoint(', 'bool TryAgcSuspendPoint('):


            import re
            found=list(re.finditer(re.escape(name)+r'[^;{]*\{',runtime))
            self.assertEqual(len(found),1,name)
            prefix+=support.block(runtime[found[0].start():],name)+'\n'
        return prefix

    def test_actual_suspend_is_ordered_owned_work_not_caller_drain(self):
        self.execute(self.adapter()+r'''
int main(){Lsx4::Translation::HleBridgeRequest r;r.integer_arguments[0]=reinterpret_cast<uint64_t>(packet.data());
 uint64_t result=99;assert(TryAgcDriverQueueDcb(r,result)&&result==0);wait();
 // A blocked original DCB owns the worker. Suspend must still RETURN acceptance,
 // without applying reset before that DCB or fabricating its completion.
 assert(TryAgcSuspendPoint(result)&&result==0);
 assert(resets==0&&real_completed==0&&g_gen5_command_worker.Snapshot().outstanding==2);
 resume();assert(DrainGen5CommandWorker());assert(resets==1&&real_completed==1);
 assert(g_gen5_command_worker.Snapshot().retired==2);
 // Off path still synchronously resets under the original submit/state locks.
 selected=false;assert(TryAgcSuspendPoint(result)&&result==0&&resets==2);
 g_runtime.shutdown_requested=true;assert(TryAgcSuspendPoint(result)&&result!=0&&resets==2);
 ShutdownGen5CommandWorker();}
''')

    def test_selected_suspend_waits_previous_real_gpu_point_not_current(self):
        self.execute(self.adapter()+r'''
int main(){reference_selected=true;uint64_t result=99;
 assert(TryAgcSuspendPoint(result)&&result==0);wait_gpu(1);
 assert(resets==0&&gpu_points_retired==0);
 std::atomic<bool>second_entered{},second_done{};
 std::thread next([&]{second_entered=true;uint64_t r=99;
  assert(TryAgcSuspendPoint(r)&&r==0);second_done=true;});
 while(!second_entered)std::this_thread::yield();
 // The first job is blocked on a real GPU witness, not queue acceptance.
 assert(!second_done&&g_gen5_command_worker.Snapshot().accepted==1);
 retire_gpu(1);next.join();wait_gpu(2);
 assert(second_done&&resets==1&&gpu_points_retired==1);
 assert(g_gen5_command_worker.Snapshot().accepted==2);
 retire_gpu(2);assert(DrainGen5CommandWorker());
 assert(resets==2&&gpu_points_retired==2);ShutdownGen5CommandWorker();}
''')

    def test_selected_suspend_failure_wakes_caller_without_success_or_reset(self):
        self.execute(self.adapter()+r'''
int main(){reference_selected=true;gpu_failure=true;uint64_t result=99;
 assert(TryAgcSuspendPoint(result)&&result==0);wait_gpu(1);
 std::thread next([&]{uint64_t r=0;assert(TryAgcSuspendPoint(r)&&r!=0);});
 retire_gpu(1);next.join();assert(!DrainGen5CommandWorker());
 assert(resets==0&&gpu_points_retired==0&&g_runtime.shutdown_requested);
 assert(g_gen5_command_worker.Snapshot().accepted==1);ShutdownGen5CommandWorker();}
''')

    def test_selected_suspend_stop_wakes_admission_before_joining_gpu_owner(self):
        self.execute(self.adapter()+r'''
int main(){reference_selected=true;uint64_t result=99;
 assert(TryAgcSuspendPoint(result)&&result==0);wait_gpu(1);
 std::atomic<bool>next_done{},stopped{};
 std::thread next([&]{uint64_t r=0;assert(TryAgcSuspendPoint(r)&&r!=0);next_done=true;});
 // Start must have returned before testing a caller waiting on the GPU point.
 // A Stop racing earlier Start owns the lifecycle lock until the worker joins.
 while(g_gen5_suspend_point.acquisitions<2)std::this_thread::yield();
 std::thread shutdown([&]{ShutdownGen5CommandWorker();stopped=true;});
 next.join();assert(next_done&&!stopped);
 retire_gpu(1);shutdown.join();assert(stopped);
 assert(g_gen5_command_worker.ResetSession());g_gen5_suspend_point.ResetSession();
 assert(TryAgcSuspendPoint(result)&&result==0);wait_gpu(2);
 retire_gpu(2);assert(DrainGen5CommandWorker());ShutdownGen5CommandWorker();}
''')

    def test_actual_admission_owns_commands_and_ordered_sync_fallback(self):
        self.execute(self.adapter()+r'''
int main(){Lsx4::Translation::HleBridgeRequest r;r.integer_arguments[0]=reinterpret_cast<uint64_t>(packet.data());
 uint64_t result=99;assert(TryAgcDriverQueueDcb(r,result)&&result==0);wait();
 assert(real_completed==0&&leases==1);command[0]=999;packet={0,0};
 selected=false;std::atomic<bool>done{};
 std::thread next([&]{uint64_t res;assert(TryAgcDriverQueueDcb(r,res)&&res==0);done=true;});
 assert(!done);resume();next.join();assert(real_completed==2&&sync==1&&leases==0);
 assert((executed==std::vector<unsigned>{11}));ShutdownGen5CommandWorker();
 assert(!g_gen5_command_worker.Start(ExecuteGen5CommandJob,nullptr));}
''')

    def test_actual_async_failure_poison_and_capture_permission_refusal(self):
        self.execute(self.adapter()+r'''
int main(){Lsx4::Translation::HleBridgeRequest r;r.integer_arguments[0]=reinterpret_cast<uint64_t>(packet.data());
 uint64_t result=0;readable=false;assert(TryAgcDriverQueueDcb(r,result)&&result!=0);
 assert(g_gen5_command_worker.Snapshot().accepted==0&&real_completed==0);
 readable=true;assert(TryAgcDriverQueueDcb(r,result,0x19)&&result!=0);
 fail=true;assert(TryAgcDriverQueueDcb(r,result)&&result==0);wait();resume();
 assert(!DrainGen5CommandWorker());assert(g_runtime.shutdown_requested&&stops==1&&flushes==1);
 assert(real_completed==0&&leases==0&&g_gen5_command_worker.Snapshot().failed==1);
 assert(TryAgcDriverQueueDcb(r,result)&&result!=0&&real_completed==0);ShutdownGen5CommandWorker();}
''')

    def test_acceptance_is_not_completion_fifo_and_capacity_include_active(self):
        self.execute(PREAMBLE+r'''
int main(){Worker w;Model m;assert(w.Start(Model::Execute,&m));
 Job a(1),b(2),c(3);assert(w.Submit(std::move(a),8)==Worker::Admission::Accepted);
 m.Wait();assert(!a.payload&&m.completed.empty());
 assert(w.Submit(std::move(b),8)==Worker::Admission::Accepted);
 auto s=w.Snapshot();assert(s.accepted==2&&s.retired==0&&s.bytes==16&&s.outstanding==2);
 std::atomic<bool> third_done{},drained{};
 std::thread t([&]{assert(w.Submit(std::move(c),8)==Worker::Admission::Accepted);third_done=true;});
 // Wait for a deterministic blocked admission, not a timing assertion.
 while(w.Snapshot().full_waits==0)std::this_thread::yield();
 assert(!third_done&&c.payload);
 std::thread d([&]{assert(w.Drain());drained=true;});
 assert(!drained);m.Release();t.join();d.join();assert(w.Drain());
 s=w.Snapshot();assert(s.accepted==3&&s.retired==3&&!s.failed&&!s.cancelled);
 assert(s.bytes==0&&s.outstanding==0&&s.peak_bytes==16);
 assert((m.completed==std::vector<unsigned>{1,2,3}));w.Stop();
 Job z(4);assert(w.Submit(std::move(z),8)==Worker::Admission::Unavailable&&z.payload);
 assert(!w.Drain());}
''')

    def test_failure_and_exception_cancel_tail_without_fake_completion(self):
        self.execute(PREAMBLE+r'''
int main(){for(bool exception:{false,true}){Worker w;Model m;
 if(exception)m.throws=1;else m.fail=1;
 assert(w.Start(Model::Execute,&m));Job a(1),b(2),c(3);
 assert(w.Submit(std::move(a),8)==Worker::Admission::Accepted);m.Wait();
 assert(w.Submit(std::move(b),8)==Worker::Admission::Accepted);m.Release();
 assert(!w.Drain());auto s=w.Snapshot();
 assert(s.accepted==2&&s.failed==1&&s.cancelled==1&&s.retired==0&&s.poisoned);
 assert(s.bytes==0&&s.outstanding==0&&m.completed.empty());
 assert((m.executed==std::vector<unsigned>{1}));
 assert(w.Submit(std::move(c),8)==Worker::Admission::Failed&&c.payload);w.Stop();}}
''')

    def test_stop_joins_real_active_owner_and_wakes_admission_then_new_session(self):
        self.execute(PREAMBLE+r'''
int main(){Worker w;Model m;assert(w.Start(Model::Execute,&m));
 Job a(1),b(2),c(3);assert(w.Submit(std::move(a),8)==Worker::Admission::Accepted);m.Wait();
 assert(w.Submit(std::move(b),8)==Worker::Admission::Accepted);
 std::thread t([&]{assert(w.Submit(std::move(c),8)==Worker::Admission::Unavailable);});
 while(w.Snapshot().full_waits==0)std::this_thread::yield();
 std::atomic<bool> stopped{};std::thread stop([&]{w.Stop();stopped=true;});
 while(!w.Snapshot().stopping)std::this_thread::yield();t.join();
 assert(!stopped&&c.payload);auto s=w.Snapshot();
 assert(s.cancelled==1&&s.outstanding==1&&s.bytes==8&&s.retired==0);
 m.Release();stop.join();s=w.Snapshot();
 assert(stopped&&!s.running&&s.retired==1&&s.cancelled==1&&s.bytes==0);
 Model next;next.release=true;assert(!w.Start(Model::Execute,&next));
 assert(w.ResetSession());assert(w.Start(Model::Execute,&next));
 assert(w.Submit(std::move(c),16)==Worker::Admission::Accepted);assert(w.Drain());
 s=w.Snapshot();assert(s.accepted==1&&s.retired==1&&!s.cancelled&&!s.failed);w.Stop();}
''')

    def test_refusal_keeps_payload_and_byte_limit_is_independent_of_slots(self):
        self.execute(PREAMBLE+r'''
int main(){Worker w;Model m;Job a(1),b(2);assert(!w.Start(nullptr,&m));
 assert(w.Submit(std::move(a),8)==Worker::Admission::Unavailable&&a.payload);
 assert(w.Start(Model::Execute,&m));assert(w.Start(Model::Execute,&m));Model other;
 assert(!w.Start(Model::Execute,&other));
 assert(w.Submit(std::move(a),17)==Worker::Admission::TooLarge&&a.payload);
 assert(w.Submit(std::move(a),0)==Worker::Admission::TooLarge&&a.payload);
 assert(w.Submit(std::move(a),16)==Worker::Admission::Accepted);m.Wait();
 std::thread t([&]{assert(w.Submit(std::move(b),1)==Worker::Admission::Accepted);});
 while(w.Snapshot().full_waits==0)std::this_thread::yield();
 assert(w.Snapshot().outstanding==1&&b.payload);m.Release();t.join();assert(w.Drain());
 assert(w.Snapshot().peak_bytes==16);w.Stop();}
''')

if __name__ == '__main__':
    unittest.main()

"""Execute real native completion FIFO and the actual owned flip callback.

Host correctness/lifetime gates, NOT phone rendering or performance proof.
"""
from pathlib import Path
import unittest
from tests import test_ps5_async_suspend_point_execution as suspend
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]


class OwnedFlipQueue(unittest.TestCase):
    execute=suspend.AsyncSuspendPoint.execute

    def fixture(self):
        return '#define LSX4_PS5_OWNED_FLIP_HANDOFF 1\n'+suspend.AsyncSuspendPoint().fixture()+r'''
struct Frame:Gen5RetiredFrame{
 std::atomic<unsigned>*calls;bool success=true;
 explicit Frame(std::atomic<unsigned>&c):calls(&c){}
 bool Finish()override{++*calls;return success;}
};
'''

    def test_command_returns_while_actual_native_fence_blocks_frame_and_events(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();auto producer=make(native);
 std::atomic<unsigned>frames{};auto frame=std::make_shared<Frame>(frames);
 std::weak_ptr<Frame>pin=frame;Gen5SubmissionRetirement job;assert(job.Add(producer));job.frame=frame;
 assert(QueueGen5SubmissionCompletion(job));frame.reset();
 until([&]{return native->entered.load();});assert(!frames&&!events&&!pin.expired());
 native->ready=true;assert(DrainGen5SubmissionCompletions());
 assert(frames==1&&events==1&&pin.expired()&&native->waits==1);g_gen5_submission_worker.Stop();}
''')

    def test_failed_native_fence_never_presents_or_notifies(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();native->fail=true;auto producer=make(native);
 std::atomic<unsigned>frames{};Gen5SubmissionRetirement job;assert(job.Add(producer));
 job.frame=std::make_shared<Frame>(frames);assert(QueueGen5SubmissionCompletion(job));
 until([&]{return native->entered.load();});assert(!frames&&!events);
 native->ready=true;assert(!DrainGen5SubmissionCompletions());
 assert(!frames&&!events&&g_runtime.shutdown_requested);g_gen5_submission_worker.Stop();}
''')

    def test_failed_present_has_no_current_dcb_completion_or_success(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();native->ready=true;auto producer=make(native);
 std::atomic<unsigned>frames{};auto frame=std::make_shared<Frame>(frames);frame->success=false;
 Gen5SubmissionRetirement job;assert(job.Add(producer));job.frame=frame;
 assert(QueueGen5SubmissionCompletion(job));assert(!DrainGen5SubmissionCompletions());
 assert(frames==1&&!events&&!g_gen5_submission_completed&&g_runtime.shutdown_requested);
 g_gen5_submission_worker.Stop();}
''')

    def test_refused_stopped_queue_retains_frame_and_real_fence_for_synchronous_fallback(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();native->ready=true;auto producer=make(native);
 std::atomic<unsigned>frames{};Gen5SubmissionRetirement job;assert(job.Add(producer));
 job.frame=std::make_shared<Frame>(frames);g_gen5_submission_worker.Stop();
 assert(!QueueGen5SubmissionCompletion(job)&&job.frame&&!frames&&!events);
 assert(ExecuteGen5SubmissionCompletion(nullptr,job));assert(frames==1&&events==1&&native->waits==1);}
''')


class OwnedFlipRuntime(unittest.TestCase):
    execute=suspend.AsyncSuspendPoint.execute

    def fixture(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        return r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define LSX4_PS5_OWNED_FLIP_HANDOFF 1
#include "executor/ps5_desktop/gen5_submission_retirement.h"
#include <algorithm>
#include <atomic>
#include <cassert>
#include <chrono>
#include <map>
#include <mutex>
#include <thread>
struct ANativeWindow{};ANativeWindow window;
struct Port{std::chrono::steady_clock::time_point opened_at=std::chrono::steady_clock::now();
 int flip_rate{},current_buffer=-1;uint64_t flip_count{},last_flip_argument{},last_flip_process_time{},
 last_flip_process_counter{},last_flip_submit_counter{};unsigned flip_events=7;};
struct Runtime{std::mutex mutex;std::atomic<bool>shutdown_requested{};
 std::map<int,Port>guest_video_out_ports;ANativeWindow*android_window=&window;
 std::chrono::steady_clock::time_point agc_next_flip;uint64_t agc_flip_count{};
 struct{void notify_all(){++notifications;}unsigned notifications{};}guest_event_queue_condition;}g_runtime;
unsigned presentations{},event_count{},accounted{};uint64_t event_hint{};bool present_success=true;
bool EnqueueGuestVideoOutEventsLocked(unsigned registrations,uint64_t event,uint64_t hint){
 assert(registrations==7&&event==6);++event_count;event_hint=hint;return true;}
namespace Lsx4::Ps5Desktop{
 struct Gen5PreparedResidentScanout{unsigned immutable_image=77;};
 enum class Ps5Accounting{Presents};void Ps5AccountBytes(Ps5Accounting,unsigned){++accounted;}
 bool PresentVulkanGen5PreparedResidentScanout(const std::shared_ptr<Gen5PreparedResidentScanout>&image,uint64_t){
  assert(image&&image->immutable_image==77);++presentations;return present_success;}}
'''.replace('"executor/ps5_desktop/gen5_submission_retirement.h"',
    '"'+(ROOT/'src/executor/ps5_desktop/gen5_submission_retirement.h').as_posix()+'"')+extract.block(source,'struct OwnedGen5Flip final')+';\n'+r'''
OwnedGen5Flip make(){OwnedGen5Flip f;f.handle=3;f.index=2;f.argument=0x123456789;
 f.image=std::make_shared<Lsx4::Ps5Desktop::Gen5PreparedResidentScanout>();
 f.window={&window,[](auto*){}};g_runtime.guest_video_out_ports.emplace(3,Port{});
 f.opened_at=g_runtime.guest_video_out_ports.at(3).opened_at;return f;}
'''

    def test_actual_callback_notifies_exact_original_argument_and_port_after_present(self):
        self.execute(self.fixture()+r'''
int main(){auto f=make();assert(f.Finish());auto&p=g_runtime.guest_video_out_ports.at(3);
 assert(presentations==1&&event_count==1&&accounted==1&&p.current_buffer==2&&p.flip_count==1);
 assert(p.last_flip_argument==f.argument&&event_hint==(6ull|(f.argument<<16)));
 assert(g_runtime.agc_flip_count==1&&g_runtime.guest_event_queue_condition.notifications==1);}
''')

    def test_closed_or_reopened_port_window_and_shutdown_cancel_without_presentation(self):
        for mutation in ('g_runtime.guest_video_out_ports.clear();',
                         'g_runtime.guest_video_out_ports.at(3).opened_at+=std::chrono::seconds(1);',
                         'g_runtime.android_window=nullptr;',
                         'g_runtime.shutdown_requested=true;'):
            with self.subTest(mutation=mutation):
                self.execute(self.fixture()+'int main(){auto f=make();'+mutation+
                    'assert(f.Finish()&&!presentations&&!event_count&&!accounted&&!g_runtime.agc_flip_count);}')

    def test_present_error_cannot_publish_flip_status_or_event(self):
        self.execute(self.fixture()+r'''
int main(){auto f=make();present_success=false;assert(!f.Finish());
 assert(presentations==1&&!event_count&&!accounted&&!g_runtime.agc_flip_count);
 assert(!g_runtime.guest_video_out_ports.at(3).flip_count);}
''')


class OwnedFlipIntegration(unittest.TestCase):
    execute=suspend.AsyncSuspendPoint.execute

    def fixture(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        cpp='#include <vector>\n'+OwnedFlipRuntime().fixture()
        cpp=cpp.replace('unsigned presentations{},event_count{},accounted{};',
            'std::vector<unsigned>publication_order;unsigned presentations{},event_count{},accounted{};')
        cpp=cpp.replace('++presentations;return present_success;',
            '++presentations;publication_order.push_back(3);return present_success;')
        cpp=cpp.replace('++event_count;event_hint=hint;return true;',
            '++event_count;publication_order.push_back(4);event_hint=hint;return true;')
        cpp=cpp.replace('unsigned flip_events=7;',r'''
 struct Attribute{uint64_t pixel_format=0x8000000022000000ull;unsigned tiling_mode{},width=960,height=540;};
 std::array<uint64_t,16>buffer_addresses{};std::array<Attribute,16>buffer_attributes{};
 uint64_t pixel_format=0x8000000022000000ull;unsigned tiling_mode{},width=960,height=540;
 unsigned flip_events=7;''')
        cpp=cpp.replace('struct Runtime{std::mutex mutex;',
            'struct Runtime{bool initialized=true;bool game_splash_active{},agc_cpu_capture_active{};'
            'uint64_t agc_cpu_pending_capture_target{};std::map<uint64_t,std::shared_ptr<int>>agc_cpu_surfaces;'
            'std::mutex mutex;')
        cpp='#define LSX4_PS5_REFERENCE_EOP_HANDOFF 1\n#define LSX4_PS5_COALESCED_DCB_COMPLETIONS 1\n'+cpp
        cpp+=suspend.retirement.SubmissionRetirement().queue_fixture()+r'''
#include <cstdlib>
#include <span>
using Ps5SubmissionRetirement=Gen5SubmissionRetirement;
using GuestVideoOutPort=Port;
using Ps5SubmissionWorker=Gen5CommandWorker<Ps5SubmissionRetirement,16,16*sizeof(Ps5SubmissionRetirement)>;
Ps5SubmissionWorker g_gen5_submission_worker;
std::atomic<bool>g_gen5_submission_worker_active{};
std::atomic<uint64_t>g_gen5_submission_accepted{},g_gen5_submission_completed{};
thread_local Gen5DcbCompletionBatch g_gen5_dcb_completion_batch;
bool selected=true,source_accepted=true;unsigned captures{},source_captures{},failures{},irqs{};
bool HasAgcFrameContent(int value){return value>0;}
bool UseFullGen5Graphics(){return selected;}
bool Ps5AsyncSubmissionCompletionSelected(){return selected;}
void AuditOwnedGen5Flip(unsigned,uint64_t=0,uint64_t=0,uint64_t=0,uint64_t=0){}
bool Gen5CommandWorkerHasFollowingWork(){return true;}
struct Ps5ExecutionLease{void EnterLocked(){}};
void ClearRuntimePauseForShutdown(){}
void SetRuntimeStatus(const char*){++failures;}
void PostGraphicsEqEvents(std::span<const uint32_t>contexts){irqs+=unsigned(contexts.size());publication_order.push_back(1);}
void PostGraphicsSubmissionComplete(){++events;publication_order.push_back(2);}
int pthread_self(){return 1;}int pthread_setname_np(int,const char*){return 0;}
constexpr int ANDROID_LOG_INFO=1,ANDROID_LOG_ERROR=2;
template<class...T>void __android_log_print(T...){}
struct GpuGuestMemoryContext{static bool Read(){return true;}static bool Write(){return true;}};
std::shared_ptr<Gen5QueuedProducer>captured_owner;
Gen5SubmissionCapture capture=Gen5SubmissionCapture::Captured;
namespace Lsx4::Ps5Desktop{
 Gen5SubmissionCapture CaptureVulkanGen5SubmissionRetirement(bool(*)(),bool(*)(),void*context,
  Gen5SubmissionRetirement&job,bool boundary){assert(context&&boundary);++captures;
  if(capture==Gen5SubmissionCapture::Captured)assert(job.Add(captured_owner));return capture;}
 std::shared_ptr<Gen5PreparedResidentScanout> CaptureVulkanGen5ResidentScanout(ANativeWindow*,
  uint64_t address,unsigned width,unsigned height,uint64_t,bool(*)(),void*,Gen5SubmissionRetirement&job){
  ++source_captures;assert(address==0x2000000000ull&&width==960&&height==540);
  if(!source_accepted)return {};assert(job.Add(captured_owner));return std::make_shared<Gen5PreparedResidentScanout>();}}
void ANativeWindow_acquire(ANativeWindow*){}
void ANativeWindow_release(ANativeWindow*){}
'''
        for name in ('bool DrainGen5SubmissionCompletions()',
                     'bool ExecuteGen5SubmissionCompletion(',
                     'bool QueueGen5SubmissionCompletion(',
                     'bool Ps5OwnedFlipHandoffSelected()',
                     'int TryQueueGen5OwnedFlip('):cpp+=extract.block(source,name)+'\n'
        return cpp+r'''
std::array<uint32_t,5>values{3,2,0,0x23456789,1};
void setup(){auto f=make();g_runtime.guest_video_out_ports.at(3).buffer_addresses[2]=0x2000000000ull;}
'''

    def test_actual_full_handoff_keeps_values_irqs_and_coalesced_events_owned_until_native_fence(self):
        self.execute(self.fixture()+r'''
int main(){setup();auto native=std::make_shared<Waiter>();captured_owner=make(native);
 assert(g_gen5_dcb_completion_batch.DeferFollowing(true));std::array<uint32_t,2>contexts{0,7};
 assert(TryQueueGen5OwnedFlip(values,contexts)==1);values.fill(0);contexts.fill(99);
 Gen5SubmissionRetirement tail;assert(tail.Add(captured_owner));tail.completion_events=1;
 assert(QueueGen5SubmissionCompletion(tail)); // Actual DCB tail is a distinct owner.
 until([&]{return native->entered.load();});assert(!presentations&&!events&&!event_count&&!irqs);
 native->ready=true;assert(DrainGen5SubmissionCompletions());
 assert(presentations==1&&events==2&&event_count==1&&irqs==2&&captures==1&&source_captures==1);
 assert((publication_order==std::vector<unsigned>{2,1,3,4,2}));
 assert(g_runtime.guest_video_out_ports.at(3).last_flip_argument==0x123456789ull);
 g_gen5_submission_worker.Stop();}
''')

    def test_capture_and_source_refusals_keep_old_boundary_events_untaken(self):
        for mutation in ('capture=Gen5SubmissionCapture::Refused;', 'source_accepted=false;'):
            with self.subTest(mutation=mutation):
                self.execute(self.fixture()+r'''
int main(){setup();auto native=std::make_shared<Waiter>();native->ready=true;captured_owner=make(native);
 assert(g_gen5_dcb_completion_batch.DeferFollowing(true));
'''+mutation+r'''
 assert(TryQueueGen5OwnedFlip(values,{})==0&&g_gen5_dcb_completion_batch.Pending()==1);
 assert(!presentations&&!events&&!g_gen5_submission_accepted);}
''')

    def test_actual_queue_refusal_executes_exact_same_owned_frame_once_after_real_wait(self):
        self.execute(self.fixture()+r'''
int main(){setup();auto native=std::make_shared<Waiter>();native->ready=true;captured_owner=make(native);
 assert(g_gen5_dcb_completion_batch.DeferFollowing(true));
 g_gen5_submission_worker.Stop();assert(TryQueueGen5OwnedFlip(values,{})==1);
 assert(presentations==1&&events==1&&native->waits==1&&!g_gen5_submission_accepted);}
''')


class OwnedFlipPacketOrder(unittest.TestCase):
    execute=suspend.AsyncSuspendPoint.execute

    def fixture(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        start=source.index('            const bool keep_owned_flip=')
        predicate=source[start:source.index('            if(opcode==',start)]
        packet=extract.block(source,'if (opcode == AgcItNop &&\n            packet_register == AgcRFlip && length >= 6u)')
        return OwnedFlipIntegration().fixture()+r'''
#include <cstring>
constexpr unsigned AgcItNop=0x10,AgcRFlip=0x17;
unsigned opcode=AgcItNop,packet_register=AgcRFlip,length=6,offset=10,dword_count=36,queue{},original_drains{};
bool native_queue=true,has_diagnostic_flip{},owned_flip_boundary_deferred{};
uint64_t command_address=0x10000,result{};std::array<uint32_t,5>diagnostic_flip;
std::vector<uint32_t>deferred_dma_writes,deferred_data_writes,deferred_release_writes,deferred_release_interrupts;
uint64_t OrbisError(uint32_t error){return error;}
struct{void Fail(unsigned,unsigned){}}submit_trace;
bool TryReadGuestBytes(uint64_t address,void*out,size_t bytes){
 assert(address==command_address+(offset+1)*4&&bytes==sizeof(values));std::memcpy(out,values.data(),bytes);return true;}
void FlushDeferredGen5ColorsAtBoundary(){++original_drains;assert(captured_owner->AwaitRetirement());}
bool select_packet(){
'''+predicate+r'''
 return owned_flip_boundary_deferred=keep_owned_flip;}
bool packet(){
'''+packet+r'''
return !result;}
'''

    def test_twenty_following_dwords_do_not_prevent_owned_frame_or_finish_current_dcb(self):
        self.execute(self.fixture()+r'''
int main(){setup();auto native=std::make_shared<Waiter>();captured_owner=make(native);
 assert(dword_count-offset-length==20&&select_packet());deferred_release_interrupts={7};
 assert(packet());until([&]{return native->entered.load();});
 assert(!original_drains&&!has_diagnostic_flip&&!events&&!presentations&&!irqs);
 assert(deferred_release_interrupts.empty());unsigned later_packet_executed=1;
 native->ready=true;assert(DrainGen5SubmissionCompletions());
 assert(later_packet_executed&&presentations==1&&event_count==1&&irqs==1&&!events);
 g_gen5_submission_worker.Stop();}
''')

    def test_refused_exact_capture_executes_entire_old_boundary_before_following_packet(self):
        self.execute(self.fixture()+r'''
int main(){setup();auto native=std::make_shared<Waiter>();native->ready=true;captured_owner=make(native);
 source_accepted=false;assert(select_packet()&&packet());
 assert(original_drains==1&&has_diagnostic_flip&&diagnostic_flip==values);
 assert(!presentations&&!events&&!g_gen5_submission_accepted);}
''')

    def test_unowned_queue_and_prior_cpu_writes_keep_old_boundary(self):
        self.execute(self.fixture()+r'''
int main(){setup();native_queue=false;assert(!select_packet());native_queue=true;
 queue=1;assert(!select_packet());queue=0;
 deferred_dma_writes={1};assert(!select_packet());deferred_dma_writes.clear();
 deferred_data_writes={1};assert(!select_packet());deferred_data_writes.clear();
 deferred_release_writes={1};assert(!select_packet());deferred_release_writes.clear();
 has_diagnostic_flip=true;assert(!select_packet());}
''')


class OwnedFlipPresenter(unittest.TestCase):
    execute=suspend.AsyncSuspendPoint.execute

    def fixture(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        prefix=OwnedFlipQueue().fixture()+'#include "'+(ROOT/'src/executor/ps5_desktop/gen5_gpu_scanout_plan.h').as_posix()+'"\n'
        prefix+=r'''
#include <algorithm>
#include <vector>
struct ANativeWindow{unsigned references{};};ANativeWindow window;
void ANativeWindow_acquire(ANativeWindow*w){++w->references;}
void ANativeWindow_release(ANativeWindow*w){assert(w->references);--w->references;}
using VkDevice=unsigned;
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
bool read(void*,uint64_t,void*,size_t){assert(false);return false;}
bool tickets_valid=true;unsigned ticket_checks{},presents{},destroyed{},geometry{};
bool validate(void*,unsigned){++ticket_checks;return tickets_valid;}
auto ResolveVulkanGen5CheckProtectedOutput(VulkanGen5ReadBytes){return &validate;}
struct Source{
 std::shared_ptr<Gen5QueuedProducer>producer;
 auto Producer()const{return producer;}
 bool GpuReadable()const{return producer->CurrentStatus()==Gen5QueuedProducer::Status::Retired;}
};
using Gen5QueuedGraphicsImagePin=std::shared_ptr<const Source>;
struct Cache{Gen5QueuedGraphicsImagePin source;bool selected=true;
 bool CopyLookupSelected()const{return selected;}
 template<class M,class V>Gen5QueuedGraphicsImagePin FindCopySourceMatching(uint64_t,M match,V check){
  if(!source||!match(77,77))return {};for(unsigned n=1;n<=3;++n)if(!check(n))return {};return source;}};
bool Gen5ResidentScanoutMatches(unsigned key,unsigned image,uint64_t,unsigned,unsigned,uint64_t){
 return key==77&&image==77;}
struct Pipeline{bool ok=true;bool Ensure(unsigned,unsigned){return ok;}};
struct Limits{unsigned maxStorageBufferRange=0x7fffffff,maxPerStageDescriptorStorageBuffers=32,
 maxDescriptorSetStorageBuffers=32,maxPushConstantsSize=256,maxComputeWorkGroupInvocations=1024;
 unsigned maxComputeWorkGroupSize[3]={1024,1024,64},maxComputeWorkGroupCount[3]={65535,65535,65535};};
struct Presenter{bool reference_combat_flow=true,permanently_failed{},render_capture{},resident_scanout=true,
 resident_scanout_failed{},queue_supports_compute=true;unsigned device=5;
 uint64_t graphics_pipeline_device_generation=9;ANativeWindow*window=&::window;
 struct{bool vertex{},pixel{};}gpu_validation_scope;Cache queued_sampled_images;
 struct{Limits limits;}physical_properties;Pipeline gpu_scanout_pipeline,resident_scanout_pipeline;
 unsigned configured_width{},configured_height{};}g_presenter;
std::mutex g_mutex;unsigned g_driver_dispatch{};
struct Gen5PreparedResidentScanout;
std::vector<std::weak_ptr<Gen5PreparedResidentScanout>>g_prepared_gen5_flips;
constexpr unsigned WINDOW_FORMAT_RGBA_8888=1;
int ANativeWindow_setBuffersGeometry(ANativeWindow*,unsigned,unsigned,unsigned){++geometry;return 0;}
struct Gen5GpuScanoutRequest{Gen5GpuScanoutPlan plan;VulkanGen5ReadBytes read_bytes{};void*context{};
 uint64_t address{},pixel_format{};Gen5QueuedGraphicsImagePin resident;};
Gen5QueuedGraphicsImagePin in_flight;bool submission_success=true;
bool SubmitFrame(Presenter&,const uint8_t*,size_t,unsigned,unsigned,const Gen5GpuScanoutRequest*r){
 assert(!r->read_bytes&&!r->context&&r->resident&&r->resident->GpuReadable());
 ++presents;in_flight=r->resident;return submission_success;}
void DestroyPresenter(Presenter&){++destroyed;in_flight.reset();}
'''
        prefix+=extract.block(source,'struct Gen5PreparedResidentScanout {')+';\n'
        for name in ('void ReleasePreparedGen5FlipsAfterDeviceRetirement(Presenter& p)',
                     'std::shared_ptr<Gen5PreparedResidentScanout> CaptureVulkanGen5ResidentScanout(',
                     'bool PresentVulkanGen5PreparedResidentScanout('):prefix+=extract.block(source,name)+'\n'
        return prefix+r'''
auto capture_frame(Gen5SubmissionRetirement&job){int context{};
 return CaptureVulkanGen5ResidentScanout(&window,0x2000000000ull,960,540,
  0x8000000022000000ull,&read,&context,job);}
void setup(const std::shared_ptr<Waiter>&native){auto source=std::make_shared<Source>();
 source->producer=make(native);g_presenter.queued_sampled_images.source=source;}
'''

    def test_actual_capture_pins_exact_source_and_its_real_native_producer_without_cpu_read(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();setup(native);Gen5SubmissionRetirement job;
 auto frame=capture_frame(job);assert(frame&&job.Size()==1&&ticket_checks==3&&window.references==1);
 auto source=frame->source;g_presenter.queued_sampled_images.source.reset();
 assert(frame->source==source&&!presents&&!native->waits);
 native->ready=true;assert(job.AwaitRetirement());assert(PresentVulkanGen5PreparedResidentScanout(frame,17));
 assert(presents==1&&in_flight==source);frame.reset();assert(!window.references&&in_flight==source);
 in_flight.reset();}
''')

    def test_reused_guest_ticket_cannot_replace_already_owned_image_but_new_capture_is_refused(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();setup(native);Gen5SubmissionRetirement job;
 auto frame=capture_frame(job);assert(frame);tickets_valid=false;Gen5SubmissionRetirement next;
 assert(!capture_frame(next));native->ready=true;assert(job.AwaitRetirement());
 assert(PresentVulkanGen5PreparedResidentScanout(frame,18)&&presents==1);in_flight.reset();}
''')

    def test_actual_device_retirement_clears_even_queued_external_image_pins(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();setup(native);Gen5SubmissionRetirement job;
 auto frame=capture_frame(job);assert(frame&&frame->source);native->ready=true;assert(job.AwaitRetirement());
 ReleasePreparedGen5FlipsAfterDeviceRetirement(g_presenter);assert(!frame->source);
 assert(!PresentVulkanGen5PreparedResidentScanout(frame,19)&&!presents);}
''')

    def test_wrong_device_generation_and_failed_source_cannot_reach_present(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();setup(native);Gen5SubmissionRetirement job;
 auto frame=capture_frame(job);assert(frame);assert(!PresentVulkanGen5PreparedResidentScanout(frame,20));
 native->ready=true;assert(job.AwaitRetirement());++g_presenter.graphics_pipeline_device_generation;
 assert(!PresentVulkanGen5PreparedResidentScanout(frame,21)&&!presents);}
''')


if __name__=='__main__':unittest.main()

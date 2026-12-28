"""Actual bounded completion queue and captured native owners, without a phone."""
from pathlib import Path
import unittest
from tests import test_ps5_sampled_input_boundary_execution as sampled
from tests import test_exact_snapshot_retry_execution as extract

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'src/executor/ps5_desktop'


class SubmissionRetirement(unittest.TestCase):
    execute = sampled.SampledInputBoundary.execute

    def test_background_retirement_keeps_every_real_wait_even_after_earlier_failure(self):
        self.execute(self.queue_fixture()+r'''
int main(){auto failed=std::make_shared<Waiter>(),later=std::make_shared<Waiter>();
 failed->fail=true;failed->ready=true;
 Gen5SubmissionRetirement job;auto a=make(failed),b=make(later);
 assert(job.Add(a)&&job.Add(b));std::atomic<bool>done{},result{true};
 std::thread worker([&]{result=job.AwaitRetirementFromCompletionWorker();done=true;});
 until([&]{return later->entered.load();});assert(failed->waits==1&&!done&&!events);
 later->ready=true;worker.join();assert(done&&!result&&later->waits==1&&!events);
 assert(!a->CanReleaseResources()&&b->CanReleaseResources());
}
''')

    def fixture(self):
        cpp = sampled.SampledInputBoundary().fixture()
        cpp = cpp.replace('struct Presenter {',
            'struct Presenter { struct { uint64_t vertex{},pixel{}; } gpu_validation_scope;', 1)
        cpp += '\n#include "' + (BASE/'gen5_submission_retirement.h').as_posix() + '"\n'
        cpp += '\n#include "' + (BASE/'gen5_command_worker.h').as_posix() + '"\n'
        cpp += '\nstd::mutex g_mutex; Presenter g_presenter;\n'
        cpp += extract.block((BASE/'vulkan_presenter.cpp').read_text(),
                             'Gen5SubmissionCapture CaptureVulkanGen5SubmissionRetirement(')
        return cpp

    def test_actual_gpu_handoff_does_not_wait_and_ticket_survives_renderer_reap(self):
        self.execute(self.fixture() + r'''
int main(){
 auto&p=g_presenter;Gen5PrivateOutputMappings maps;initialize(p,maps);
 p.resident_attachment_flow=true;enqueue(p,200);enqueue(p,201);
 Gen5SubmissionRetirement job;
 assert(CaptureVulkanGen5SubmissionRetirement(read,write,nullptr,job)==Gen5SubmissionCapture::Captured);
 assert(job.Size()==1&&native_submits==1&&inflight&&!retired&&!downloads);
 assert(RetireQueuedGen5BeforeBoundary(p)&&!inflight&&!downloads);
 assert(job.AwaitRetirement()); // Independent retained completion witness.
 for(auto&weak:p.queued_independent_readbacks)if(auto s=weak.lock()){
  (void)s->FreezeForDeviceClose();assert(s->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 p.resident_depth.Clear();expected_producer.reset();assert(!owners);
}
''')

    def test_disabled_unowned_prefix_and_wrong_generation_fail_closed(self):
        self.execute(self.fixture() + r'''
int main(){
 auto&p=g_presenter;Gen5SubmissionRetirement job;
 assert(CaptureVulkanGen5SubmissionRetirement(read,write,nullptr,job)==Gen5SubmissionCapture::Refused);
 p.queued_output_flow=p.resident_attachment_flow=true;
 p.deferred_draws.emplace_back();
 assert(CaptureVulkanGen5SubmissionRetirement(read,write,nullptr,job)==Gen5SubmissionCapture::Refused);
 assert(!job.Size());
 p.deferred_draws.clear();p.permanently_failed=true;
 assert(CaptureVulkanGen5SubmissionRetirement(read,write,nullptr,job)==Gen5SubmissionCapture::Failed);
 p.permanently_failed=false;
 auto native=NativeProof::Prepare();auto owner=native.resolution.Producer();native.resolution.Accept();
 p.queued_draw_cohorts[0].occupied=true;p.queued_draw_cohorts[0].producer=owner;
 p.queued_draw_cohorts[0].device=H<VkDevice>(99);
 assert(CaptureVulkanGen5SubmissionRetirement(read,write,nullptr,job)==Gen5SubmissionCapture::Failed);
 // The real cohort deliberately refuses implicit destruction while occupied.
 assert(owner->AwaitRetirement());p.queued_draw_cohorts[0].occupied=false;
 p.queued_draw_cohorts[0].producer.reset();
}
''')

    def queue_fixture(self):
        return r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "''' + (BASE/'gen5_submission_retirement.h').as_posix() + r'''"
#include "''' + (BASE/'gen5_command_worker.h').as_posix() + r'''"
#include <cassert>
#include <atomic>
#include <vector>
#include <chrono>
using namespace Lsx4::Ps5Desktop;
struct Waiter:Gen5QueuedProducer::Waiter{
 std::atomic<bool>ready{},entered{};bool fail{};unsigned waits{};
 size_t OwnedMetadataBytes()const noexcept override{return sizeof(*this);}
 Gen5QueuedProducer::Retirement WaitAccepted()noexcept override{
  ++waits;entered=true;while(!ready)std::this_thread::yield();
  return fail?Gen5QueuedProducer::Retirement::Failed:Gen5QueuedProducer::Retirement::Retired;
 }
 Gen5QueuedProducer::Retirement DrainRejectedPrefix()noexcept override{return Gen5QueuedProducer::Retirement::Failed;}
};
std::shared_ptr<Gen5QueuedProducer>make(std::shared_ptr<Waiter>w){
 auto p=Gen5QueuedProducer::Prepare(w);auto owner=p.Producer();p.Accept();return owner;}
std::atomic<unsigned>events{};
bool complete(void*,Gen5SubmissionRetirement&job){if(!job.AwaitRetirement())return false;++events;return true;}
template<class F>void until(F predicate){auto end=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!predicate()){assert(std::chrono::steady_clock::now()<end);std::this_thread::yield();}}
'''

    def test_fifo_events_only_after_actual_retirement_and_bounded_admission(self):
        self.execute(self.queue_fixture() + r'''
int main(){
 auto a=std::make_shared<Waiter>(),b=std::make_shared<Waiter>();
 auto pa=make(a),pb=make(b);Gen5SubmissionRetirement first,second;
 assert(first.Add(pa)&&first.Add(pa)&&first.Size()==1&&second.Add(pb));b->ready=true;
 using Q=Gen5CommandWorker<Gen5SubmissionRetirement,2,2*sizeof(Gen5SubmissionRetirement)>;
 Q q;assert(q.Start(complete,nullptr));
 assert(q.Submit(std::move(first),sizeof(first))==Q::Admission::Accepted);
 until([&]{return a->entered.load();});
 assert(q.Submit(std::move(second),sizeof(second))==Q::Admission::Accepted);
 assert(events==0&&q.Snapshot().outstanding==2);
 std::atomic<bool>third_done{};std::thread third([&]{Gen5SubmissionRetirement empty;
  assert(q.Submit(std::move(empty),sizeof(empty))==Q::Admission::Accepted);third_done=true;});
 until([&]{return q.Snapshot().full_waits!=0;});assert(!third_done&&events==0);
 a->ready=true;third.join();assert(q.Drain()&&events==3&&a->waits==1&&b->waits==1);
 q.Stop();assert(q.ResetSession());
}
''')

    def test_failed_retirement_never_posts_event_and_cancels_tail(self):
        self.execute(self.queue_fixture() + r'''
int main(){
 auto w=std::make_shared<Waiter>();w->fail=true;auto p=make(w);
 Gen5SubmissionRetirement first,tail;assert(first.Add(p));
 Gen5CommandWorker<Gen5SubmissionRetirement>q;assert(q.Start(complete,nullptr));
 using A=decltype(q)::Admission;assert(q.Submit(std::move(first),sizeof(first))==A::Accepted);
 until([&]{return w->entered.load();});assert(q.Submit(std::move(tail),sizeof(tail))==A::Accepted);
 w->ready=true;assert(!q.Drain()&&events==0);
 auto s=q.Snapshot();assert(s.failed==1&&s.cancelled==1&&s.bytes==0&&s.outstanding==0);q.Stop();
}
''')

    def test_runtime_only_defers_write_free_graphics_and_drains_before_lifecycle_changes(self):
        source=(BASE/'runtime_api.cpp').read_text()
        start=source.index('    bool async_submission_completion{};')
        section=source[start:source.index('    cpu_render_decided =',start)]
        for contract in ('queue == 0u','!has_diagnostic_flip','deferred_dma_writes.empty()',
                         'deferred_data_writes.empty()','deferred_release_writes.empty()',
                         'deferred_release_interrupts.empty()','Ps5AsyncSubmissionCompletionSelected()',
                         'Gen5SubmissionCapture::Failed','!retirement.AwaitRetirement()'):
            self.assertIn(contract,section)
        self.assertIn('g_ps5_marker_title == "PPSA28997"',source)
        self.assertIn('"diag-ps5-async-submission-completion-scoped"',source)
        shutdown=extract.block(source,'void ShutdownGen5CommandWorker() {')
        self.assertLess(shutdown.index('g_gen5_command_worker.Stop()'),
                        shutdown.index('g_gen5_submission_worker.Stop()'))
        completion=extract.block(source,'bool ExecuteGen5SubmissionCompletion(')
        self.assertLess(completion.index('retirement.AwaitRetirement()'),
                        completion.index('PostGraphicsSubmissionComplete()'))
        self.assertIn('g_runtime.shutdown_requested.load',completion)
        self.assertIn('g_gen5_submission_worker.ResetSession()',source)


if __name__=='__main__':unittest.main()

"""Execute independent EOP handoff through real DCB and native-fence owners."""
from pathlib import Path
from tests import test_ps5_coalesced_dcb_completions_execution as coalesced
from tests import test_ps5_constant_release_labels_execution as labels

ROOT=Path(__file__).resolve().parents[1]


class ReferenceEopHandoff(coalesced.CoalescedCompletions):
    def fixture(self):
        cpp=super().fixture()
        original='std::vector<int>deferred_dma_writes,deferred_data_writes,deferred_release_writes,deferred_release_interrupts;'
        assert cpp.count(original)==1
        cpp=cpp.replace(original,'std::vector<int>deferred_dma_writes,deferred_data_writes,deferred_release_writes;\n'
            'std::vector<uint32_t>deferred_release_interrupts;')
        needle='void PostGraphicsSubmissionComplete(){++events;}'
        assert cpp.count(needle)==1
        cpp=cpp.replace(needle,r'''
std::vector<uint32_t>published_irqs;
std::vector<unsigned>publication_order;
void PostGraphicsEqEvents(std::span<const uint32_t>contexts){
 for(auto context:contexts){published_irqs.push_back(context);publication_order.push_back(1);}}
void PostGraphicsSubmissionComplete(){++events;publication_order.push_back(2);}
''')
        return '#define LSX4_PS5_REFERENCE_EOP_HANDOFF 1\n'+cpp

    def test_irq_dcb_returns_without_waiting_but_callbacks_need_the_actual_native_fence(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();captured_owner=make(native);
 deferred_release_interrupts={7,11,7};following=true;
 assert(dcb());until([&]{return native->entered.load();});
 assert(deferred_release_interrupts.empty()&&!g_gen5_dcb_completion_batch.Pending());
 assert(capture_calls==1&&!last_boundary&&!events&&published_irqs.empty());
 native->ready=true;assert(DrainGen5SubmissionCompletions());
 assert((published_irqs==std::vector<uint32_t>{7,11,7}));
 assert((publication_order==std::vector<unsigned>{1,1,1,2}));
 assert(native->waits==1&&events==1);g_gen5_submission_worker.Stop();}
''')

    def test_failed_native_fence_never_publishes_irq_or_dcb_events(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();native->fail=true;captured_owner=make(native);
 deferred_release_interrupts={23};following=false;assert(dcb());
 until([&]{return native->entered.load();});assert(!events&&published_irqs.empty());
 native->ready=true;assert(!DrainGen5SubmissionCompletions());
 assert(!events&&published_irqs.empty()&&g_runtime.shutdown_requested&&failures==1);
 g_gen5_submission_worker.Stop();}
''')

    def test_prior_coalesced_dcbs_keep_their_guest_event_order_before_current_irq(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();captured_owner=make(native);
 for(unsigned i=0;i<3;++i)assert(g_gen5_dcb_completion_batch.DeferFollowing(true));
 deferred_release_interrupts={42};following=false;assert(dcb());
 until([&]{return native->entered.load();});assert(publication_order.empty());
 native->ready=true;assert(DrainGen5SubmissionCompletions());
 assert((publication_order==std::vector<unsigned>{2,2,2,1,2}));
 assert(events==4&&published_irqs==std::vector<uint32_t>{42});
 g_gen5_submission_worker.Stop();}
''')

    def test_irq_context_limit_and_cpu_writes_keep_original_fallback_ownership(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();native->ready=true;captured_owner=make(native);
 deferred_release_interrupts.assign(Gen5SubmissionRetirement::EndOfPipeInterruptLimit+1,9);
 assert(dcb()&&!capture_calls&&!g_gen5_submission_accepted);
 assert(deferred_release_interrupts.size()==65&&published_irqs.empty());
 deferred_release_interrupts={17};deferred_release_writes.push_back(1);
 assert(dcb()&&!capture_calls&&deferred_release_interrupts.front()==17&&published_irqs.empty());
 deferred_release_writes.clear();deferred_data_writes.push_back(1);
 assert(dcb()&&!capture_calls&&published_irqs.empty());
 deferred_data_writes.clear();has_diagnostic_flip=true;
 assert(dcb()&&!capture_calls&&published_irqs.empty());}
''')

    def test_refused_completion_queue_keeps_irq_owned_by_the_old_synchronous_path(self):
        self.execute(self.fixture()+r'''
int main(){g_gen5_submission_worker.Stop();auto native=std::make_shared<Waiter>();
 captured_owner=make(native);deferred_release_interrupts={19};following=false;
 std::atomic<bool>done{};std::thread command([&]{assert(dcb());done=true;});
 until([&]{return native->entered.load();});assert(!done&&!events&&published_irqs.empty());
 native->ready=true;command.join();
 assert(done&&native->waits==1&&deferred_release_interrupts==std::vector<uint32_t>{19});
 assert(published_irqs.empty()&&!events);}
''')

    def test_bounded_context_storage_preserves_every_value_after_source_is_changed(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();captured_owner=make(native);
 Gen5SubmissionRetirement job;assert(job.Add(captured_owner));
 std::array<uint32_t,64>contexts;for(unsigned i=0;i<64;++i)contexts[i]=100+i;
 assert(job.SetEndOfPipeInterrupts(contexts));
 std::array<uint32_t,65>too_many{};assert(!job.SetEndOfPipeInterrupts(too_many));
 assert(QueueGen5SubmissionCompletion(job));contexts.fill(0);
 until([&]{return native->entered.load();});assert(published_irqs.empty());
 native->ready=true;assert(DrainGen5SubmissionCompletions());
 assert(published_irqs.size()==64&&published_irqs.front()==100&&published_irqs.back()==163);
 g_gen5_submission_worker.Stop();}
''')

    def test_source_never_suppresses_legacy_irqs_on_queue_or_capture_refusal(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertIn('if(async_submission_completion)deferred_release_interrupts.clear();',source)
        self.assertIn('if (!deferred_release_interrupts.empty()) {\n        PostGraphicsEqEvents(deferred_release_interrupts);',source)
        self.assertIn('retirement.SetEndOfPipeInterrupts(deferred_release_interrupts)',source)
        completion=source[source.index('bool ExecuteGen5SubmissionCompletion('):source.index('bool Ps5AsyncSubmissionCompletionSelected() {')]
        self.assertLess(completion.index('if (!retired)'),completion.index('PostGraphicsEqEvents'))
        self.assertLess(completion.index('PostGraphicsEqEvents'),completion.index('if(retirement.completion_events)PostGraphicsSubmissionComplete'))


class ReferenceTimestampLabel(labels.ConstantReleaseLabels):
    def test_parse_time_timestamp_keeps_100mhz_units_and_does_not_claim_gpu_completion(self):
        self.execute('#define LSX4_PS5_REFERENCE_EOP_HANDOFF 1\n'+self.fixture()+r'''
#include "agc_release_timestamp.h"
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 const auto timestamp=CaptureAgcReleaseTimestamp(true,3,[]{return uint64_t{1234567890};});
 assert(timestamp&&*timestamp==123456789);
 assert(TryPublishGen5ConstantReleaseLabel(uintptr_t(label.data()),*timestamp,3));
 uint64_t written{};std::memcpy(&written,label.data(),8);assert(written==123456789);
 assert(!s->submits&&!s->waits&&captured_owner->CurrentStatus()==Producer::Status::Scheduled);
 s->complete=true;assert(captured_owner->AwaitRetirement());queue.Close();}
''')

"""Execute real DCB-end coalescing, real completion body and native-wait gates."""
from pathlib import Path
from tests import test_ps5_async_suspend_point_execution as async_tests
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]


class CoalescedCompletions(async_tests.PassiveAsyncSuspendPoint):
    def fixture(self):
        cpp=super().fixture()
        needle='std::shared_ptr<Gen5QueuedProducer>captured_owner;'
        assert cpp.count(needle)==1
        cpp=cpp.replace(needle,
            'thread_local Gen5DcbCompletionBatch g_gen5_dcb_completion_batch;\n'
            'std::atomic<unsigned>capture_calls{},boundary_drains{};bool last_boundary{};\n'+needle)
        needle='Gen5SubmissionRetirement&job){assert(context);'
        assert cpp.count(needle)==1
        cpp=cpp.replace(needle,'Gen5SubmissionRetirement&job,bool submit_boundary=true){'
            'assert(context);++capture_calls;last_boundary=submit_boundary;')
        cpp+=r'''
namespace Lsx4::Ps5Desktop {
bool CompleteVulkanGen5SuspendPoint(bool(*)(),bool(*)(),void*context){
 assert(context&&captured_owner);++boundary_drains;return captured_owner->AwaitRetirement();}}
'''
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        cpp+=extract.block(source,'bool DrainGen5PendingDcbCompletions() {')
        cpp+=r'''
#include <stdexcept>
bool following=true,has_diagnostic_flip{};
unsigned queue{},offset{};uint64_t result{};
std::vector<int>deferred_dma_writes,deferred_data_writes,deferred_release_writes,deferred_release_interrupts;
bool UseFullGen5Graphics(){return true;}
bool Gen5CommandWorkerHasFollowingWork(){return following;}
uint64_t OrbisError(uint32_t code){return code;}
struct {void Fail(unsigned,unsigned){}}submit_trace;
void FlushDeferredGen5ColorsAtBoundary(){if(!DrainGen5PendingDcbCompletions())throw std::runtime_error("retirement failed");}
bool dcb(){
'''
        start=source.index('    bool async_submission_completion{};')
        section=source[start:source.index('    cpu_render_decided =',start)]
        cpp+='#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)\n'+section+'\nreturn result==0;}\n'
        return ('#define __ANDROID__ 1\n#define LSX4_PS5_COALESCED_DCB_COMPLETIONS 1\n'
            '#define LSX4_PS5_DRAIN_BOUNDARY_SUBMIT 1\n'+cpp)

    def test_four_small_dcbs_do_not_capture_and_all_five_events_wait_for_actual_gpu(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();captured_owner=make(native);
 for(unsigned i=1;i<=4;++i){assert(dcb());assert(g_gen5_dcb_completion_batch.Pending()==i);}
 assert(!capture_calls&&!events&&!g_gen5_submission_accepted);
 following=false;assert(dcb());until([&]{return native->entered.load();});
 assert(capture_calls==1&&last_boundary&&!g_gen5_dcb_completion_batch.Pending()&&!events);
 native->ready=true;assert(DrainGen5SubmissionCompletions());
 assert(events==5&&g_gen5_submission_accepted==1&&g_gen5_submission_completed==1&&native->waits==1);
 g_gen5_submission_worker.Stop();}
''')

    def test_notification_bound_forces_a_real_capture_even_with_more_work(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();captured_owner=make(native);
 for(unsigned i=0;i<Gen5DcbCompletionBatch::Limit;++i)assert(dcb());
 assert(g_gen5_dcb_completion_batch.Full()&&!capture_calls&&!events);
 assert(dcb());until([&]{return native->entered.load();});
 assert(last_boundary&&capture_calls==1&&!g_gen5_dcb_completion_batch.Pending()&&!events);
 native->ready=true;assert(DrainGen5SubmissionCompletions());
 assert(events==Gen5DcbCompletionBatch::Limit+1);g_gen5_submission_worker.Stop();}
''')

    def test_suspend_point_inherits_all_prior_events_without_faking_gpu_completion(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();captured_owner=make(native);
 for(unsigned i=0;i<4;++i)assert(g_gen5_dcb_completion_batch.DeferFollowing(true));
 Gen5SuspendPoint gate;Gen5SuspendPoint::Owner point;assert(gate.Acquire(point));
 assert(ExecuteGen5SuspendPoint(point)&&!point);until([&]{return native->entered.load();});
 assert(!events&&!g_gen5_dcb_completion_batch.Pending());
 std::atomic<bool>next{};std::thread waiter([&]{Gen5SuspendPoint::Owner owner;
  assert(gate.Acquire(owner));next=true;owner.Finish(true);});
 native->ready=true;waiter.join();assert(DrainGen5SubmissionCompletions());
 assert(next&&events==4&&native->waits==1);g_gen5_submission_worker.Stop();}
''')

    def test_refused_capture_drains_prior_dcbs_before_current_cpu_observer(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();captured_owner=make(native);
 std::atomic<bool>done{};std::thread command([&]{
  assert(g_gen5_dcb_completion_batch.DeferFollowing(true));
  assert(g_gen5_dcb_completion_batch.DeferFollowing(true));
  following=false;capture=Gen5SubmissionCapture::Refused;assert(dcb());
  assert(!g_gen5_dcb_completion_batch.Pending());done=true;});
 until([&]{return native->entered.load();});assert(!events&&!done&&boundary_drains==1);
 native->ready=true;command.join();assert(done&&events==2&&!g_gen5_submission_accepted);
}
''')

    def test_failed_prefix_drain_keeps_notification_ownership_and_posts_nothing(self):
        self.execute(self.fixture()+r'''
int main(){auto native=std::make_shared<Waiter>();native->fail=true;native->ready=true;
 captured_owner=make(native);assert(g_gen5_dcb_completion_batch.DeferFollowing(true));
 assert(!DrainGen5PendingDcbCompletions());
 assert(g_gen5_dcb_completion_batch.Pending()==1&&!events&&boundary_drains==1);
}
''')

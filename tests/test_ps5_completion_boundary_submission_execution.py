"""Execute the actual capture boundary with real batched native-fence owners."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as extract
from tests import test_ps5_native_submission_batch_execution as native

ROOT = Path(__file__).resolve().parents[1]


class CompletionBoundary(unittest.TestCase):
    def execute(self, body):
        native.NativeSubmissionBatch.execute(self, body, '')

    def fixture(self, selected=True):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        return (('#define LSX4_PS5_COMPLETION_BOUNDARY_SUBMIT 1\n' if selected else '') + native.PREAMBLE + r'''
#include "gen5_submission_retirement.h"
#include <future>
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
using Gen5NativeBatch=Queue;
struct Cohort {bool occupied=true;VkDevice device=handle<VkDevice>(1);
 VkCommandPool command_pool=handle<VkCommandPool>(3);uint64_t device_generation=7;
 std::shared_ptr<Producer> producer;};
struct Presenter {bool queued_output_flow=true,resident_attachment_flow=true,render_capture{},
 permanently_failed{},reference_combat_flow=true;
 struct {bool vertex{},pixel{};}gpu_validation_scope;
 VkDevice device=handle<VkDevice>(1);VkCommandPool command_pool=handle<VkCommandPool>(3);
 uint64_t graphics_pipeline_device_generation=7;
 std::vector<int> deferred_draws;
 struct {bool prefix{};bool AcceptedPrefix()const{return prefix;}}early_draw_submission;
 std::vector<Cohort>queued_draw_cohorts;
}g_presenter;
std::mutex g_mutex;
struct {bool active{},depth{},dirty{};unsigned mask{};}g_pending_colors;
std::array<std::shared_ptr<int>,2>g_pending_depth_epoch_tickets;
bool Gen5PendingDepthEpochCurrent(VulkanGen5ReadBytes,void*){return true;}
enum class Gen5DeferOutputResult{Protected,Fallback,Fatal};
Gen5DeferOutputResult output_result=Gen5DeferOutputResult::Protected;
Gen5DeferOutputResult TryQueueGen5PendingOutputs(Presenter&,VulkanGen5ReadBytes,
 VulkanGen5WriteBytes,void*,bool,bool){return output_result;}
std::unique_ptr<Gen5NativeBatch>g_gen5_native_batch;
Gen5SubmissionCapture CaptureVulkanGen5SubmissionRetirement(VulkanGen5ReadBytes,
 VulkanGen5WriteBytes,void*,Gen5SubmissionRetirement&,bool=true);
''' + extract.block(source,'Gen5SubmissionCapture CaptureVulkanGen5SubmissionRetirement('))

    def test_a_captured_graphics_job_with_following_work_waits_for_the_real_drain_boundary(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex queue_mutex;
 g_gen5_native_batch=std::make_unique<Queue>(std::chrono::milliseconds(1000));
 auto a=prepare(s,queue_mutex);auto p=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};
 assert(g_gen5_native_batch->Enqueue(a.native,a.resolution,commands));
 g_presenter.queued_draw_cohorts={{true,handle<VkDevice>(1),handle<VkCommandPool>(3),7,p}};
 Gen5SubmissionRetirement first;
 assert(CaptureVulkanGen5SubmissionRetirement(nullptr,nullptr,nullptr,first,false)==Gen5SubmissionCapture::Captured);
 auto completion=std::async(std::launch::async,[&]{return first.AwaitRetirementFromCompletionWorker();});
 assert(completion.wait_for(std::chrono::milliseconds(20))==std::future_status::timeout);
 assert(!s->submits&&p->CurrentStatus()==Producer::Status::Scheduled);
 Gen5SubmissionRetirement drain;
 assert(CaptureVulkanGen5SubmissionRetirement(nullptr,nullptr,nullptr,drain,true)==Gen5SubmissionCapture::Captured);
 assert(s->submits==1&&!p->CanReleaseResources());s->complete=true;
 assert(completion.get()&&drain.AwaitRetirementFromCompletionWorker()&&s->waits==1);
 g_gen5_native_batch.reset();}
''')

    def test_actual_capture_submits_at_boundary_without_waiting_or_faking_retirement(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex queue_mutex;
 g_gen5_native_batch=std::make_unique<Queue>(std::chrono::milliseconds(1000));
 auto a=prepare(s,queue_mutex),b=prepare(s,queue_mutex);
 auto pa=a.resolution.Producer(),pb=b.resolution.Producer();
 const std::array ca{handle<VkCommandBuffer>(11)},cb{handle<VkCommandBuffer>(12)};
 assert(g_gen5_native_batch->Enqueue(a.native,a.resolution,ca));
 assert(g_gen5_native_batch->Enqueue(b.native,b.resolution,cb));
 g_presenter.queued_draw_cohorts={{true,handle<VkDevice>(1),handle<VkCommandPool>(3),7,pa},
 {true,handle<VkDevice>(1),handle<VkCommandPool>(3),7,pb}};
 Gen5SubmissionRetirement captured;
 assert(CaptureVulkanGen5SubmissionRetirement(nullptr,nullptr,nullptr,captured)==Gen5SubmissionCapture::Captured);
 assert(captured.Size()==2&&s->submits==1&&!s->waits);
 assert(pa->CurrentStatus()==Producer::Status::Accepted&&!pa->CanReleaseResources());
 auto background=std::async(std::launch::async,[&]{return captured.AwaitRetirementFromCompletionWorker();});
 assert(background.wait_for(std::chrono::milliseconds(20))==std::future_status::timeout);
 assert(!pa->CanReleaseResources()&&!pb->CanReleaseResources());
 s->complete=true;assert(background.get()&&s->waits==1);
 assert(pa->CanReleaseResources()&&pb->CanReleaseResources());
 g_gen5_native_batch.reset();
}
''')

    def test_unselected_build_and_unselected_title_preserve_original_deferred_submission(self):
        for compiled in (False, True):
            with self.subTest(compiled=compiled):
                self.execute(self.fixture(compiled)+r'''
int main(){auto s=std::make_shared<State>();std::mutex queue_mutex;
#if defined(LSX4_PS5_COMPLETION_BOUNDARY_SUBMIT)
 g_presenter.reference_combat_flow=false;
#endif
 g_gen5_native_batch=std::make_unique<Queue>(std::chrono::milliseconds(1000));
 auto a=prepare(s,queue_mutex);auto p=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};
 assert(g_gen5_native_batch->Enqueue(a.native,a.resolution,commands));
 g_presenter.queued_draw_cohorts={{true,handle<VkDevice>(1),handle<VkCommandPool>(3),7,p}};
 Gen5SubmissionRetirement captured;
 assert(CaptureVulkanGen5SubmissionRetirement(nullptr,nullptr,nullptr,captured)==Gen5SubmissionCapture::Captured);
 assert(!s->submits&&p->CurrentStatus()==Producer::Status::Scheduled);
 assert(captured.AwaitRetirement()&&s->submits==1&&s->waits==1);
 g_gen5_native_batch.reset();}
''')

    def test_refused_capture_and_wrong_generation_do_not_submit_or_claim_completion(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();std::mutex queue_mutex;
 g_gen5_native_batch=std::make_unique<Queue>(std::chrono::milliseconds(1000));
 auto a=prepare(s,queue_mutex);auto p=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};
 assert(g_gen5_native_batch->Enqueue(a.native,a.resolution,commands));
 g_presenter.queued_draw_cohorts={{true,handle<VkDevice>(1),handle<VkCommandPool>(3),8,p}};
 Gen5SubmissionRetirement captured;g_presenter.render_capture=true;
 assert(CaptureVulkanGen5SubmissionRetirement(nullptr,nullptr,nullptr,captured)==Gen5SubmissionCapture::Refused);
 g_presenter.render_capture=false;
 assert(CaptureVulkanGen5SubmissionRetirement(nullptr,nullptr,nullptr,captured)==Gen5SubmissionCapture::Failed);
 assert(!s->submits&&!captured.Size()&&!p->CanReleaseResources());
 assert(p->AwaitRetirement());g_gen5_native_batch.reset();}
''')

    def test_native_submit_failure_is_not_reported_as_captured_or_retired(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->result=VK_ERROR_DEVICE_LOST;std::mutex queue_mutex;
 g_gen5_native_batch=std::make_unique<Queue>(std::chrono::milliseconds(1000));
 auto a=prepare(s,queue_mutex);auto p=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};
 assert(g_gen5_native_batch->Enqueue(a.native,a.resolution,commands));
 g_presenter.queued_draw_cohorts={{true,handle<VkDevice>(1),handle<VkCommandPool>(3),7,p}};
 Gen5SubmissionRetirement captured;
 assert(CaptureVulkanGen5SubmissionRetirement(nullptr,nullptr,nullptr,captured)==Gen5SubmissionCapture::Failed);
 assert(s->submits==1&&!s->waits&&!captured.AwaitRetirementFromCompletionWorker());
 assert(p->CurrentStatus()==Producer::Status::DeviceLost);
 g_gen5_native_batch.reset();}
''')


if __name__=='__main__':unittest.main()

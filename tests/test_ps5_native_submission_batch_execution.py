"""Execute scheduled receipts and the actual shared-fence native submission path."""
import unittest
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as compiler

PREAMBLE = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_queued_vulkan_fence.h"
#include "gen5_native_submission_batch.h"
#include <cassert>
#include <atomic>
#include <map>
#include <vector>
using namespace Lsx4::Ps5Desktop;
template<class T>T handle(uintptr_t n){return (T)n;}
struct State {
 std::mutex mutex;
 unsigned next=100,submits{},waits{},destroyed{};
 std::map<VkFence,bool> fences;
 std::vector<VkCommandBuffer> commands;
 VkResult result=VK_SUCCESS;
 std::atomic<bool> complete{true},entered{};
};
struct Api {
 std::shared_ptr<State>s;
 VkResult vkCreateFence(VkDevice,const VkFenceCreateInfo*,const void*,VkFence*out){
  const std::lock_guard lock{s->mutex};*out=handle<VkFence>(s->next++);s->fences[*out]=false;return VK_SUCCESS;}
 void vkDestroyFence(VkDevice,VkFence fence,const void*){
  const std::lock_guard lock{s->mutex};assert(s->fences.contains(fence)&&!s->fences[fence]);
  s->fences.erase(fence);++s->destroyed;}
 VkResult vkQueueSubmit(VkQueue,unsigned count,const VkSubmitInfo*submit,VkFence fence){
  const std::lock_guard lock{s->mutex};assert(count==1&&s->fences.contains(fence)&&!s->fences[fence]);
  ++s->submits;s->commands.insert(s->commands.end(),submit->pCommandBuffers,submit->pCommandBuffers+submit->commandBufferCount);
  s->fences[fence]=s->result==VK_SUCCESS;return s->result;}
 VkResult vkWaitForFences(VkDevice,unsigned count,const VkFence*f,VkBool32 all,uint64_t){
  assert(count==1&&all);s->entered=true;
  auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
  while(!s->complete){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
  const std::lock_guard lock{s->mutex};assert(s->fences.contains(*f));s->fences[*f]=false;++s->waits;return VK_SUCCESS;}
 VkResult vkGetFenceStatus(VkDevice,VkFence f){
  if(!s->complete)return VK_NOT_READY;
  const std::lock_guard lock{s->mutex};assert(s->fences.contains(f));s->fences[f]=false;return VK_SUCCESS;}
 VkResult vkQueueWaitIdle(VkQueue){const std::lock_guard lock{s->mutex};for(auto&[f,b]:s->fences)b=false;return VK_SUCCESS;}
};
using Native=Gen5QueuedVulkanFence<Api>;
using Queue=Gen5NativeSubmissionBatch<Native>;
using Producer=Gen5QueuedProducer;
auto prepare(const std::shared_ptr<State>&s,std::mutex&q){return Native::Prepare(Api{s},q,handle<VkDevice>(1),handle<VkQueue>(2),0);}
'''


class NativeSubmissionBatch(unittest.TestCase):
    execute = compiler.GraphicsPipelineBundleCache.execute

    def test_background_retirement_does_not_flush_but_actual_cpu_observer_still_does(self):
        self.execute(r'''
#include <future>
int main(){auto s=std::make_shared<State>();std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));
 const std::array commands{handle<VkCommandBuffer>(11)};
 auto a=prepare(s,mutex);auto p=a.resolution.Producer();assert(queue.Enqueue(a.native,a.resolution,commands));
 auto background=std::async(std::launch::async,[&]{return p->AwaitRetirementFromCompletionWorker();});
 assert(background.wait_for(std::chrono::milliseconds(20))==std::future_status::timeout);
 assert(p->CurrentStatus()==Producer::Status::Scheduled&&!s->submits&&!s->waits&&!p->CanReleaseResources());
 const std::array second_commands{handle<VkCommandBuffer>(12)};
 auto b=prepare(s,mutex);auto second=b.resolution.Producer();assert(queue.Enqueue(b.native,b.resolution,second_commands));
 // The real CPU observer forces both scheduled cohorts and still establishes
 // actual fence retirement, independently of the parked background worker.
 assert(p->AwaitRetirement()&&background.get());assert(second->AwaitRetirement());
 assert(s->submits==1&&s->waits==1&&s->commands.size()==2&&queue.Stats().cohorts==2);
 queue.Close();a.native.reset();b.native.reset();p.reset();second.reset();assert(s->fences.empty());
}
''',PREAMBLE)

    def test_passive_worker_is_woken_by_original_batch_deadline_and_never_retires_an_unsignaled_fence(self):
        self.execute(r'''
#include <future>
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(5));
 const std::array commands{handle<VkCommandBuffer>(11)};
 auto a=prepare(s,mutex);auto p=a.resolution.Producer();assert(queue.Enqueue(a.native,a.resolution,commands));
 auto background=std::async(std::launch::async,[&]{return p->AwaitRetirementFromCompletionWorker();});
 auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(2);
 while(!s->entered){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
 assert(queue.Stats().submissions==1&&!p->CanReleaseResources());
 assert(background.wait_for(std::chrono::milliseconds(10))==std::future_status::timeout);
 s->complete=true;assert(background.get()&&p->CanReleaseResources());
 queue.Close();a.native.reset();p.reset();assert(s->submits==1&&s->waits==1&&s->fences.empty());
}
''',PREAMBLE)

    def test_optional_observer_stack_callback_is_timed_nonempty_observer_only_and_outside_metadata_lock(self):
        self.execute(r'''
std::atomic<bool> recording{};Queue* observed_queue{};unsigned callbacks{};
bool selected() noexcept{return recording.load();}
void observe(size_t cohorts,size_t commands) noexcept {
 assert(cohorts==1&&commands==1&&observed_queue);
 // This takes the batch's metadata mutex. A callback under that lock would
 // deadlock; observation must not submit, accept or retire the pending work.
 assert(observed_queue->Stats().submissions==2);++callbacks;
}
int main(){auto s=std::make_shared<State>();std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000),selected,observe);observed_queue=&queue;
 const std::array commands{handle<VkCommandBuffer>(11)};
 for(unsigned i=0;i<3;++i){recording=i!=0;
  auto a=prepare(s,mutex);auto p=a.resolution.Producer();
  assert(queue.Enqueue(a.native,a.resolution,commands));
  queue.Flush(i==1?Queue::FlushSource::Threshold:Queue::FlushSource::Observer);
  assert(callbacks==(i==2?1:0)&&s->submits==i+1&&s->commands.size()==i+1);
  assert(!p->CanReleaseResources()&&p->AwaitRetirement());
  a.native.reset();p.reset();assert(s->fences.empty());
 }
 queue.Flush();queue.Close();assert(callbacks==1&&s->submits==3&&s->waits==3);
}
''',PREAMBLE)

    def test_optional_timing_observes_only_selected_flushes_without_changing_retirement(self):
        self.execute(r'''
std::atomic<bool> timing_enabled{};
bool selected() noexcept{return timing_enabled.load();}
int main(){auto s=std::make_shared<State>();std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000),selected);
 const std::array commands{handle<VkCommandBuffer>(11)};
 for(unsigned i=0;i<3;++i){
  timing_enabled=i==1;
  auto a=prepare(s,mutex);auto p=a.resolution.Producer();
  assert(queue.Enqueue(a.native,a.resolution,commands));
  queue.Flush();assert(p->CurrentStatus()==Producer::Status::Accepted);
  auto stats=queue.Stats();assert(stats.submissions==i+1&&stats.cohorts==i+1);
  assert(stats.timing.samples==(i?1:0));
  if(i){assert(stats.timing.cohorts==1&&stats.timing.age_ns>0);
   assert(stats.timing.reasons[unsigned(Queue::FlushSource::Observer)]==1);
   assert(stats.timing.max_age_ns==stats.timing.age_ns);
   assert(stats.timing.max_submit_wall_ns==stats.timing.submit_wall_ns);}
  assert(!p->CanReleaseResources());assert(p->AwaitRetirement());
  a.native.reset();p.reset();assert(s->fences.empty());
 }
 queue.Close();assert(queue.Stats().timing.samples==1&&s->submits==3&&s->waits==3);
}
''', PREAMBLE)

    def test_default_constructor_performs_no_timing_observations(self):
        self.execute(r'''
int main(){auto s=std::make_shared<State>();std::mutex mutex;Queue queue(std::chrono::milliseconds(1000));
 auto a=prepare(s,mutex);auto p=a.resolution.Producer();const std::array c{handle<VkCommandBuffer>(7)};
 assert(queue.Enqueue(a.native,a.resolution,c));queue.Flush();assert(p->AwaitRetirement());
 auto stats=queue.Stats();assert(!stats.timing.samples&&!stats.timing.age_ns&&!stats.timing.submit_wall_ns);
 for(auto count:stats.timing.reasons)assert(!count);
 queue.Close();a.native.reset();p.reset();assert(s->fences.empty());}
''', PREAMBLE)

    def test_queue_failure_is_terminal_and_failed_admission_detaches_callback(self):
        self.execute(r'''
int main(){auto s=std::make_shared<State>();std::mutex mutex;Queue queue(std::chrono::milliseconds(1000));
 auto wrong=prepare(s,mutex);assert(wrong.resolution.MarkScheduled(queue.Domain()+1));
 const std::array commands{handle<VkCommandBuffer>(11)};
 assert(!queue.Enqueue(wrong.native,wrong.resolution,commands));
 assert(queue.LastAdmission()==Queue::Admission::ResolutionScheduled&&queue.TerminalResult()==VK_SUCCESS);
 assert(!wrong.native->HasScheduledQueue(queue.Domain()));wrong.resolution.Reject();wrong.native.reset();
 auto a=prepare(s,mutex);auto p=a.resolution.Producer();s->result=VK_ERROR_DEVICE_LOST;
 assert(queue.Enqueue(a.native,a.resolution,commands));queue.Flush();assert(!p->AwaitRetirement());
 auto b=prepare(s,mutex);assert(!queue.Enqueue(b.native,b.resolution,commands));
 assert(queue.LastAdmission()==Queue::Admission::TerminalFailure&&queue.TerminalResult()==VK_ERROR_DEVICE_LOST);
 b.resolution.Reject();b.native.reset();queue.Close();assert(s->submits==1);
 a.native.reset();p.reset();assert(s->fences.empty());
}
''', PREAMBLE)

    def test_scheduled_cache_requires_same_queue_receipt_and_live_physical_ticket(self):
        self.execute(r'''
#include "gen5_protected_sampled_cache.h"
#include "gen5_queued_image_cache.h"
struct Resource{unsigned image{};};
struct Deleter{std::shared_ptr<State>s;void operator()(Resource&r)const noexcept{
 for(auto&[f,busy]:s->fences)assert(!busy);r={};}};
using Retired=Gen5ProtectedSampledCache<unsigned,Resource,Deleter>;
using Cache=Gen5QueuedImageCache<unsigned,Resource,Deleter,Retired,Native,4>;
int main(){auto s=std::make_shared<State>();std::mutex mutex;Queue queue(std::chrono::milliseconds(1000));
 Retired retired;Cache cache;cache.SelectScheduledDomain(queue.Domain());auto a=prepare(s,mutex);
 auto p=a.resolution.Producer();auto owner=cache.Reserve(retired,3,17,1024,Deleter{s},a);assert(owner);
 Gen5ProtectedOutputTicket ticket{handle<const void*>(44),9,4096,4096,7};
 Resource r{77};owner->TransferCommitted(r,ticket);cache.PublishScheduled(owner);
 assert(!owner->GpuReadable()&&!owner->GpuQueueReadable()&&!cache.Find(3,17,[](auto){return true;}));
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 cache.PublishScheduled(owner);assert(!owner->GpuReadable()&&owner->GpuQueueReadable());
 assert(!owner->PromoteRetired(retired));
 assert(cache.Find(3,17,[](auto&t){return t.version==9;}));
 assert(!cache.Find(3,17,[](auto&t){return t.version==10;}));
 assert(!cache.Find(3,18,[](auto){return true;}));
 assert(p->AwaitRetirement()&&s->submits==1&&s->waits==1);
 cache.ClearLookup();retired.ClearLookup();owner.reset();queue.Close();a.native.reset();p.reset();
 assert(s->fences.empty());
}
''', PREAMBLE)

    def test_fifo_shared_real_fence_and_scheduled_is_not_accepted(self):
        self.execute(r'''
int main(){auto s=std::make_shared<State>();std::mutex mutex;Queue queue(std::chrono::milliseconds(1000));
 auto a=prepare(s,mutex),b=prepare(s,mutex),c=prepare(s,mutex);
 auto pa=a.resolution.Producer(),pb=b.resolution.Producer(),pc=c.resolution.Producer();
 const std::array ca{handle<VkCommandBuffer>(11),handle<VkCommandBuffer>(12)};
 const std::array cb{handle<VkCommandBuffer>(21)},cc{handle<VkCommandBuffer>(31)};
 assert(!pa->HasScheduledInputReceipt(queue.Domain()));
 assert(queue.Enqueue(a.native,a.resolution,ca)&&queue.Enqueue(b.native,b.resolution,cb)&&queue.Enqueue(c.native,c.resolution,cc));
 assert(pa->CurrentStatus()==Producer::Status::Scheduled&&!pa->CanReleaseResources());
 assert(pa->HasScheduledInputReceipt(queue.Domain())&&!pa->HasScheduledInputReceipt(queue.Domain()+1));
 assert(a.native->HasScheduledQueue(queue.Domain())&&!a.native->HasScheduledQueue(queue.Domain()+1));
 queue.Flush();assert(s->submits==1&&s->commands==std::vector<VkCommandBuffer>({ca[0],ca[1],cb[0],cc[0]}));
 assert(pa->CurrentStatus()==Producer::Status::Accepted&&pb->CurrentStatus()==Producer::Status::Accepted);
 assert(!pa->CanReleaseResources()&&!pb->CanReleaseResources()&&!pc->CanReleaseResources());
 assert(pb->AwaitRetirement()&&pa->AwaitRetirement()&&pc->AwaitRetirement());
 assert(s->waits==1&&s->fences.empty()&&s->destroyed==3);
 auto stats=queue.Stats();assert(stats.submissions==1&&stats.cohorts==3&&stats.commands==4&&!stats.failures);
 queue.Close();a.native.reset();b.native.reset();c.native.reset();pa.reset();pb.reset();pc.reset();
}
''', PREAMBLE)

    def test_cpu_observer_forces_submission_but_still_waits_for_real_retirement(self):
        self.execute(r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);auto p=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 std::atomic<bool> published{};std::thread cpu([&]{assert(p->AwaitRetirement());published=true;});
 auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!s->entered){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
 assert(!published&&!p->CanReleaseResources());s->complete=true;cpu.join();assert(published&&s->submits==1&&s->waits==1);
 queue.Close();a.native.reset();p.reset();assert(s->fences.empty());
}
''', PREAMBLE)

    def test_rejection_and_device_loss_never_publish_or_promote(self):
        self.execute(r'''
int main(){for(auto failure:{VK_ERROR_OUT_OF_HOST_MEMORY,VK_ERROR_DEVICE_LOST}){
 auto s=std::make_shared<State>();s->result=failure;std::mutex mutex;Queue queue(std::chrono::milliseconds(1000));
 auto a=prepare(s,mutex),b=prepare(s,mutex);auto pa=a.resolution.Producer(),pb=b.resolution.Producer();
 const std::array ca{handle<VkCommandBuffer>(11)},cb{handle<VkCommandBuffer>(12)};
 assert(queue.Enqueue(a.native,a.resolution,ca)&&queue.Enqueue(b.native,b.resolution,cb));queue.Flush();
 assert(!pa->AwaitRetirement()&&!pb->AwaitRetirement());
 assert(pa->CanReleaseResources()&&pb->CanReleaseResources());
 assert(!pa->HasScheduledInputReceipt(queue.Domain())&&!pb->HasScheduledInputReceipt(queue.Domain()));
 assert(s->submits==1&&!s->waits&&queue.Stats().failures==1);queue.Close();
 a.native.reset();b.native.reset();pa.reset();pb.reset();assert(s->fences.empty());
}}
''', PREAMBLE)

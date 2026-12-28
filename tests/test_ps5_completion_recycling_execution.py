"""Execute the real native poll and renderer credit/reaping policy.

Concrete PFN outcomes and full original cohort cleanup are host seams, NOT a
phone/GPU/FPS result. Guest publication and all-work boundaries remain separate.
"""
import unittest
from tests import test_ps5_queued_vulkan_fence_execution as fence
from tests import test_ps5_queued_draw_cohort_execution as cohort
from tests import test_exact_snapshot_retry_execution as extract


class CompletionRecycling(unittest.TestCase):
    execute = fence.QueuedVulkanFence.execute

    def test_baseline_without_poll_holds_already_signaled_work_until_wait(self):
        self.execute(fence.QueuedVulkanFence().fixture()+r'''
int main(){auto s=std::make_shared<State>();s->poll=VK_SUCCESS;std::mutex queue;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto q=p.resolution.Producer();
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 assert(!q->CanReleaseResources()&&s->polls==0&&q->CurrentStatus()==Q::Status::Accepted);
 assert(q->AwaitRetirement()&&s->waits==1&&!s->idles);}
''')

    def test_actual_poll_requires_signaled_exact_fence_and_never_waits_or_idles(self):
        self.execute(fence.QueuedVulkanFence().fixture()+r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto q=p.resolution.Producer();
 assert(!q->TryPollRetirement()&&!s->polls);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 assert(!q->TryPollRetirement()&&s->polls==1&&!q->CanReleaseResources()&&s->live);
 s->poll=VK_ERROR_OUT_OF_HOST_MEMORY;
 assert(!q->TryPollRetirement()&&s->polls==2&&s->live&&q->CurrentStatus()==Q::Status::Accepted);
 s->poll=VK_SUCCESS;
 assert(q->TryPollRetirement()&&q->CanReleaseResources()&&q->CurrentStatus()==Q::Status::Retired);
 assert(!s->live&&!s->waits&&!s->idles&&s->destroyed==1);
 assert(q->AwaitRetirement()&&q->TryPollRetirement()&&s->polls==3&&!s->waits);
 auto result=p.native->NativeResults();assert(result.poll==VK_SUCCESS&&result.wait==VK_NOT_READY);
 s->dead=true;p.native.reset();q.reset();}
''')

    def test_poll_never_waits_behind_cpu_observer_and_cannot_rewrite_failed_verdict(self):
        self.execute(fence.QueuedVulkanFence().fixture()+r'''
int main(){auto s=std::make_shared<State>();s->release=false;std::mutex queue;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto q=p.resolution.Producer();
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 std::thread observer([&]{assert(q->AwaitRetirement());});until([&]{return s->entered.load();});
 assert(!q->TryPollRetirement()&&!s->polls);s->release=true;observer.join();
 assert(q->TryPollRetirement()&&!s->polls&&s->waits==1);
 auto bad=std::make_shared<State>();bad->wait=bad->idle=VK_ERROR_OUT_OF_HOST_MEMORY;
 auto b=Native::Prepare(Api{bad},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto failed=b.resolution.Producer();
 assert(b.native->Submit(b.resolution,commands)==VK_SUCCESS&&!failed->AwaitRetirement());
 bad->poll=VK_SUCCESS;assert(!failed->TryPollRetirement()&&!bad->polls);
 bad->idle=VK_SUCCESS;assert(failed->RetireForDeviceCleanup());
 assert(!failed->TryPollRetirement()&&failed->CurrentStatus()==Q::Status::Failed);}
''')

    def test_rejected_prefix_never_poll_retires_and_device_loss_never_publishes(self):
        self.execute(fence.QueuedVulkanFence().fixture()+r'''
int main(){std::mutex queue;
 for(bool lost:{false,true}){auto s=std::make_shared<State>();
  auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),2);auto q=p.resolution.Producer();s->prefix=true;
  if(lost){assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);s->poll=VK_ERROR_DEVICE_LOST;
   assert(q->TryPollRetirement()&&q->CanReleaseResources()&&!q->AwaitRetirement());
   assert(q->CurrentStatus()==Q::Status::DeviceLost&&!s->live&&!s->waits&&!s->idles);
  }else{s->submit=VK_ERROR_OUT_OF_HOST_MEMORY;
   assert(p.native->Submit(p.resolution,commands)==s->submit&&!q->TryPollRetirement()&&!s->polls&&s->prefix);
   assert(!q->AwaitRetirement()&&q->CanReleaseResources()&&s->idles==1&&!s->live);
  }}
}
''')

    def renderer(self):
        cpp=cohort.QueuedDrawCohort().fixture()



        cpp=cpp.replace('struct Presenter {',
            'struct Presenter {struct EmptyReadonlyAllocations {unsigned closes{};void Close()noexcept{++closes;}} readonly_buffer_allocations;',1)
        cpp=cpp.replace('unsigned waits{},closes{};',r'''
 unsigned polls{};bool signaled{},poll_lost{};
 Q::Poll PollAccepted()noexcept override{++polls;
  if(!signaled&&!poll_lost)return Q::Poll::Pending;
  inflight=false;retired=true;return poll_lost?Q::Poll::DeviceLost:Q::Poll::Retired;
 }
 unsigned waits{},closes{};''',1)
        return cpp+r'''
std::shared_ptr<NativeProof> add(Presenter&p,unsigned id,size_t draws=2){
 for(size_t i=0;i<draws;++i)enqueue(p,id+unsigned(i));
 auto prepared=NativeProof::Prepare();auto native=prepared.native;
 assert(TakeGen5QueuedDrawCohort(p,prepared,H<VkCommandBuffer>(19),no_outputs));
 prepared.resolution.Accept();return native;
}
'''

    def test_actual_ready_reap_and_pressure_wait_only_oldest_not_array_slot_or_newer_tail(self):
        self.execute(self.renderer()+r'''
int main(){Presenter p;p.queued_completion_recycling=true;
 auto a=add(p,200),b=add(p,202),c=add(p,204);assert(p.queued_draw_count==6&&owners==6);
 b->signaled=true;assert(EnsureGen5QueuedDrawCredits(p,12,0));
 assert(p.queued_draw_count==4&&owners==4&&p.queued_completion_reaps==1);
 assert(!a->waits&&!b->waits&&!c->waits&&p.queued_pressure_waits==0);
 assert(EnsureGen5QueuedDrawCredits(p,14,0)&&a->waits==1&&!c->waits);
 assert(p.queued_draw_count==2&&owners==2&&p.queued_pressure_waits==1);
 auto d=add(p,206);assert(p.queued_draw_cohorts[0].sequence>p.queued_draw_cohorts[2].sequence);
 assert(EnsureGen5QueuedDrawCredits(p,14,0)&&c->waits==1&&!d->waits);
 assert(owners==2&&p.queued_draw_count==2&&p.queued_pressure_waits==2);
 assert(!EnsureGen5QueuedDrawCredits(p,17,0)&&!d->waits); // oversized alone never waits
 assert(DrainGen5QueuedDrawCohorts(p)&&!owners&&d->waits==1);}
''')

    def test_default_path_and_real_byte_bound_do_not_buy_new_credits(self):
        self.execute(self.renderer()+r'''
int main(){Presenter p;auto a=add(p,200);a->signaled=true;
 assert(!EnsureGen5QueuedDrawCredits(p,16,0)&&!a->polls&&!a->waits);
 p.queued_completion_recycling=true;
 assert(EnsureGen5QueuedDrawCredits(p,16,Gen5DeferredDrawBytes)&&!owners&&!a->waits);
 auto b=add(p,202);assert(EnsureGen5QueuedDrawCredits(p,1,Gen5DeferredDrawBytes)&&b->waits==1&&!owners);
 assert(!EnsureGen5QueuedDrawCredits(p,1,Gen5DeferredDrawBytes,1));
 assert(!p.permanently_failed&&p.queued_draw_count==0);}
''')

    def test_device_loss_fails_closed_and_never_becomes_success(self):
        self.execute(self.renderer()+r'''
int main(){Presenter p;p.queued_completion_recycling=true;
 auto a=add(p,200);a->poll_lost=true;
 assert(!EnsureGen5QueuedDrawCredits(p,1,0)&&p.permanently_failed);
 assert(DrainGen5QueuedDrawCohorts(p)&&!owners&&!p.queued_draw_count);
 assert(!cache_returns);}
''')

    def test_failed_old_wait_retires_real_newer_prefix_before_fatal_cleanup(self):
        self.execute(self.renderer()+r'''
int main(){Presenter p;p.queued_completion_recycling=true;
 auto a=add(p,200);a->fail_wait=a->fail_close=true;
 enqueue(p,202);accept(p);assert(inflight&&!p.early_draws_retired);
 drain_results={VK_SUCCESS};drain_index=0;
 assert(!EnsureGen5QueuedDrawCredits(p,16,0)&&p.permanently_failed);
 assert(p.early_draws_retired&&!inflight&&drain_index==1&&owners==3);
 a->fail_close=false;assert(DrainGen5QueuedDrawCohorts(p)&&owners==1);
 ClearGen5DeferredDrawsAfterRetirement(p);assert(!owners);}
''')

    def test_complete_real_boundaries_are_unchanged_and_three_admissions_use_new_policy(self):
        text=cohort.SOURCE.read_text()
        for marker in ('Gen5DeferOutputResult TryQueueGen5PendingOutputs(',
                       'bool OrderVulkanGen5PipelineEventLocked(', 'bool ExecuteVulkanGen5Graphics('):
            self.assertIn('EnsureGen5QueuedDrawCredits(',extract.block(text,marker))
        all_boundary=extract.block(text,'bool RetireQueuedGen5BeforeBoundary(Presenter& presenter) {')
        self.assertIn('while (!DrainGen5QueuedDrawCohorts(presenter))',all_boundary)
        self.assertNotIn('queued_completion_recycling',all_boundary)
        self.assertIn('producers[i]->CurrentStatus() == Gen5QueuedProducer::Status::Retired',all_boundary)
        admission=extract.block(text,'bool EnsureGen5QueuedDrawCredits(')
        self.assertIn('std::terminate()',admission)
        self.assertIn('RetireSubmittedQueueAfterWaitFailure(',admission)


if __name__=='__main__':unittest.main()

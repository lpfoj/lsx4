"""Execute native cohort transfer/reaping with ORIGINAL production draw cleanup.

The independent native wait is a controlled boundary (the real PFN adapter has
its own execution suite). No phone, GPU throughput or full-route acceptance.
"""
from pathlib import Path
import unittest
from tests import test_ps5_joint_publication_wiring_execution as joint
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'


class QueuedDrawCohort(unittest.TestCase):
    execute=joint.JointPublicationWiring.execute

    def fixture(self):
        text=SOURCE.read_text()
        cpp=joint.JointPublicationWiring().publisher_fixture(queued_boundary_stub=False)
        free=support.block(cpp,'void vkFreeCommandBuffers(')



        cpp=cpp.replace(free,free.replace('assert(!inflight);',
            'assert(!inflight || (count==1 && I(cb[0])==19));'),1)
        cpp='#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(
            ROOT/'src/executor/ps5_desktop/gen5_queued_producer.h').as_posix()+'"\n' + \
            'template<class P>std::size_t Gen5ActiveDrawLimit(const P&) noexcept;\n'+cpp
        cpp='#define LSX4_PS5_DESKTOP_PATH 1\n#define VK_NO_PROTOTYPES 1\n#include "'+(
            ROOT/'src/executor/ps5_desktop/gen5_mutable_depth_feedback.h').as_posix()+'"\n'+cpp
        cpp='#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(
            ROOT/'src/executor/ps5_desktop/gen5_frame_queue_policy.h').as_posix()+'"\n'+cpp
        native=r'''
struct NativeProof final:Gen5QueuedProducer::Waiter {
 using Q=Gen5QueuedProducer;
 struct Prepared{std::shared_ptr<NativeProof>native;Q::Preparation resolution;
  explicit operator bool()const{return native&&bool(resolution);}};
 struct Results{VkResult submit=VK_NOT_READY,wait=VK_NOT_READY,drain=VK_NOT_READY;};
 unsigned waits{},closes{};size_t prefix{};bool fail_wait{},fail_close{},lost{};
 VkDevice device=H<VkDevice>(1);VkQueue queue=H<VkQueue>(2);
 static Prepared Prepare(size_t prefix=0){auto native=std::make_shared<NativeProof>();native->prefix=prefix;
  auto p=Q::Prepare(native);if(prefix)p.NoteAcceptedPrefix();return {native,std::move(p)};}
 size_t ActualAcceptedPrefix()const noexcept{return prefix;}
 VkDevice Device()const noexcept{return device;}
 VkQueue Queue()const noexcept{return queue;}
 VkFence PlannedFence()const noexcept{return H<VkFence>(991);}
 size_t OwnedMetadataBytes()const noexcept override{return sizeof(*this);}
 Q::Retirement WaitAccepted()noexcept override{++waits;
  if(fail_wait)return Q::Retirement::Failed;
  inflight=false;retired=true;return lost?Q::Retirement::DeviceLost:Q::Retirement::Retired;}
 Q::Retirement DrainRejectedPrefix()noexcept override{
  return CloseAfterRetirement()?Q::Retirement::Retired:Q::Retirement::Failed;}
 bool CloseAfterRetirement()noexcept{++closes;if(fail_close)return false;inflight=false;retired=true;return true;}
 Results NativeResults()const{return {VK_NOT_READY,lost?VK_ERROR_DEVICE_LOST:VK_NOT_READY,VK_SUCCESS};}
};
using Gen5QueuedNativeFence=NativeProof;
std::atomic<bool>g_queued_native_work_active{};
constexpr size_t Gen5MaxQueuedOutputs=11;
'''
        pos=cpp.index('struct Presenter {')
        cpp=cpp[:pos]+native+support.block(text,'struct Gen5QueuedDrawCohort {')+';\n'+cpp[pos:]
        presenter=support.block(cpp,'struct Presenter {')
        start=text.index('    std::array<Gen5QueuedDrawCohort, Gen5DeferredDrawLimit> queued_draw_cohorts{};')
        end=text.index('queued_pressure_waits{};',start)+len('queued_pressure_waits{};')
        fields=text[start:end].replace('    bool wide_draws{};','')
        cpp=cpp.replace(presenter,presenter[:-1]+'\n'+fields+'\nGen5FrameQueuePolicy frame_queue_policy{};\n}',1)
        cpp=cpp.replace('struct Presenter {','struct Presenter;\nbool RetireQueuedGen5BeforeBoundary(Presenter&);\nstruct Presenter {',1)
        draw_limit=support.block(text,'std::size_t Gen5ActiveDrawLimit(')
        if draw_limit not in cpp:
            cpp+='\ntemplate<class P>\n'+draw_limit+'\n'
        else:
            self.assertEqual(cpp.count(draw_limit),1)
        cpp+='\n'+support.block(text,'bool Gen5QueuedDrawCreditFits(')+'\n'
        cpp+=support.block(text,'Gen5QueuedDrawCohort* TakeGen5QueuedDrawCohort(')+'\n'
        cpp+=support.block(text,'bool RestoreGen5QueuedDrawCohort(')+'\n'
        cpp+=support.block(text,'class Gen5ScopedCohortCleanupState {')+';\n'
        cpp+=support.block(text,'bool ReapGen5QueuedDrawCohort(')+'\n'
        cpp+=support.block(text,'bool EnsureGen5QueuedDrawCredits(')+'\n'
        cpp+=support.block(text,'bool DrainGen5QueuedDrawCohorts(Presenter& presenter) {')+'\n'
        cpp+=support.block(text,'bool RetireQueuedGen5BeforeBoundary(Presenter& presenter) {')+'\n'
        return cpp+r'''
void enqueue(Presenter&p,unsigned id,size_t bytes=64){Gen5DeferredDrawResources draw;
 draw.command_buffer=H<VkCommandBuffer>(id);draw.fence=H<VkFence>(id+20);
 draw.bytes=bytes;draw.reuse_buffers=true;p.deferred_draws.emplace_back(std::move(draw));p.deferred_draw_bytes+=bytes;++owners;
}
void accept(Presenter&p){std::array<VkCommandBuffer,Gen5DeferredDrawLimit>commands{};
 for(size_t i=0;i<p.deferred_draws.size();++i)commands[i]=p.deferred_draws[i].command_buffer;
 auto result=p.early_draw_submission.TrySubmitPrefix(true,true,
  std::span<const VkCommandBuffer>(commands).first(p.deferred_draws.size()),p.deferred_draw_bytes,
  [](auto)noexcept{inflight=true;retired=false;return Gen5EarlySubmitAcceptance::Accepted;});
 assert(result.acceptance==Gen5EarlySubmitAcceptance::Accepted);
 for(auto&d:p.deferred_draws)d.submitted=true;
}
std::array<std::shared_ptr<const void>,9> no_outputs;
'''

    def test_original_cleanup_only_after_real_retirement_and_newer_tail_is_restored(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;enqueue(p,200);accept(p);auto prepared=NativeProof::Prepare(1);
 auto input=std::make_shared<int>(17);std::weak_ptr<int>weak=input;
 p.deferred_draws[0].pipeline_bundle=input;p.deferred_draws[0].queued_sampled_pins.push_back(input);input.reset();
 auto*c=TakeGen5QueuedDrawCohort(p,prepared,H<VkCommandBuffer>(19),no_outputs);assert(c);
 auto readback=std::make_shared<int>(42);std::weak_ptr<int>readback_weak=readback;
 c->readback_pins[0]=readback;readback.reset();
 assert(c->draws.size()==1&&c->early_submission.AcceptedPrefix()==1&&p.deferred_draws.empty());
 assert(p.queued_draw_count==1&&p.queued_draw_bytes==64&&!p.early_draw_submission.AcceptedPrefix());
 prepared.resolution.Accept();enqueue(p,201,128);
 assert(!ReapGen5QueuedDrawCohort(p,*c,false)&&owners==2&&!weak.expired()&&inflight&&!readback_weak.expired());
 const auto tail=p.deferred_draws[0].command_buffer;
 assert(ReapGen5QueuedDrawCohort(p,*c,true));
 assert(weak.expired()&&readback_weak.expired()&&owners==1&&!inflight&&retired&&!p.queued_draw_count&&!p.queued_draw_bytes);
 assert(p.deferred_draws.size()==1&&p.deferred_draws[0].command_buffer==tail&&p.deferred_draw_bytes==128);
 assert(!p.early_draw_submission.AcceptedPrefix()&&!p.early_draws_retired);
 ClearGen5DeferredDrawsAfterRetirement(p);assert(!owners);
}
''')

    def test_aggregate_draw_and_byte_credits_survive_moving_multiple_cohorts(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;
 for(unsigned batch=0;batch<8;++batch){enqueue(p,200,Gen5DeferredDrawBytes/16);enqueue(p,201,Gen5DeferredDrawBytes/16);
  auto prepared=NativeProof::Prepare();auto*c=TakeGen5QueuedDrawCohort(p,prepared,H<VkCommandBuffer>(19),no_outputs);
  assert(c&&p.deferred_draws.empty());prepared.resolution.Reject();
 }
 assert(p.queued_draw_count==16&&p.queued_draw_bytes==Gen5DeferredDrawBytes&&owners==16);
 assert(Gen5QueuedDrawCreditFits(p,0,0)&&!Gen5QueuedDrawCreditFits(p,1,0)&&!Gen5QueuedDrawCreditFits(p,0,0,1));
 enqueue(p,202,1);auto refused=NativeProof::Prepare();
 assert(!TakeGen5QueuedDrawCohort(p,refused,H<VkCommandBuffer>(18),no_outputs));
 assert(p.deferred_draws.size()==1&&p.deferred_draw_bytes==1&&owners==17);refused.resolution.Reject();
 assert(DrainGen5QueuedDrawCohorts(p)&&!p.queued_draw_count&&!p.queued_draw_bytes&&owners==1);
 assert(p.deferred_draws.size()==1&&p.deferred_draw_bytes==1);ClearGen5DeferredDrawsAfterRetirement(p);assert(!owners);
}
''')

    def test_refused_gate_restores_original_unexecuted_suffix_and_prefix_ledger_without_retiring_or_losing_draws(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;enqueue(p,200);accept(p);enqueue(p,201,128);
 auto prepared=NativeProof::Prepare(1);auto*c=TakeGen5QueuedDrawCohort(p,prepared,H<VkCommandBuffer>(19),no_outputs);assert(c);
 assert(RestoreGen5QueuedDrawCohort(p,*c));
 assert(p.deferred_draws.size()==2&&p.deferred_draw_bytes==192&&p.early_draw_submission.AcceptedPrefix()==1);
 assert(p.deferred_draws[0].submitted&&!p.deferred_draws[1].submitted&&inflight&&!retired&&owners==2);
 assert(!p.queued_draw_count&&!p.queued_draw_bytes&&!prepared.native->waits&&!prepared.native->closes);
 prepared.resolution.Reject();
 drain_results={VK_SUCCESS};drain_index=0;
 ClearGen5DeferredDrawsAfterRetirement(p);assert(!owners&&!inflight&&drain_index==1);
}
''')

    def test_unproved_wait_and_drain_keep_every_owner_then_later_real_drain_cleans_without_promotion(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;enqueue(p,200);accept(p);auto prepared=NativeProof::Prepare(1);
 auto output=std::make_shared<int>(23);std::weak_ptr<int>weak=output;auto pins=no_outputs;pins[0]=output;output.reset();
 auto*c=TakeGen5QueuedDrawCohort(p,prepared,H<VkCommandBuffer>(19),pins);assert(c);pins={};
 prepared.native->fail_wait=prepared.native->fail_close=true;auto producer=prepared.resolution.Producer();prepared.resolution.Accept();
 assert(!ReapGen5QueuedDrawCohort(p,*c,true)&&c->occupied&&owners==1&&inflight&&!weak.expired());
 assert(p.queued_draw_count==1&&p.queued_draw_bytes==64&&!producer->CanReleaseResources());
 prepared.native->fail_close=false;
 assert(ReapGen5QueuedDrawCohort(p,*c,true)&&!owners&&weak.expired()&&!p.queued_draw_count);
 assert(producer->CurrentStatus()==Gen5QueuedProducer::Status::Failed&&!producer->AwaitRetirement());
 assert(!cache_returns); // Later safe cleanup cannot manufacture an earlier successful producer.
}
''')

    def test_wrong_device_generation_or_prefix_refuses_without_detaching_current_resources(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;enqueue(p,200);accept(p);
 {auto wrong=NativeProof::Prepare(1);wrong.native->device=H<VkDevice>(9);
  assert(!TakeGen5QueuedDrawCohort(p,wrong,H<VkCommandBuffer>(19),no_outputs));
  assert(p.deferred_draws.size()==1&&!p.queued_draw_count);}
 {auto wrong=NativeProof::Prepare(1);wrong.native->queue=H<VkQueue>(9);
  assert(!TakeGen5QueuedDrawCohort(p,wrong,H<VkCommandBuffer>(19),no_outputs));
  assert(p.deferred_draws.size()==1&&!p.queued_draw_count);}
 {auto wrong=NativeProof::Prepare(0);assert(!TakeGen5QueuedDrawCohort(p,wrong,H<VkCommandBuffer>(19),no_outputs));
  assert(p.deferred_draws.size()==1&&p.early_draw_submission.AcceptedPrefix()==1&&!p.queued_draw_count);}
 auto prepared=NativeProof::Prepare(1);auto*c=TakeGen5QueuedDrawCohort(p,prepared,H<VkCommandBuffer>(19),no_outputs);assert(c);
 prepared.resolution.Accept();auto generation=p.graphics_pipeline_device_generation;
 ++p.graphics_pipeline_device_generation;assert(!ReapGen5QueuedDrawCohort(p,*c,true)&&owners==1&&inflight);
 p.graphics_pipeline_device_generation=generation;assert(ReapGen5QueuedDrawCohort(p,*c,true)&&!owners);
}
''')

    def test_rejected_tail_and_device_loss_never_adopt_sampled_content_or_lose_credits(self):
        self.execute(self.fixture()+r'''
int main(){for(bool lost:{false,true}){Presenter p;enqueue(p,200);accept(p);
 auto prepared=NativeProof::Prepare(1);auto*c=TakeGen5QueuedDrawCohort(p,prepared,H<VkCommandBuffer>(19),no_outputs);assert(c);
 if(lost){prepared.native->lost=true;prepared.resolution.Accept();}else prepared.resolution.Reject();
 assert(DrainGen5QueuedDrawCohorts(p)&&!p.queued_draw_count&&!p.queued_draw_bytes&&!owners&&!inflight);
 assert(p.permanently_failed==lost);assert(!cache_returns);
 // The extracted fixture has an explicit-default scratch constructor; unlike
 // production's initialized members it is not brace-aggregate constructible.
 // Exercise the same restart move assignment with a normally constructed tail.
 Presenter fresh;p=std::move(fresh);
 }
}
''')


if __name__=='__main__':unittest.main()

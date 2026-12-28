"""Real independent GPU publication on original image-credit pressure."""
import unittest
from tests import test_ps5_cpu_read_residency_execution as residency
from tests import test_ps5_image_lookup_pressure_execution as cache
from tests import test_ps5_queued_output_execution as queued
from tests import test_exact_snapshot_retry_execution as extract


class ImageCreditRelief(unittest.TestCase):
    execute=residency.CpuReadResidency.execute

    def test_original_wait_publication_trim_and_version_survive_image_pressure(self):
        self.execute(residency.CpuReadResidency().fixture()+r'''
int main(){State s;auto work=s.Create(0x42);using R=Coordinator::ImagePressureResult;
 std::atomic<bool>done{};R result=R::Failed;
 std::thread renderer([&]{result=s.coordinator.PublishOldestRetainedForImagePressure();done=true;});
 until([&]{return work.waiter->entered.load();});
 assert(!done&&!s.reads&&!s.writes&&!work.readback->downloads);
 work.waiter->release=true;renderer.join();
 assert(done&&result==R::Published&&work.readback->downloads==1&&s.reads==1&&s.writes==1);
 s.Verify(0x42);assert(s.coordinator.IsGpuVersionCurrent(work.ticket));
 assert(work.ticket.gate->State()==Phase::CpuReadable&&s.coordinator.OwnedBytes()<4096);
 assert(s.coordinator.ImagePressurePublications()==1);
 assert(s.coordinator.PublishOldestRetainedForImagePressure()==R::NoWork);
 assert(s.coordinator.HandleCpuFault(A+2,false)&&s.writes==1);
 assert(s.coordinator.HandleCpuFault(A+4,true));s.memory[4]=0x92;
 s.Close();assert(s.memory[4]==0x92&&s.writes==1);
}
''')

    def test_superseded_unobserved_output_is_not_published_for_credit_relief(self):
        self.execute(residency.CpuReadResidency().fixture()+r'''
int main(){State s;auto old=s.Create(0x31);auto latest=s.Create(0x74);
 assert(!s.coordinator.IsGpuVersionCurrent(old.ticket));latest.waiter->release=true;
 assert(s.coordinator.PublishOldestRetainedForImagePressure()==Coordinator::ImagePressureResult::Published);
 assert(!old.waiter->waits&&!old.readback->downloads);
 assert(latest.waiter->waits==1&&latest.readback->downloads==1&&s.writes==1);s.Verify(0x74);
 old.waiter->release=true;s.Close();
}
''')

    def test_actual_retirement_failure_is_terminal_not_free_credit_or_cpu_access(self):
        self.execute(residency.CpuReadResidency().fixture()+r'''
int main(){State s;auto work=s.Create(0x42);work.waiter->result=Q::Retirement::DeviceLost;
 std::atomic<bool>done{};auto result=Coordinator::ImagePressureResult::NoWork;
 std::thread renderer([&]{result=s.coordinator.PublishOldestRetainedForImagePressure();done=true;});
 until([&]{return work.waiter->entered.load();});assert(!done&&!s.writes);
 work.waiter->release=true;renderer.join();
 assert(done&&result==Coordinator::ImagePressureResult::Failed&&!s.reads&&!s.writes&&!work.readback->downloads);
 assert(work.ticket.gate->State()==Phase::Failed&&!s.coordinator.ImagePressurePublications());
 assert(!s.coordinator.StopAfterGuestQuiescence());assert(s.coordinator.AbandonAfterGuestQuiescence());
}
''')

    def test_default_off_does_not_request_or_wait_for_any_output(self):
        cpp=residency.CpuReadResidency().fixture().replace('ConfigureCpuReadResidency(true)','ConfigureCpuReadResidency(false)')
        self.execute(cpp+r'''
int main(){State s;auto w=s.Create(0x35);
 assert(s.coordinator.PublishOldestRetainedForImagePressure()==Coordinator::ImagePressureResult::NoWork);
 assert(!w.waiter->waits&&!s.reads&&!s.writes&&!w.readback->downloads);
 w.waiter->release=true;s.Close();s.Verify(0x35);
}
''')

    def test_callback_is_bounded_and_does_not_make_real_native_pins_evictable(self):
        cache.ImageLookupPressure.execute(self,cache.ImageLookupPressure().fixture()+r'''
int main(){auto state=std::make_shared<State>();std::mutex queue;Retired retired;Cache colors,depth;
 auto p=Native::Prepare(Api{state},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 constexpr auto half=Retired::MaxBytes/2;
 auto owner=colors.Reserve(retired,3,17,half,Deleter{state},p);assert(owner);
 Resource image{77};owner->TransferCommitted(image,ticket);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);colors.PublishAccepted(owner);
 auto pin=colors.Find(3,17,[](auto){return true;});owner.reset();unsigned requests{};
 assert(!Gen5EnsureImageLookupCredits(retired,colors,depth,half,[&]()noexcept{++requests;return true;}));
 assert(requests==256&&!images_destroyed&&!state->polls&&retired.LiveBytes()>half);
 // A real original native retirement plus release of the explicit test pin
 // permits the SAME lookup/credit logic; no fake fence or budget increase.
 assert(pin->Producer()->AwaitRetirement());pin.reset();
 assert(Gen5EnsureImageLookupCredits(retired,colors,depth,half));
 assert(images_destroyed==1&&!retired.LiveBytes()&&retired.BudgetLimit()==Retired::MaxBytes);
 p.native.reset();state->dead=true;
}
''')

    def test_actual_runtime_adapter_checks_context_shutdown_and_known_callbacks(self):
        cpp=queued.QueuedOutput().runtime_fixture()
        runtime=(queued.BASE/'runtime_api.cpp').read_text()
        header=(queued.BASE/'vulkan_presenter.h').read_text()
        enum=extract.block(header,'enum class Gen5ImageCreditReliefResult')+';'
        types='namespace Lsx4::Ps5Desktop{'+enum+'''using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
using VulkanGen5RelieveImageCreditPressure=Gen5ImageCreditReliefResult(*)(void*);}\n'''
        method=extract.block(runtime,'    static Lsx4::Ps5Desktop::Gen5ImageCreditReliefResult RelieveImageCreditPressure(')


        identities='''static bool Read(void*,uint64_t,void*,size_t){assert(false);return false;}
static bool Write(void*,uint64_t,const void*,size_t){assert(false);return false;}\n'''
        cpp=cpp.replace('class GpuGuestMemoryContext{public:',types+'class GpuGuestMemoryContext{public:\n'+identities+method,1)
        resolver=extract.block(runtime,'VulkanGen5RelieveImageCreditPressure ResolveVulkanGen5RelieveImageCreditPressure(')
        cpp+='\nnamespace Lsx4::Ps5Desktop{'+resolver+'}\n'
        self.execute(cpp+r'''
int main(){Model model;start(model);GpuGuestMemoryContext context;using R=Gen5ImageCreditReliefResult;
 assert(context.RelieveImageCreditPressure(nullptr)==R::NoWork);
 g_ps5_outputs_admit=false;assert(context.RelieveImageCreditPressure(&context)==R::NoWork);g_ps5_outputs_admit=true;
 g_runtime.shutdown_requested=true;assert(context.RelieveImageCreditPressure(&context)==R::NoWork);g_runtime.shutdown_requested=false;
 assert(ResolveVulkanGen5RelieveImageCreditPressure(&GpuGuestMemoryContext::Read,&GpuGuestMemoryContext::Write));
 auto other=+[](void*,uint64_t,void*,size_t){return false;};
 assert(!ResolveVulkanGen5RelieveImageCreditPressure(other,&GpuGuestMemoryContext::Write));
 assert(context.RelieveImageCreditPressure(&context)==R::NoWork);
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')


if __name__=='__main__':unittest.main()

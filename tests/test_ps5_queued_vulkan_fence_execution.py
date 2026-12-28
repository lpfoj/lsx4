"""Actual captured Vulkan-PFN adapter; explicit native submit/wait/error outcomes.

NOT renderer/cohort-registry integration, live GPU acceptance or FPS proof.
"""
from pathlib import Path
import unittest
from tests import test_ps5_pending_retile_wiring_execution as support

ROOT = Path(__file__).resolve().parents[1]


class QueuedVulkanFence(unittest.TestCase):
    execute = support.PendingRetileWiring.execute

    def fixture(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (
            ROOT / 'src/executor/ps5_desktop/gen5_queued_vulkan_fence.h').as_posix() + '"\n' + r'''
#include <cassert>
#include <atomic>
#include <thread>
#include <chrono>
#include <array>
using namespace Lsx4::Ps5Desktop;
template<class T>T H(uintptr_t value){return (T)value;}
struct State {
 std::atomic<unsigned> live{},submits{},waits{},idles{},destroyed{},active{},polls{};
 std::atomic<bool> accepted{},prefix{},entered{},release{true},dead{};
 VkResult create=VK_SUCCESS,submit=VK_SUCCESS,wait=VK_SUCCESS,idle=VK_SUCCESS;
 VkResult poll=VK_NOT_READY;
 unsigned timeouts{};std::atomic<unsigned>last_count{};
};
struct Api {
 std::shared_ptr<State>s;
 VkResult vkCreateFence(VkDevice,const VkFenceCreateInfo*p,const void*,VkFence*out){
  assert(!s->dead&&!p->flags);*out=H<VkFence>(991);
  if(s->create==VK_SUCCESS)++s->live;return s->create;}
 VkResult vkQueueSubmit(VkQueue,unsigned count,const VkSubmitInfo*p,VkFence fence){
  assert(!s->dead&&count==1&&fence==H<VkFence>(991));assert(s->active.fetch_add(1)==0);
  ++s->submits;s->last_count=p->commandBufferCount;
  s->accepted=s->submit==VK_SUCCESS;if(s->submit==VK_ERROR_DEVICE_LOST)s->prefix=false;
  assert(s->active.fetch_sub(1)==1);return s->submit;}
 VkResult vkWaitForFences(VkDevice,unsigned count,const VkFence*p,VkBool32 all,uint64_t timeout){
  assert(!s->dead&&s->accepted&&count==1&&*p==H<VkFence>(991)&&all&&timeout);++s->waits;s->entered=true;
  auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
  while(!s->release){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
  if(s->timeouts){--s->timeouts;return VK_TIMEOUT;}
  if(s->wait==VK_SUCCESS||s->wait==VK_ERROR_DEVICE_LOST){s->accepted=false;s->prefix=false;}
  return s->wait;}
 VkResult vkQueueWaitIdle(VkQueue){assert(!s->dead&&s->active.fetch_add(1)==0);++s->idles;
  if(s->idle==VK_SUCCESS||s->idle==VK_ERROR_DEVICE_LOST){s->accepted=false;s->prefix=false;}
  assert(s->active.fetch_sub(1)==1);return s->idle;}
 VkResult vkGetFenceStatus(VkDevice,VkFence fence){
  assert(!s->dead&&s->accepted&&fence==H<VkFence>(991));++s->polls;
  if(s->poll==VK_SUCCESS||s->poll==VK_ERROR_DEVICE_LOST){s->accepted=false;s->prefix=false;}
  return s->poll;}
 void vkDestroyFence(VkDevice,VkFence fence,const void*){
  assert(!s->dead&&!s->accepted&&!s->prefix&&fence==H<VkFence>(991));--s->live;++s->destroyed;}
};
using Native=Gen5QueuedVulkanFence<Api>;
using Q=Gen5QueuedProducer;
std::array<VkCommandBuffer,2>commands{H<VkCommandBuffer>(11),H<VkCommandBuffer>(12)};
template<class P>void until(P predicate){
 auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!predicate()){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
}
'''

    def test_actual_submit_acceptance_does_not_wait_and_cpu_observer_shares_actual_fence(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();s->release=false;s->timeouts=2;std::mutex queue;
 auto prepared=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(prepared&&s->live==1);
 auto producer=prepared.resolution.Producer();std::atomic<bool>done{};
 std::thread observer([&]{assert(producer->AwaitRetirement());done=true;});
 assert(prepared.native->Submit(prepared.resolution,commands)==VK_SUCCESS);
 until([&]{return s->entered.load();});assert(!done&&s->submits==1&&s->waits==1&&s->accepted&&s->live==1);
 assert(!producer->CanReleaseResources());s->release=true;observer.join();
 assert(done&&producer->CanReleaseResources()&&s->waits==3&&!s->live&&s->destroyed==1&&!s->idles);
 auto results=prepared.native->NativeResults();assert(results.submit==VK_SUCCESS&&results.wait==VK_SUCCESS&&results.drain==VK_NOT_READY);
 assert(prepared.native->CloseAfterRetirement());s->dead=true;
 prepared.native.reset();producer.reset();assert(!s->live&&s->destroyed==1); // No PFN after device close.
}
''')

    def test_standalone_publication_command_waits_for_its_actual_private_fence(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->release=false;std::mutex queue;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto producer=p.resolution.Producer();
 const std::array<VkCommandBuffer,1>publication{H<VkCommandBuffer>(19)};
 assert(p.native->Submit(p.resolution,publication)==VK_SUCCESS&&s->last_count==1);
 std::atomic<bool>done{};std::thread cpu([&]{assert(producer->AwaitRetirement());done=true;});
 until([&]{return s->entered.load();});assert(!done&&s->accepted&&s->live&&s->waits==1&&!s->idles);
 s->release=true;cpu.join();assert(done&&!s->live&&s->destroyed==1&&producer->CanReleaseResources());
 assert(p.native->CloseAfterRetirement());s->dead=true;
}
''')

    def test_failed_publication_later_device_cleanup_uses_actual_native_drain_without_rewriting_status(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->wait=s->idle=VK_ERROR_OUT_OF_HOST_MEMORY;std::mutex queue;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto producer=p.resolution.Producer();
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 assert(!producer->AwaitRetirement()&&s->waits==1&&s->idles==1&&s->accepted&&s->live);
 assert(!producer->RetireForDeviceCleanup()&&s->idles==2&&s->live);
 s->idle=VK_SUCCESS;assert(producer->RetireForDeviceCleanup()&&s->idles==3&&!s->accepted&&!s->live);
 assert(producer->CurrentStatus()==Q::Status::Failed&&!producer->AwaitRetirement());
 producer.reset();p.native.reset();s->dead=true;
}
''')

    def test_actual_rejected_final_never_claims_retirement_of_accepted_prefix(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned prefix:{0u,4u}){auto s=std::make_shared<State>();s->submit=VK_ERROR_OUT_OF_HOST_MEMORY;
 std::mutex queue;auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),prefix);assert(p);
 s->prefix=prefix!=0;auto producer=p.resolution.Producer();
 assert(p.native->Submit(p.resolution,commands)==VK_ERROR_OUT_OF_HOST_MEMORY);
 if(prefix)assert(!producer->CanReleaseResources()&&s->prefix&&s->live);
 assert(!producer->AwaitRetirement()&&producer->CanReleaseResources());
 assert(!s->waits&&s->idles==unsigned(prefix!=0));assert(p.native->CloseAfterRetirement());
 assert(!s->live&&!s->prefix&&s->submits==1);
 }
}
''')

    def test_actual_native_wait_failure_drains_but_never_promotes_output(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();s->wait=VK_ERROR_OUT_OF_HOST_MEMORY;std::mutex queue;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto producer=p.resolution.Producer();
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 assert(!producer->AwaitRetirement()&&producer->CanReleaseResources());
 assert(producer->CurrentStatus()==Q::Status::FailedRetired&&!s->live&&s->idles==1);
 auto results=p.native->NativeResults();assert(results.wait==VK_ERROR_OUT_OF_HOST_MEMORY&&results.drain==VK_SUCCESS);
 assert(p.native->CloseAfterRetirement());assert(!producer->AwaitRetirement());
}
''')

    def test_failed_wait_and_drain_retain_fence_until_later_real_close(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();s->wait=s->idle=VK_ERROR_OUT_OF_HOST_MEMORY;std::mutex queue;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto producer=p.resolution.Producer();
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 assert(!producer->AwaitRetirement()&&!producer->CanReleaseResources());
 assert(s->accepted&&s->live&&!s->destroyed);assert(!p.native->CloseAfterRetirement()&&s->live);
 s->idle=VK_SUCCESS;assert(p.native->CloseAfterRetirement()&&!s->live&&!s->accepted);
 assert(!producer->AwaitRetirement()); // Later safe teardown does not rewrite the failed publication verdict.
}
''')

    def test_device_loss_is_not_success_and_private_fence_is_closed_before_device(self):
        self.execute(self.fixture() + r'''
int main(){for(bool at_submit:{false,true}){auto s=std::make_shared<State>();std::mutex queue;
 if(at_submit)s->submit=VK_ERROR_DEVICE_LOST;else s->wait=VK_ERROR_DEVICE_LOST;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto producer=p.resolution.Producer();
 auto result=p.native->Submit(p.resolution,commands);assert(result==(at_submit?VK_ERROR_DEVICE_LOST:VK_SUCCESS));
 assert(!producer->AwaitRetirement()&&producer->CanReleaseResources());
 assert(producer->CurrentStatus()==Q::Status::DeviceLost);assert(p.native->CloseAfterRetirement());
 assert(!s->live&&s->destroyed==1);s->dead=true;p.native.reset();producer.reset();
 }
}
''')

    def test_empty_suffix_still_submits_real_fence_and_invalid_setup_never_submits(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;
 assert(!Native::Prepare(Api{s},queue,{},H<VkQueue>(2),0));
 assert(!Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),Gen5DeferredDrawLimit+1));
 s->create=VK_ERROR_OUT_OF_HOST_MEMORY;assert(!Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0));
 s->create=VK_ERROR_DEVICE_LOST;auto lost=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);
 assert(!lost&&lost.setup_result==VK_ERROR_DEVICE_LOST);
 assert(!s->live&&!s->destroyed&&!s->submits);s->create=VK_SUCCESS;
 {auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),3);s->prefix=true;
  auto producer=p.resolution.Producer();assert(p.native->Submit(p.resolution,{})==VK_SUCCESS);
  assert(s->submits==1&&s->last_count==0&&producer->AwaitRetirement()&&!s->live&&s->waits==1&&!s->idles);}
 {auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto producer=p.resolution.Producer();
  std::array<VkCommandBuffer,2>duplicates{commands[0],commands[0]};
  assert(p.native->Submit(p.resolution,duplicates)==VK_ERROR_INITIALIZATION_FAILED);
  assert(!producer->AwaitRetirement()&&producer->CanReleaseResources());assert(p.native->CloseAfterRetirement());}
 assert(s->submits==1&&!s->live);
}
''')

    def test_unobserved_last_owner_really_drains_instead_of_refcount_early_free(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;
 {auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);
  assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);assert(s->accepted&&s->live);}
 assert(!s->live&&!s->accepted&&s->idles==1&&!s->waits&&s->destroyed==1);
 {auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),2);s->prefix=true;}
 assert(!s->prefix&&!s->live&&s->idles==2&&s->destroyed==2); // RAII preparation rejection also drains prefix.
}
''')


if __name__ == '__main__':
    unittest.main()

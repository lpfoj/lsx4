"""Production queued image owners + ORIGINAL retired cache + actual PFN adapter.

No telephone run or throughput claim. Model PFNs assert no destruction while
accepted work still reads the image, and no call after device teardown.
"""
from pathlib import Path
import unittest
from tests import test_ps5_queued_vulkan_fence_execution as native
from tests import test_exact_snapshot_retry_execution as extract

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'src/executor/ps5_desktop'


class QueuedImages(unittest.TestCase):
    execute = native.QueuedVulkanFence.execute

    def fixture(self):
        return native.QueuedVulkanFence().fixture() + '\n'.join(
            '#include "' + (BASE / name).as_posix() + '"' for name in (
                'gen5_protected_sampled_cache.h', 'gen5_queued_image_cache.h')) + r'''
struct Resource {unsigned image{};};
unsigned images_destroyed{};
struct Deleter {
 std::shared_ptr<State>s;
 void operator()(Resource&r)const noexcept{
  assert(!s->dead&&!s->accepted&&!s->prefix&&r.image);++images_destroyed;r={};
 }
};
using Retired=Gen5ProtectedSampledCache<unsigned,Resource,Deleter>;
using Cache=Gen5QueuedImageCache<unsigned,Resource,Deleter,Retired,Native,1>;
Gen5ProtectedOutputTicket ticket{H<const void*>(44),9,4096,4096,7};
'''

    def test_accepted_image_is_distinct_from_retired_cache_and_last_consumer_keeps_exact_resource(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache queued;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 auto producer=p.resolution.Producer();auto owner=queued.Reserve(retired,3,17,1024,Deleter{s},p);assert(owner);
 Resource resource{77};owner->TransferCommitted(resource,ticket);assert(!resource.image);
 queued.PublishAccepted(owner);assert(!queued.Find(3,17,[](auto){return true;}));
 assert(!owner->PromoteRetired(retired)&&!retired.Find(3,17,[](auto){return true;}));
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);queued.PublishAccepted(owner);
 auto pin=queued.Find(3,17,[](const auto&t){return t.version==9;});assert(pin&&pin->ResourceValue().image==77);
 assert(!s->waits&&!images_destroyed&&!retired.Find(3,17,[](auto){return true;}));
 assert(!queued.Find(3,18,[](auto){return true;}));assert(producer->AwaitRetirement());
 queued.PromoteRetired(retired);auto old=retired.Find(3,17,[](auto){return true;});assert(old);
 queued.ClearLookup();retired.ClearLookup();old.reset();owner.reset();assert(!images_destroyed);
 assert(pin->ResourceValue().image==77);pin.reset();assert(images_destroyed==1&&s->waits==1&&!s->live);
 producer.reset();p.native.reset();s->dead=true;
}
''')

    def test_original_shared_budget_counts_old_queued_and_evicted_but_pinned_images(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache queued;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 constexpr auto half=Retired::MaxBytes/2;
 auto old=retired.Reserve(1,17,half,Deleter{s});assert(old);Resource r{1};retired.Adopt(std::move(old),r,ticket);
 assert(!queued.Reserve(retired,2,17,half,Deleter{s},p)); // Same budget, including owner metadata.
 retired.ClearLookup();assert(images_destroyed==1);
 auto owner=queued.Reserve(retired,2,17,half,Deleter{s},p);assert(owner);
 Resource q{2};owner->TransferCommitted(q,ticket);assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 queued.PublishAccepted(owner);auto consumer=queued.Find(2,17,[](auto){return true;});assert(consumer);
 queued.ClearLookup();owner.reset();assert(images_destroyed==1);
 assert(!retired.Reserve(3,17,half,Deleter{s})); // Eviction is not retirement or a returned credit.
 consumer.reset();assert(images_destroyed==2&&s->waits==1);
 auto available=retired.Reserve(3,17,half,Deleter{s});assert(available);available.reset();
 p.native.reset();s->dead=true;
}
''')

    def test_rejected_prefix_is_drained_before_image_free_and_never_promoted(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();s->prefix=true;s->submit=VK_ERROR_OUT_OF_HOST_MEMORY;
 std::mutex queue;Retired retired;Cache queued;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),2);auto producer=p.resolution.Producer();
 auto owner=queued.Reserve(retired,3,17,1024,Deleter{s},p);assert(owner);
 Resource r{77};owner->TransferCommitted(r,ticket);
 assert(p.native->Submit(p.resolution,commands)==VK_ERROR_OUT_OF_HOST_MEMORY);
 queued.PublishAccepted(owner);assert(!queued.Find(3,17,[](auto){return true;}));
 assert(!owner->PromoteRetired(retired)&&s->prefix&&!images_destroyed);
 owner.reset();assert(!s->prefix&&s->idles==1&&images_destroyed==1&&!s->live);
 assert(producer->CurrentStatus()==Q::Status::RejectedPrefixRetired&&!producer->AwaitRetirement());
 assert(!retired.Find(3,17,[](auto){return true;}));producer.reset();p.native.reset();s->dead=true;
}
''')

    def test_failed_wait_and_later_safe_close_do_not_manufacture_retired_content(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();s->wait=s->idle=VK_ERROR_OUT_OF_HOST_MEMORY;
 std::mutex queue;Retired retired;Cache queued;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto producer=p.resolution.Producer();
 auto owner=queued.Reserve(retired,3,17,1024,Deleter{s},p);assert(owner);Resource r{77};owner->TransferCommitted(r,ticket);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);queued.PublishAccepted(owner);
 auto consumer=queued.Find(3,17,[](auto){return true;});assert(consumer);
 assert(!producer->AwaitRetirement()&&s->accepted&&!producer->CanReleaseResources());
 assert(!owner->PromoteRetired(retired)&&!retired.Find(3,17,[](auto){return true;}));
 assert(!queued.Find(3,17,[](auto){return true;}));assert(!images_destroyed);
 s->idle=VK_SUCCESS;consumer.reset();owner.reset();assert(images_destroyed==1&&!s->accepted&&!s->live);
 assert(producer->CurrentStatus()==Q::Status::Failed&&!producer->AwaitRetirement());
 assert(!retired.Find(3,17,[](auto){return true;}));producer.reset();p.native.reset();s->dead=true;
}
''')

    def test_changed_ticket_is_checked_for_every_consumer_without_cpu_download(self):
        self.execute(self.fixture() + r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache queued;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);
 auto owner=queued.Reserve(retired,3,17,1024,Deleter{s},p);Resource r{77};owner->TransferCommitted(r,ticket);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);queued.PublishAccepted(owner);
 unsigned validations{};auto check=[&](auto){++validations;return validations==1;};
 auto first=queued.Find(3,17,check);assert(first&&validations==1&&!s->waits);
 assert(!queued.Find(3,17,check)&&validations==2&&!s->waits&&!images_destroyed);
 owner.reset();assert(!images_destroyed);first.reset();assert(images_destroyed==1&&s->waits==1);
 p.native.reset();s->dead=true;
}
''')

    def test_initial_snapshot_uses_actual_capture_or_original_complete_checked_fallback(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        method=extract.block(source,'bool ReadGen5InitialColorSnapshot(')
        self.execute('#include <span>\n#include <cstdint>\n#include <cassert>\n'+r'''
struct Gen5PrivateOutputMappings {struct ProducerReceipt{unsigned cookie{};};};
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
using Capture=bool(*)(void*,uint64_t,std::span<uint8_t>,Gen5PrivateOutputMappings::ProducerReceipt&);
unsigned reads{},captures{};bool available=true,admit=true,old_ok=true;
bool capture(void*,uint64_t,std::span<uint8_t> out,Gen5PrivateOutputMappings::ProducerReceipt&r){
 ++captures;r.cookie=77;for(auto&v:out)v=0x71;return admit;}
Capture ResolveVulkanGen5CapturePrivateProducer(VulkanGen5ReadBytes,VulkanGen5WriteBytes){return available?capture:nullptr;}
bool read(void*,uint64_t,void*out,size_t bytes){++reads;for(size_t i=0;i<bytes;++i)static_cast<uint8_t*>(out)[i]=0x39;return old_ok;}
''' + method + r'''
int main(){uint8_t bytes[4096]{};Gen5PrivateOutputMappings::ProducerReceipt receipt{99};
 assert(ReadGen5InitialColorSnapshot(true,read,nullptr,nullptr,4096,bytes,receipt));
 assert(captures==1&&!reads&&receipt.cookie==77);for(auto v:bytes)assert(v==0x71);
 admit=false;assert(ReadGen5InitialColorSnapshot(true,read,nullptr,nullptr,4096,bytes,receipt));
 assert(captures==2&&reads==1&&!receipt.cookie);for(auto v:bytes)assert(v==0x39);
 available=false;receipt.cookie=99;assert(ReadGen5InitialColorSnapshot(true,read,nullptr,nullptr,4096,bytes,receipt));
 assert(captures==2&&reads==2&&!receipt.cookie);
 old_ok=false;assert(!ReadGen5InitialColorSnapshot(false,read,nullptr,nullptr,4096,bytes,receipt));
 assert(captures==2&&reads==3&&!receipt.cookie);
 assert(!ReadGen5InitialColorSnapshot(false,nullptr,nullptr,nullptr,4096,bytes,receipt));
}
''')

    def test_actual_queued_sampler_records_write_to_shader_dependency_without_changing_layout_or_format(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        method=extract.block(source,'bool RecordGen5QueuedSampledDependency(')
        self.execute('#include <vulkan/vulkan.h>\n#include <cstdint>\n#include <cassert>\n'+r'''
unsigned barriers{};
template<class T>T H(uintptr_t value){return (T)value;}
void ImageBarrier(VkCommandBuffer command,VkImage image,VkImageLayout old_layout,VkImageLayout new_layout,
 VkAccessFlags source,VkAccessFlags target,VkPipelineStageFlags before,VkPipelineStageFlags after,unsigned layers,unsigned aspect){
 ++barriers;assert(command==H<VkCommandBuffer>(11)&&image==H<VkImage>(77));
 assert(old_layout==VK_IMAGE_LAYOUT_GENERAL&&new_layout==VK_IMAGE_LAYOUT_GENERAL);
 assert(source==VK_ACCESS_MEMORY_WRITE_BIT&&target==VK_ACCESS_SHADER_READ_BIT);
 assert(before==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT&&after==VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT);
 assert(layers==1&&aspect==VK_IMAGE_ASPECT_COLOR_BIT);
}
''' + method + r'''
int main(){assert(RecordGen5QueuedSampledDependency(H<VkCommandBuffer>(11),H<VkImage>(77),1,VK_IMAGE_ASPECT_COLOR_BIT));
 assert(barriers==1);
 assert(!RecordGen5QueuedSampledDependency({},H<VkImage>(77),1,VK_IMAGE_ASPECT_COLOR_BIT));
 assert(!RecordGen5QueuedSampledDependency(H<VkCommandBuffer>(11),{},1,VK_IMAGE_ASPECT_COLOR_BIT));
 assert(!RecordGen5QueuedSampledDependency(H<VkCommandBuffer>(11),H<VkImage>(77),0,VK_IMAGE_ASPECT_COLOR_BIT));
 assert(!RecordGen5QueuedSampledDependency(H<VkCommandBuffer>(11),H<VkImage>(77),1,0));assert(barriers==1);
}
''')


if __name__ == '__main__': unittest.main()

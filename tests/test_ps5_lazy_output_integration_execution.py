"""Execute real lazy preparation/completion and original publisher together."""
from pathlib import Path
import unittest
from tests import test_ps5_joint_publication_wiring_execution as joint
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'

class LazyOutputIntegration(unittest.TestCase):
    execute=joint.JointPublicationWiring.execute

    def test_actual_queue_gate_serializes_and_device_freeze_precedes_resource_destruction(self):
        src=SOURCE.read_text()
        body=support.block(src,'auto Gen5QueueCall(')
        self.execute(r'''
#include <mutex>
#include <atomic>
#include <thread>
#include <cassert>
std::mutex g_gen5_queue_mutex;
template<class F,class...Args>
'''+body+r'''
int main(){std::atomic<unsigned>active{},calls{};
 auto driver=[&](unsigned n){assert(active.fetch_add(1)==0);std::this_thread::yield();
  assert(active.fetch_sub(1)==1);++calls;return n+1;};
 auto work=[&]{for(unsigned n=0;n<10000;++n)assert(Gen5QueueCall(driver,n)==n+1);};
 std::thread a(work),b(work);a.join();b.join();assert(calls==20000&&!active);
}
''')
        for name in ('vkQueueSubmit','vkQueuePresentKHR','vkQueueWaitIdle','vkDeviceWaitIdle'):
            self.assertIn('#define '+name+'(...) Gen5QueueCall(g_driver_dispatch.'+name+', __VA_ARGS__)',src)
        destroy=support.block(src,'void DestroyPresenter(Presenter& presenter) {')
        freeze=destroy.index('source->FreezeForDeviceClose()')
        self.assertLess(freeze,destroy.index('WaitForPresenterDeviceRetirement'))
        self.assertLess(freeze,destroy.index('protected_sampled_images.ClearLookup'))
        self.assertLess(freeze,destroy.index('vkDestroyDevice'))

    def test_actual_publisher_omits_copy_uses_retirement_and_downloads_refused_source(self):
        cpp=joint.JointPublicationWiring().publisher_fixture()
        cpp='#include "'+(ROOT/'src/executor/ps5_desktop/gen5_deferred_output_job.h').as_posix()+'"\n'+cpp

        cpp='#define LSX4_PS5_DESKTOP_PATH 1\n'+cpp
        prelude=r'''
unsigned lazy_reads{},lazy_creates{};std::mutex g_gen5_queue_mutex;
struct Gen5IndependentReadback:Gen5DeferredOutputSource {
 struct Pool {
  struct Statistics {uint64_t requests{},hits{},admissions{},refusals{};size_t owned{};};
  void Close(){} Statistics Stats(){return {};}
 };
 static inline std::atomic<uint64_t>borrowed_reads{},borrowed_bytes{};
 Gen5ProtectedGraphicsSampledPin pin;size_t bytes{};bool active{};
 size_t LinearBytes()const noexcept override{return bytes;}
 size_t OwnedBytes()const noexcept override{return bytes;}
 bool ActivateAfterRetirement(bool success){assert(success&&retired&&!inflight);active=true;return true;}
 bool ReadRetired(std::span<uint8_t>out)noexcept override{
  assert(active&&retired&&!inflight&&out.size()==linear_color.size());++lazy_reads;
  std::copy(linear_color.begin(),linear_color.end(),out.begin());return true;
 }
 template<class Api>static std::shared_ptr<Gen5IndependentReadback>PrepareForRetiredProducer(const Api&,
  std::mutex&,VkDevice,VkQueue,unsigned,const VkPhysicalDeviceMemoryProperties&,Gen5ProtectedGraphicsSampledPin pin,
  VkImage,unsigned,unsigned,size_t bytes,size_t budget,std::shared_ptr<Pool> = {}){
  if(bytes>budget)return {};
  auto source=std::make_shared<Gen5IndependentReadback>();source->pin=std::move(pin);source->bytes=bytes;++lazy_creates;return source;
 }
};
'''
        pos=cpp.index('struct Presenter {');cpp=cpp[:pos]+prelude+cpp[pos:]
        presenter=support.block(cpp,'struct Presenter {')
        cpp=cpp.replace(presenter,presenter[:-1]+r'''
 unsigned queue_family=0;VkPhysicalDeviceMemoryProperties memory_properties{};
 std::vector<std::weak_ptr<Gen5IndependentReadback>>independent_readbacks;
 std::shared_ptr<Gen5IndependentReadback::Pool>independent_readback_pool;
}''',1)
        start=cpp.index('struct Gen5PreparedLazyColor {')
        end=cpp.index('bool PublishGen5PendingColorsLocked(',start)
        src=SOURCE.read_text()
        cpp=cpp[:start]+r'''
using VulkanGen5DeferGpuOutput=Gen5DeferOutputResult(*)(void*,uint64_t,
 std::shared_ptr<const Gen5CanonicalImageUpdate>,std::shared_ptr<Gen5DeferredOutputSource>,Gen5ProtectedOutputTicket&);
std::shared_ptr<Gen5DeferredOutputSource>held_source;unsigned scenario{},gpu_defers{};
Gen5DeferOutputResult gpu_defer(void*,uint64_t address,std::shared_ptr<const Gen5CanonicalImageUpdate>plan,
 std::shared_ptr<Gen5DeferredOutputSource>source,Gen5ProtectedOutputTicket&ticket){
 assert(retired&&!inflight&&plan&&address==0x10000&&!lazy_reads);++gpu_defers;
 if(scenario==1)return Gen5DeferOutputResult::Fallback;
 if(scenario==2)return Gen5DeferOutputResult::Fatal;
 held_source=source;ticket={reinterpret_cast<void*>(1),1,address,plan->Geometry().guest_bytes,7};
 return Gen5DeferOutputResult::Protected;
}
VulkanGen5DeferGpuOutput ResolveVulkanGen5DeferGpuOutput(VulkanGen5ReadBytes r,VulkanGen5WriteBytes w){return r==read&&w==write?gpu_defer:nullptr;}
bool check_ticket(void*,const Gen5ProtectedOutputTicket&){return true;}
'''+support.block(src,'struct Gen5PreparedLazyColor {')+';\n'+support.block(src,'std::array<Gen5PreparedLazyColor,8> PrepareGen5LazyColors(')+'\n'+support.block(src,'Gen5DeferOutputResult CompleteGen5LazyColor(')+'\n'+cpp[end:]
        cpp=cpp.replace('address==1000','address==0x10000')

        needle='void vkCmdCopyImageToBuffer('
        block=support.block(cpp,needle)
        cpp=cpp.replace(block,'unsigned original_copies{};\n'+block.replace('{','{++original_copies;',1),1)
        self.execute(cpp+r'''
int main(){g_driver_dispatch.vkDestroyImageView=vkDestroyImageView;g_driver_dispatch.vkDestroyImage=vkDestroyImage;
 g_driver_dispatch.vkFreeMemory=vkFreeMemory;
 for(scenario=0;scenario<5;++scenario){
  Presenter p;p.protected_output=true;p.joint_publication_diagnostic=false;p.pending_retile_diagnostic=false;
  validate_hook=check_ticket;defer_hook=nullptr;canonical_hook=nullptr;
  mode=scenario==4?50:41;expected_owners=0;next_id=1;inflight=retired=false;
  submits=original_copies=lazy_reads=lazy_creates=gpu_defers=read_count=write_count=0;
  for(auto&op:ops)op.clear();for(auto&a:allocations)a.clear();
  g_pending_colors={};auto&pending=g_pending_colors;pending.active=pending.dirty=true;pending.device=p.device;
  pending.mask=1;pending.width=pending.height=128;
  auto&c=pending.slots[0];c.address=0x10000;c.image=H<VkImage>(100);c.memory=H<VkDeviceMemory>(100);
  c.view=H<VkImageView>(100);c.allocation_bytes=65536;c.tile=27;c.element_bytes=4;c.guest_size=c.linear_size=65536;
  auto&created=c.sampled_creation;created.admitted=true;created.generation=1;
  created.image={VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,nullptr,0,VK_IMAGE_TYPE_2D,VK_FORMAT_R8G8B8A8_UNORM,
   {128,128,1},1,1,VK_SAMPLE_COUNT_1_BIT,VK_IMAGE_TILING_OPTIMAL,
   VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT,
   VK_SHARING_MODE_EXCLUSIVE,0,nullptr,VK_IMAGE_LAYOUT_UNDEFINED};
  created.view={VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,nullptr,0,c.image,VK_IMAGE_VIEW_TYPE_2D,VK_FORMAT_R8G8B8A8_UNORM,
   {VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY},
   {VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1}};
  if(scenario==3)created.image.extent.width=127; // Pre-submit full metadata refusal.
  linear_color.assign(65536,0x39);fresh_color.assign(65536,0xa5);published_color.clear();
  Gen5PublishedColorSources sources;bool witness{};
  auto ok=PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness,true,&sources);
  if(scenario==0){
   assert(ok&&witness&&!original_copies&&!lazy_reads&&gpu_defers==1&&sources.protected_mask==1&&!c.image);
   assert(!read_count&&!write_count&&held_source);
   std::vector<uint8_t>later(65536);assert(held_source->ReadRetired(later)&&later==linear_color&&lazy_reads==1);
   held_source.reset();p.protected_sampled_images.ClearLookup();
  }else if(scenario==1||scenario==3){
   assert(ok&&witness&&!sources.protected_mask&&read_count==1&&write_count==1);
   assert(original_copies==unsigned(scenario==3)&&lazy_reads==unsigned(scenario==1));
   assert(lazy_creates==unsigned(scenario==1));
   auto expected=fresh_color;assert(TransformGen5GuestImage(false,linear_color,expected,27,128,128,4,true));
   assert(published_color==expected);
  }else{assert(!ok&&!witness&&!original_copies&&!lazy_reads&&!write_count&&c.image);}
  if(scenario==3){
   // Two otherwise eligible outputs share ONE remaining setup allowance.
   // Full budget refuses nothing; a one-source budget never allocates source2.
   created.image.extent.width=128;
   pending.slots[1]=c;pending.slots[1].address=0x20000;pending.mask=3;
   const auto before=lazy_creates;
   {auto none=PrepareGen5LazyColors(p,read,write,nullptr,&sources,65535);
    assert(!none[0]&&!none[1]&&lazy_creates==before);}
   {auto one=PrepareGen5LazyColors(p,read,write,nullptr,&sources,65536);
    assert(one[0]&&!one[1]&&lazy_creates==before+1);}
   {auto two=PrepareGen5LazyColors(p,read,write,nullptr,&sources,131072);
    assert(two[0]&&two[1]&&lazy_creates==before+3);}
  }
 }
}
''')

if __name__=='__main__':unittest.main()

"""Execute pending-allocation policy; this does not claim presenter wiring."""
from pathlib import Path
import unittest

from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_graphics_image_pool_execution as graphics


ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/gen5_pending_allocation_pool.h'
POOL = ROOT / 'src/executor/ps5_desktop/gen5_retired_resource_pool.h'
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'

VK_FIXTURE = r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <memory>
#include <vector>
using namespace Lsx4::Ps5Desktop;
using VkDevice=uint64_t;using VkImage=uint64_t;using VkDeviceMemory=uint64_t;
using VkImageView=uint64_t;using VkDeviceSize=uint64_t;using VkFormat=uint64_t;
constexpr unsigned VK_NULL_HANDLE=0,VK_FORMAT_UNDEFINED=0,VK_IMAGE_ASPECT_COLOR_BIT=1;
using Gen5ImageAllocationKey=std::array<uint64_t,16>;
using Gen5RetainedImageKey=std::array<uint64_t,24>;
struct AgcSampledMipZero {};
struct Gen5RetainedImage {VkImage image{};VkDeviceMemory memory{};VkImageView view{};VkDeviceSize allocation_bytes{};};
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
'''


class PendingAllocationPool(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_every_gate_noop_failure_and_counter_wrap(self):
        self.execute('#include "' + HEADER.as_posix() + '"\n' + r'''
#include <cassert>
#include <initializer_list>
#include <limits>
using namespace Lsx4::Ps5Desktop;
int main() {
 // Exhaustively test each independent proof/admission gate. Even one missing
 // fact must retain the old destruction path, not a partially populated pool.
 for (unsigned bits = 0; bits < (1u << 11u); ++bits) {
  const auto bit = [&](unsigned n) { return (bits & (1u << n)) != 0u; };
  Gen5PendingPoolReleaseProof proof{
   bit(0), bit(1), !bit(2), 41, 42, bit(3), bit(4)};
  Gen5PendingAllocationPoolAdmission admission{
   bit(5), bit(6), bit(7), bit(8), !bit(9), bit(10), 65536};
  assert(Gen5CanReturnPendingAllocation(proof, admission) ==
         (bits == (1u << 11u) - 1u));
 }
 Gen5PendingPoolReleaseProof proof{true,true,false,41,42,true,true};
 Gen5PendingAllocationPoolAdmission admission{true,true,true,true,false,true,65536};
 assert(Gen5PendingPoolPublicationCompleted(proof));
 assert(Gen5CanReturnPendingAllocation(proof,admission));
 for (auto after : {0ull,40ull,41ull,43ull,~0ull}) {
  auto changed=proof;changed.publishes_after=after;
  assert(!Gen5CanReturnPendingAllocation(changed,admission));
 }
 // A clean/stale publisher's early true must NEVER certify this release.
 for (unsigned mode=0;mode<3;++mode) {
  auto noop=proof;noop.publishes_after=noop.publishes_before;
  if(mode==0)noop.active_before=false;
  if(mode==1)noop.dirty_before=false;
  if(mode==2)noop.stale_before=true;
  assert(!Gen5PendingPoolPublicationCompleted(noop));
 }
 // GPU completion alone does not authorize a failed/partial guest publication.
 auto partial=proof;partial.publish_result=false;
 assert(!Gen5CanReturnPendingAllocation(partial,admission));
 partial=proof;partial.retirement_proven=false;
 assert(!Gen5CanReturnPendingAllocation(partial,admission));
 auto zero=admission;zero.allocation_bytes=0;
 assert(!Gen5CanReturnPendingAllocation(proof,zero));
 // The real uint64 publication counter may wrap after a successful increment.
 proof.publishes_before=std::numeric_limits<std::uint64_t>::max();
 proof.publishes_after=0;
 assert(Gen5CanReturnPendingAllocation(proof,admission));
 proof.publishes_after=1;
 assert(!Gen5CanReturnPendingAllocation(proof,admission));
}
''')

    def test_real_pool_exact_keys_exclusive_ownership_and_destroy_fallback(self):
        self.execute('#include "' + HEADER.as_posix() + '"\n#include "' +
                     POOL.as_posix() + '"\n' + r'''
#include <array>
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
using Key=std::array<std::uint64_t,16>;
struct Resource { unsigned image{},memory{},view{}; };
int main() {
 Gen5RetiredResourcePool<Key,Resource> pool(128,2);
 Key key{};for(unsigned i=0;i<key.size();++i)key[i]=i+1u;
 const Gen5PendingPoolReleaseProof completed{true,true,false,7,8,true,true};
 const Gen5PendingAllocationPoolAdmission admitted{true,true,true,true,false,true,64};
 std::vector<unsigned> destroyed;
 auto destroy=[&](Resource& resource) {
  assert(resource.image&&resource.memory&&resource.view);
  destroyed.push_back(resource.image);resource={};
 };
 // Same integration order required at the eventual call site: policy first,
 // ownership transfer only if Return succeeds, unchanged destruction otherwise.
 auto release=[&](Resource& resource,const auto& proof,const auto& admission) {
  if(Gen5CanReturnPendingAllocation(proof,admission) &&
     pool.Return(key,resource,admission.allocation_bytes,true,destroy))return true;
  destroy(resource);return false;
 };
 Resource color{1,101,201},depth{2,102,202};
 assert(release(color,completed,admitted)&&!color.image);
 assert(release(depth,completed,admitted)&&!depth.image);
 assert(pool.Count()==2&&pool.RetainedBytes()==128&&destroyed.empty());
 Resource out{};
 for(unsigned field=0;field<key.size();++field) {
  auto changed=key;changed[field]^=0x100u;
  assert(!pool.Take(changed,out)&&!out.image);
 }
 assert(pool.Take(key,out)&&out.image==2);
 assert(pool.Count()==1);destroy(out);
 assert(pool.Take(key,out)&&out.image==1);
 assert(!pool.Take(key,depth)); // No duplicated pending/adopted ownership.
 destroy(out);assert(pool.Count()==0);
 // Publication and retirement failures cannot seed the allocation pool.
 for(unsigned mode=0;mode<7;++mode) {
  auto proof=completed;auto admission=admitted;
  if(mode==0)proof.publish_result=false;
  if(mode==1)proof.retirement_proven=false;
  if(mode==2){proof.dirty_before=false;proof.publishes_after=7;}
  if(mode==3){proof.stale_before=true;proof.publishes_after=7;}
  if(mode==4)admission.device_failed=true;
  if(mode==5)admission.allocation_eligible=false;
  if(mode==6)admission.enabled=false;
  Resource failed{10u+mode,110u+mode,210u+mode};
  assert(!release(failed,proof,admission)&&!failed.image&&pool.Count()==0);
 }
 // A different/no device never returns an old-device handle to this pool.
 // Production retains its existing forget-old-device fallback rather than
 // destroying old handles through a different VkDevice.
 for(unsigned mode=0;mode<2;++mode) {
  auto admission=admitted;
  if(mode==0)admission.device_live=false;else admission.same_device=false;
  assert(!Gen5CanReturnPendingAllocation(completed,admission));
 }
 // Pool refusal (budget, disabled capacity, allocation failure in Return)
 // leaves ownership with the caller. Exercise the real bounded-budget refusal.
 auto oversize=admitted;oversize.allocation_bytes=129;
 Resource refused{30,130,230};
 assert(!release(refused,completed,oversize)&&!refused.image&&pool.Count()==0);
 assert(destroyed.size()==10); // 2 checkouts + 7 policy failures + 1 pool refusal.
 pool.Clear(destroy);assert(pool.RetainedBytes()==0);
}
''')

    def test_helper_does_not_perform_vulkan_memory_or_marker_operations(self):
        source = HEADER.read_text(encoding='utf-8')
        for forbidden in ('vkQueueSubmit(', 'vkWaitFor', 'vkDestroy',
                          'read_bytes(', 'write_bytes(', 'Ps5TitleScopedDiagnosticEnabled('):
            self.assertNotIn(forbidden, source)

    def test_actual_release_drop_success_failures_devices_and_pool_refusal(self):
        source = SOURCE.read_text(encoding='utf-8')
        structs = '\n'.join(support.block(source, name) + ';' for name in (
            'struct Gen5PendingColor {', 'struct Gen5PendingColors {'))
        functions = '\n'.join(support.block(source, name) for name in (
            'void DropGen5PendingColorsLocked(', 'void ReleaseGen5PendingColorsLocked('))
        self.execute('#include "' + HEADER.as_posix() + '"\n#include "' +
                     POOL.as_posix() + '"\n' + VK_FIXTURE + structs + r'''
Gen5PendingColors g_pending_colors;
std::atomic<bool> g_pending_colors_active{};
struct Presenter {
 VkDevice device=1;bool permanently_failed=false,pending_image_pool_diagnostic=true;
 Gen5RetiredResourcePool<Gen5ImageAllocationKey,Gen5RetainedImage> retired_graphics_images{128,4};
};
bool in_flight=false;unsigned destroys=0,publisher_calls=0,mode=0;
void vkDestroyImageView(VkDevice device,VkImageView,const void*){assert(device==1&&!in_flight);++destroys;}
void vkDestroyImage(VkDevice device,VkImage,const void*){assert(device==1&&!in_flight);++destroys;}
void vkFreeMemory(VkDevice device,VkDeviceMemory,const void*){assert(device==1&&!in_flight);++destroys;}
// The real publisher's Vulkan/fresh-byte execution is covered separately.
// Model its independent result/witness/counter outputs, not Drop/Release policy.
bool PublishGen5PendingColorsLocked(Presenter&,VulkanGen5ReadBytes,
        VulkanGen5WriteBytes,void*,bool* retired_publication) {
 ++publisher_calls;assert(retired_publication);*retired_publication=false;
 auto& pending=g_pending_colors;
 if(!pending.active||!pending.dirty||pending.stale)return true;
 in_flight=false; // All returned wait-error outcomes must already be drained.
 if(mode==1||mode==2)return false; // partial guest publication / retirement error
 pending.dirty=false;++pending.publishes;
 if(mode!=3)*retired_publication=true; // A counter alone is not a retirement proof.
 return true;
}
''' + functions + r'''
void setup(Presenter& presenter) {
 g_pending_colors={};auto& pending=g_pending_colors;
 pending.active=pending.dirty=true;pending.device=presenter.device;pending.mask=9;
 pending.publishes=41;pending.depth=true;g_pending_colors_active=true;
 for(unsigned index:{0u,3u,8u}) {
  auto& image=index==8?pending.depth_image:pending.slots[index];
  image.image=index+1;image.memory=index+101;image.view=index+201;image.allocation_bytes=32;
  image.allocation_pool_eligible=true;
  for(unsigned field=0;field<16;++field)image.allocation_key[field]=1000*index+field+1;
 }
}
int main() {
 for(unsigned failure=0;failure<11;++failure) {
  Presenter presenter;setup(presenter);auto& pending=g_pending_colors;
  mode=0;in_flight=false;auto before=destroys;auto calls=publisher_calls;
  if(failure==1)mode=1;
  if(failure==2)mode=2;
  if(failure==3)mode=3;
  if(failure==4)pending.dirty=false;
  if(failure==5)pending.stale=true;
  if(failure==6)presenter.pending_image_pool_diagnostic=false;
  if(failure==7)presenter.permanently_failed=true;
  if(failure==8)for(auto* image:{&pending.slots[0],&pending.slots[3],&pending.depth_image})
   image->allocation_pool_eligible=false;
  if(failure==9)for(auto* image:{&pending.slots[0],&pending.slots[3],&pending.depth_image})
   image->allocation_bytes=129; // Real pool refuses oversized resources.
  if(failure==10)pending.active=false;
  ReleaseGen5PendingColorsLocked(presenter,nullptr,nullptr,nullptr);
  if(failure==10) {assert(publisher_calls==calls&&destroys==before);continue;}
  assert(publisher_calls==calls+1&&!pending.active&&!g_pending_colors_active);
  assert(pending.releases==1);
  if(failure==0) {
   assert(presenter.retired_graphics_images.Count()==3&&destroys==before);
   for(unsigned index:{0u,3u,8u}) {
    Gen5ImageAllocationKey key{};
    for(unsigned field=0;field<16;++field)key[field]=1000*index+field+1;
    Gen5RetainedImage image{};assert(presenter.retired_graphics_images.Take(key,image));
    assert(image.image==index+1&&image.memory==index+101&&image.view==index+201);
   }
  } else assert(presenter.retired_graphics_images.Count()==0&&destroys==before+9);
 }
 for(unsigned absent=0;absent<2;++absent) {
  Presenter presenter;setup(presenter);auto before=destroys;
  if(absent)presenter.device=0;else g_pending_colors.device=2;
  ReleaseGen5PendingColorsLocked(presenter,nullptr,nullptr,nullptr);
  assert(destroys==before&&presenter.retired_graphics_images.Count()==0);
 }
 // Direct stale/failure Drop has NO proof and must retain destruction, even ON.
 Presenter presenter;setup(presenter);auto before=destroys;
 DropGen5PendingColorsLocked(presenter);
 assert(destroys==before+9&&presenter.retired_graphics_images.Count()==0);
}
''')

    def test_actual_color_depth_adoption_and_reassignment_keep_full_keys(self):
        source = SOURCE.read_text(encoding='utf-8')
        draw = support.block(source, 'bool ExecuteVulkanGen5Graphics(')
        native = support.block(draw, 'struct NativeImage {') + ';'
        pending = '\n'.join(support.block(source, name) + ';' for name in (
            'struct Gen5PendingColor {', 'struct Gen5PendingColors {'))
        adopt_color = support.block(draw, 'if(adopt_colors) {')
        adopt_depth = support.block(draw, 'if (adopt_depth) {')
        def statement(start):
            begin = draw.index(start)
            return draw[begin:draw.index(';', begin) + 1]
        color_assignment = statement('pending_colors.slots[slot]={')
        depth_assignment = statement('pending_colors.depth_image={')
        self.execute('#include "' + HEADER.as_posix() + '"\n' + VK_FIXTURE +
                     pending + native + r'''
int main() {
 for(bool eligible:{false,true})for(unsigned changed=0;changed<16;++changed) {
  Gen5PendingColors pending_colors;
  auto& original=pending_colors.slots[3];
  original.image=11;original.memory=12;original.view=13;original.allocation_bytes=65536;
  original.allocation_pool_eligible=eligible;
  for(unsigned field=0;field<16;++field)original.allocation_key[field]=field*17+3;
  original.allocation_key[changed]^=0x12345;
  const auto expected=original;
  pending_colors.depth_image=original;
  for(unsigned iteration=0;iteration<4;++iteration) {
   std::array<NativeImage,8> color_images;
   bool adopt_colors=true;
   for(unsigned slot=3;slot<4;++slot) {
    auto& image=color_images[slot];
''' + adopt_color + r'''
    assert(false);
   }
   unsigned slot=3;auto& image=color_images[slot];
   struct {uint64_t address=100;unsigned tile=27;} color;
''' + color_assignment + r'''
   assert(pending_colors.slots[3].allocation_key==expected.allocation_key);
   assert(pending_colors.slots[3].allocation_pool_eligible==eligible);
   assert(pending_colors.slots[3].image==expected.image&&image.pending_adopted);
   NativeImage depth_target;bool adopt_depth=true;
''' + adopt_depth + r'''
   struct {uint64_t depth_address=200;} depth_attachment;
''' + depth_assignment + r'''
   assert(pending_colors.depth_image.allocation_key==expected.allocation_key);
   assert(pending_colors.depth_image.allocation_pool_eligible==eligible);
   assert(pending_colors.depth_image.image==expected.image&&depth_target.pending_adopted);
  }
 }
}
''')

    def test_actual_publication_witness_is_only_after_complete_retired_writeback(self):
        source = SOURCE.read_text(encoding='utf-8')
        publish = support.block(source, 'bool PublishGen5PendingColorsLocked(')
        no_op = publish.index('if (!pending.active || !pending.dirty || pending.stale)')
        self.assertLess(publish.index('*retired_publication = false;'), no_op)
        witness = publish.index('*retired_publication = true;')
        for predecessor in ('DrainGen5DeferredDraws(presenter)', 'SubmitCommandBuffersAndRetire(',
                            'if (!published)', 'pending.dirty = false;', '++pending.publishes;'):
            self.assertLess(publish.index(predecessor), witness)
        self.assertEqual(publish.count('*retired_publication = true;'), 1)
        self.assertLess(publish.rindex('write_bytes(memory_context'), witness)
        self.assertIn('if (published && pending.depth && pending.htile_address && pending.htile_bytes)', publish)
        release = support.block(source, 'void ReleaseGen5PendingColorsLocked(')
        self.assertLess(release.index('Gen5PendingPoolReleaseProof publication'),
                        release.index('PublishGen5PendingColorsLocked('))
        self.assertIn('&publication.retirement_proven', release)

    def test_actual_publisher_witness_retirement_and_each_output_failure(self):
        source = SOURCE.read_text(encoding='utf-8')
        publish = support.block(source, 'bool PublishGen5PendingColorsLocked(')
        structs = '\n'.join(support.block(source, name) + ';' for name in (
            'struct Gen5PendingColor {', 'struct Gen5PendingColors {'))
        vulkan = (ROOT/'externals/vulkan-headers/include/vulkan/vulkan_core.h').as_posix()
        scratch = (ROOT/'src/executor/ps5_desktop/gen5_pending_preserved_publication.h').as_posix()
        plan = (ROOT/'src/executor/ps5_desktop/gen5_color_retile_plan.h').as_posix()
        graphics.GraphicsImagePool.execute(self, '#include "' + vulkan + '"\n#include "' + scratch + '"\n#include "' + plan + '"\n' + r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
using namespace Lsx4::Ps5Desktop;
using Gen5ImageAllocationKey=std::array<uint64_t,16>;
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
using VulkanGen5ReadPreservedBytes=bool(*)(void*,uint64_t,std::span<uint8_t>,std::span<const Gen5PendingRetileRun>,std::span<uint8_t>);
VulkanGen5ReadPreservedBytes ResolveVulkanGen5ReadPreservedBytes(VulkanGen5ReadBytes){return nullptr;}
''' + structs + r'''
Gen5PendingColors g_pending_colors;
int g_driver_dispatch{};
struct RetilePipeline {
 VkDescriptorSetLayout set_layout{};VkPipelineLayout layout{};VkPipeline pipeline{};
 bool Ensure(int,VkDevice){assert(false);return false;}
};
struct Probe{void Append(const std::string&,bool){}};
constexpr int ANDROID_LOG_ERROR=1;
template<class...T>void __android_log_print(T...){}
struct Presenter {
 VkDevice device=reinterpret_cast<VkDevice>(1);VkCommandPool command_pool{};
 bool permanently_failed=false,wide_swizzle_diagnostic=false;
 Gen5SnapshotScratch gen5_snapshot_scratch;
 bool pending_retile_diagnostic=false,queue_supports_compute=false;
 VkPhysicalDeviceProperties physical_properties{};RetilePipeline color_retile_pipeline;
 Gen5PendingRetileCoverageCache pending_retile_coverage;
 Gen5PendingRetileVerification pending_retile_verification;
 uint64_t pending_retile_candidates{},pending_retile_outputs{},pending_retile_bytes{},pending_retile_cached_outputs{};
 bool pending_padding_direct_diagnostic=false;
 Gen5PendingPreservedVerification pending_padding_direct_verification;
 uint64_t pending_padding_direct_outputs{},pending_padding_direct_read_bytes{},pending_padding_direct_scratch_avoided_bytes{};
 Probe* allocation_probe{};
};
unsigned mode=0,drains=0,submits=0,transforms=0;
bool publication_retired=false,in_flight=false;
std::array<uint8_t,1024> mapped;
std::vector<uint64_t> reads,writes;
VkResult DrainGen5DeferredDraws(Presenter&){++drains;return mode==1?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;}
void LogFailure(const char*,VkResult){}
bool Ps5TitleScopedDiagnosticEnabled(const char*){return false;}
template<class... Args>void ImageBarrier(Args...){}
template<class... Args>void SetVulkanSubmitLabel(Args...){}
template<class... Args>VkResult Success(Args...){return VK_SUCCESS;}
template<class... Args>void Destroy(Args...){assert(!in_flight);}
template<class... Args>void Command(Args...){}
VkResult CreateBuffer(VkDevice,const VkBufferCreateInfo*,const void*,VkBuffer* out){
 *out=reinterpret_cast<VkBuffer>(2);return mode==2?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;
}
void Requirements(VkDevice,VkBuffer,VkMemoryRequirements* out){*out={1024,4,1};}
VkResult AllocateGen5HostMemory(Presenter&,VkMemoryRequirements,bool,VkDeviceMemory& memory,bool* cached=nullptr){
 memory=reinterpret_cast<VkDeviceMemory>(3);if(cached)*cached=true;return VK_SUCCESS;
}
VkResult Map(VkDevice,VkDeviceMemory,VkDeviceSize,VkDeviceSize,unsigned,void** out){*out=mapped.data();return VK_SUCCESS;}
VkResult AllocateCommands(VkDevice,const VkCommandBufferAllocateInfo*,VkCommandBuffer* out){
 *out=reinterpret_cast<VkCommandBuffer>(4);return VK_SUCCESS;
}
VkResult CreateFence(VkDevice,const VkFenceCreateInfo*,const void*,VkFence* out){
 *out=reinterpret_cast<VkFence>(5);return VK_SUCCESS;
}
VkResult End(VkCommandBuffer){return mode==3?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;}
template<class Commands>VkResult SubmitCommandBuffersAndRetire(Presenter&,const Commands&,VkFence,bool,
        uint64_t,uint64_t){
 ++submits;in_flight=true;in_flight=false; // Returned failures are drained, never still in flight.
 if(mode==4)return VK_ERROR_OUT_OF_HOST_MEMORY;
 publication_retired=true;return VK_SUCCESS;
}
bool Read(void*,uint64_t address,void* out,size_t size){
 assert(publication_retired&&!in_flight);reads.push_back(address);
 if(mode==5&&address==100)return false;
 std::memset(out,0x55,size);return true;
}
template<class... Tail>bool TransformGen5GuestImage(bool,std::span<const uint8_t> source,
        std::span<uint8_t> output,unsigned tile,Tail...){
 assert(publication_retired&&!in_flight);++transforms;
 if(mode==6&&tile==31)return false;
 assert(source.size()==4&&output.size()==8);
 std::memcpy(output.data(),source.data(),4);return true;
}
bool Write(void*,uint64_t address,const void* data,size_t size){
 assert(publication_retired&&!in_flight);writes.push_back(address);
 if(address!=500) {
  assert(size==8);auto* bytes=static_cast<const uint8_t*>(data);
  for(unsigned i=0;i<4;++i)assert(bytes[i]==0x77);
  for(unsigned i=4;i<8;++i)assert(bytes[i]==0x55); // Fresh guest padding survives.
 }else{assert(size==4&&*static_cast<const uint32_t*>(data)==0x12345678);}
 return !((mode==7&&address==200)||(mode==8&&address==400)||(mode==9&&address==500));
}
#define vkCreateBuffer CreateBuffer
#define vkGetBufferMemoryRequirements Requirements
#define vkBindBufferMemory Success
#define vkMapMemory Map
#define vkAllocateCommandBuffers AllocateCommands
#define vkCreateFence CreateFence
#define vkBeginCommandBuffer Success
#define vkEndCommandBuffer End
#define vkFreeCommandBuffers Destroy
#define vkDestroyFence Destroy
#define vkUnmapMemory Destroy
#define vkDestroyBuffer Destroy
#define vkFreeMemory Destroy
#define vkCmdCopyImageToBuffer Command
#define vkCmdPipelineBarrier Command
#define vkDestroyDescriptorPool Destroy
#define vkCreateDescriptorPool Success
#define vkAllocateDescriptorSets Success
#define vkUpdateDescriptorSets Command
#define vkCmdBindPipeline Command
#define vkCmdBindDescriptorSets Command
#define vkCmdPushConstants Command
#define vkCmdDispatch Command
''' + publish + r'''
void setup(Presenter& presenter){
 g_pending_colors={};auto& pending=g_pending_colors;
 pending.active=pending.dirty=true;pending.device=presenter.device;pending.mask=3;
 pending.width=pending.height=1;pending.publishes=41;pending.depth=true;
 for(unsigned slot=0;slot<2;++slot){
  auto& color=pending.slots[slot];color.address=100*(slot+1);color.linear_size=4;
  color.guest_size=8;color.element_bytes=4;color.tile=27;
 }
 pending.depth_bytes={4,4};pending.depth_publish={true,true};
 pending.depth_addresses={300,400};pending.depth_tiles={31,32};
 pending.depth_linear_sizes={4,4};pending.depth_guest_sizes={8,8};
 pending.htile_address=500;pending.htile_bytes=4;pending.htile_word=0x12345678;
 reads.clear();writes.clear();drains=submits=transforms=0;publication_retired=false;mapped.fill(0x77);
}
int main(){
 for(mode=0;mode<10;++mode){
  Presenter presenter;setup(presenter);bool retired=true;
  const auto result=PublishGen5PendingColorsLocked(presenter,Read,Write,nullptr,&retired);
  assert(result==(mode==0)&&retired==(mode==0));
  assert(g_pending_colors.dirty==(mode!=0));
  assert(g_pending_colors.publishes==(mode==0?42u:41u));
  assert(g_pending_colors.publish_failures==(mode==0?0u:1u));
  if(mode==0)assert(writes==std::vector<uint64_t>({100,200,300,400,500}));
  if(mode<=4&&mode!=0)assert(reads.empty()&&writes.empty());
  if(mode==5)assert(transforms==0&&writes.empty());
  if(mode==6)assert(writes==std::vector<uint64_t>({100,200}));
  if(mode==7)assert(writes==std::vector<uint64_t>({100,200}));
  if(mode==8)assert(writes==std::vector<uint64_t>({100,200,300,400}));
  if(mode==9)assert(writes.back()==500);
 }
 for(unsigned noop=0;noop<3;++noop){
  Presenter presenter;setup(presenter);bool retired=true;
  if(noop==0)g_pending_colors.active=false;
  if(noop==1)g_pending_colors.dirty=false;
  if(noop==2)g_pending_colors.stale=true;
  assert(PublishGen5PendingColorsLocked(presenter,Read,Write,nullptr,&retired));
  assert(!retired&&drains==0&&submits==0&&reads.empty()&&writes.empty());
 }
}
''')

    def test_new_selector_uses_actual_nonempty_exact_title_gate(self):
        source = SOURCE.read_text(encoding='utf-8')
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        parser = support.block(runtime, 'bool Ps5MarkerAppliesToTitle(')
        parser = parser.replace('std::fopen(path, "rb")', 'OpenMarker(path)')
        gate = support.block(runtime, 'bool Ps5TitleScopedDiagnosticEnabled(')
        selector = support.block(source, 'bool Gen5PendingImagePoolEnabled()')
        self.execute(r'''
#define __ANDROID__ 1
#include <atomic>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <string_view>
std::atomic<bool> g_ps5_marker_title_ready{false};
std::string g_ps5_marker_title="PPSA28997_00",content;
bool exists=true;unsigned opens=0;
FILE* OpenMarker(const char* path) {
 ++opens;assert(std::string(path)=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-pending-image-pool-scoped");
 if(!exists)return nullptr;
 auto* file=std::tmpfile();assert(file);
 assert(std::fwrite(content.data(),1,content.size(),file)==content.size());
 std::rewind(file);return file;
}
''' + parser + gate + selector + r'''
int main() {
 content="PPSA28997";assert(!Gen5PendingImagePoolEnabled()&&opens==0);
 g_ps5_marker_title_ready=true;assert(Gen5PendingImagePoolEnabled());
 for(const char* title:{"PPSA02929","PPSA03061","PPSA21564","CUSA03173",""}) {
  g_ps5_marker_title=title;assert(!Gen5PendingImagePoolEnabled());
 }
 g_ps5_marker_title="PPSA28997_00";
 for(const char* rejected:{""," \t\n,;","PPSA289970","PPSA02929"}) {
  content=rejected;assert(!Gen5PendingImagePoolEnabled());
 }
 content="PPSA28997";exists=false;assert(!Gen5PendingImagePoolEnabled());
}
''')
        self.execute('#include <cassert>\n' + selector + r'''
int main(){assert(!Gen5PendingImagePoolEnabled());}
''')
        refresh = support.block(source, 'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        self.assertIn('pending_image_pool_diagnostic=Gen5PendingImagePoolEnabled();', refresh)
        draw = support.block(source, 'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('color.pending_pool_candidate = defer_colors;', draw)
        self.assertIn('depth_target.pending_pool_candidate = defer_depth;', draw)
        create = support.block(draw, 'const auto create_image =')
        self.assertIn('(native.pending_pool_candidate && presenter.pending_image_pool_diagnostic)', create)


if __name__ == '__main__':
    unittest.main()

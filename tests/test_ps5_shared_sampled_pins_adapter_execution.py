"""Execute the actual PS5 shared sampled adapter; never launch/import device helpers."""
from pathlib import Path
import hashlib
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as vulkan
from tests import test_ps5_joint_publication_wiring_execution as joint

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class SharedSampledPinsAdapter(unittest.TestCase):
    execute = vulkan.GraphicsPipelineBundleCache.execute

    def fields(self, text):
        start = text.index('    bool graphics_sampled_shared_pins_requested')
        return text[start:text.index('    struct GraphicsPipelineBundleStatistics', start)]

    def types(self, text):
        return 'using Gen5ImageAllocationKey=std::array<uint64_t,16>;\n' + '\n'.join(support.block(text, name) + ';' for name in (
            'struct Gen5ReusableHostBuffer {', 'struct Gen5RetainedImage {',
            'struct Gen5DirectImageDeleter {', 'struct Gen5CpuLinearUploadDeleter {',
            'struct Gen5PublishedSampledCreation {', 'struct Gen5PublishedColorSources {')) + r'''
using Gen5RetainedImageKey=std::array<uint64_t,24>;
using Gen5ImageAllocationKey=std::array<uint64_t,16>;
using Gen5HostBufferKey=std::array<uint64_t,3>;
using Gen5SharedImageAllocationPool=Gen5FinalOwnerAllocationPool<Gen5ImageAllocationKey,Gen5RetainedImage,Gen5DirectImageDeleter>;
using Gen5SharedSampledDeleter=Gen5SharedImageAllocationPool::CacheDeleter;
using Gen5SharedGraphicsSampledCache=Gen5SharedSampledCache<Gen5RetainedImageKey,Gen5RetainedImage,Gen5SharedSampledDeleter>;
using Gen5SharedGraphicsSampledPin=Gen5SharedGraphicsSampledCache::Pin;
using Gen5ProtectedGraphicsSampledCache=Gen5ProtectedSampledCache<Gen5RetainedImageKey,Gen5RetainedImage,Gen5SharedSampledDeleter>;
using Gen5ProtectedGraphicsSampledPin=Gen5ProtectedGraphicsSampledCache::Pin;
using Gen5RetiredDescriptors=Gen5RetiredDescriptorCache<VkDevice,VkDescriptorPool>;
using Gen5GraphicsLinearAllocationPool=Gen5CpuLinearAllocationPool<Gen5ReusableHostBuffer,Gen5CpuLinearUploadDeleter>;
using Gen5GraphicsLinearUploadCache=Gen5CpuLinearUploadCache<Gen5ImageUploadKey,Gen5ReusableHostBuffer,Gen5GraphicsLinearAllocationPool::CacheDeleter>;
using Gen5GraphicsLinearUploadPin=Gen5GraphicsLinearUploadCache::Pin;
using Gen5GraphicsReadonlyBuffers=Gen5ImmutableBufferCache<Gen5ReusableHostBuffer,Gen5CpuLinearUploadDeleter>;
using NativeBuffer=Gen5ReusableHostBuffer;
using Gen5GraphicsPipelineBundlePin=std::shared_ptr<void>;
''' + support.block(text, 'struct Gen5DeferredDrawResources {') + ';\n'

    def helpers(self, text, mode=True):
        names = ['void CaptureGen5SharedSampledCounters(', 'bool Gen5MayReturnLegacySampled(']
        if mode:
            names += ['void ApplyGen5SharedSampledMode(']
        names += ['Gen5SharedSampledDeleter MakeGen5SharedImageDeleter(',
                  'void StampGen5ImageAllocation(', 'bool AdoptGen5SharedSampledAfterRetirement(']
        return '\n'.join(support.block(text, name) for name in names)

    def common(self, text):
        return r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include <vulkan/vulkan.h>
#include "gen5_shared_sampled_cache.h"
#include "gen5_sampled_source_window.h"
#include "gen5_immutable_buffer_cache.h"
#include "gen5_early_draw_submission.h"
#include "gen5_cpu_linear_upload_cache.h"
#include "gen5_cpu_linear_allocation_pool.h"
#include "gen5_final_owner_allocation_pool.h"
#include "gen5_protected_sampled_cache.h"
#include "gen5_tile_pass_batch.h"
#include "gen5_retired_descriptor_cache.h"
#include "gen5_immutable_zero_upload.h"
#include "gen5_retained_image_cache.h"
#include "gen5_graphics_sampled_residency.h"
#include "gen5_snapshot_scratch.h"
#include "gen5_gpu_detile_plan.h"
#include "gen5_upload_initialization.h"
#include "gen5_sampled_component_mapping.h"
#include "gen5_joint_publication.h"
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <set>
#include <string>
#include <unordered_set>
#include <vector>
#include <chrono>
using namespace Lsx4::Ps5Desktop;
template<class T>T H(uintptr_t n){return (T)n;}
uintptr_t I(auto h){return (uintptr_t)h;}
bool fail_new{};unsigned allocations_seen{};
void* operator new(size_t n){++allocations_seen;if(fail_new){fail_new=false;throw std::bad_alloc();}
 if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}void operator delete(void*p,size_t)noexcept{std::free(p);}
bool device_alive=true;unsigned destroyed_images{},converted{},copies{},image_creates{},reads{},next_image=100;
std::vector<std::string> events;
std::set<uintptr_t> busy_images;
VKAPI_ATTR void VKAPI_CALL vkDestroyImageView(VkDevice,VkImageView,const VkAllocationCallbacks*){assert(device_alive);events.push_back("view");}
VKAPI_ATTR void VKAPI_CALL vkDestroyImage(VkDevice,VkImage h,const VkAllocationCallbacks*){
 assert(device_alive&&!busy_images.contains(I(h)));++destroyed_images;events.push_back("image");}
VKAPI_ATTR void VKAPI_CALL vkFreeMemory(VkDevice,VkDeviceMemory,const VkAllocationCallbacks*){assert(device_alive);}
VKAPI_ATTR void VKAPI_CALL vkUnmapMemory(VkDevice,VkDeviceMemory){assert(device_alive);}
VKAPI_ATTR void VKAPI_CALL vkDestroyBuffer(VkDevice,VkBuffer,const VkAllocationCallbacks*){assert(device_alive);}
''' + self.types(text) + r'''
struct FormatCache{
 bool supported=true;struct Query{VkFormat format;VkImageType type;VkImageTiling tiling;VkImageUsageFlags usage;VkImageCreateFlags flags;};
 VkFormatProperties FormatProperties(VkPhysicalDevice,VkFormat){VkFormatProperties p{};p.optimalTilingFeatures=~0u;return p;}
 struct Result{VkResult result;VkImageFormatProperties limits;};
 Result ImageProperties(VkPhysicalDevice,Query){Result r{};r.result=supported?VK_SUCCESS:VK_ERROR_FORMAT_NOT_SUPPORTED;
 r.limits.maxExtent={16384,16384,256};r.limits.maxMipLevels=16;r.limits.maxArrayLayers=256;r.limits.sampleCounts=VK_SAMPLE_COUNT_1_BIT;return r;}
};
struct EmptyPool{template<class...T>bool Take(T&&...){return false;}template<class...T>bool Return(T&&...){return false;}};
struct EmptyClear{template<class...T>void Clear(T&&...){}};
struct Probe{void Append(const std::string&,bool){}};
struct DetilePipeline{VkDescriptorSetLayout set_layout{};VkPipeline pipeline{};VkPipelineLayout layout{};
 bool Ensure(int,VkDevice,bool){return false;}};
struct Presenter{
 VkDevice device=H<VkDevice>(1);VkPhysicalDevice physical_device=H<VkPhysicalDevice>(1);
 uint64_t graphics_pipeline_device_generation=1;bool permanently_failed{};
 std::vector<Gen5DeferredDrawResources> deferred_draws;
 size_t deferred_draw_bytes{};VkCommandPool command_pool=H<VkCommandPool>(1);
 EmptyPool retired_buffers;EmptyClear retired_graphics_commands,graphics_pipeline_bundles;
 Gen5GraphicsReadonlyBuffers graphics_readonly_buffers;bool graphics_readonly_buffers_diagnostic{};
 bool early_draws_retired{};Gen5EarlyDrawSubmission<VkCommandBuffer> early_draw_submission;VkQueue queue{};
 Gen5RetainedImageCache<Gen5RetainedImageKey,Gen5RetainedImage> retained_graphics_sampled;
FIELDS
 Gen5SnapshotScratch gen5_snapshot_scratch;VkPhysicalDeviceProperties physical_properties{};
 FormatCache gen5_format_capabilities;EmptyPool retired_graphics_images;
 bool pending_image_pool_diagnostic{},render_capture{},gpu_detile_diagnostic{},queue_supports_compute{},gpu_detile_rows_diagnostic{},wide_swizzle_diagnostic{};
 unsigned gpu_detile_plan_logs{};std::shared_ptr<Probe> performance_probe;
 DetilePipeline gpu_detile_pipeline,gpu_detile_rows_pipeline;
};
std::chrono::steady_clock::time_point g_wait_started;
VKAPI_ATTR VkResult VKAPI_CALL vkQueueWaitIdle(VkQueue){return VK_SUCCESS;}
VkResult RetireSubmittedQueueAfterWaitFailure(Presenter&,VkResult result,bool*retired){
 if(retired)*retired=result==VK_SUCCESS;return result;}
uint32_t FindMemoryType(Presenter&,uint32_t,VkMemoryPropertyFlags){return 0;}
VKAPI_ATTR VkResult VKAPI_CALL vkCreateImage(VkDevice,const VkImageCreateInfo*p,const VkAllocationCallbacks*,VkImage*out){
 assert(p->imageType==VK_IMAGE_TYPE_2D&&p->mipLevels==1&&p->arrayLayers==1&&p->initialLayout==VK_IMAGE_LAYOUT_UNDEFINED);
 assert(p->usage==(VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_SAMPLED_BIT));
 ++image_creates;*out=H<VkImage>(next_image++);return VK_SUCCESS;}
VKAPI_ATTR void VKAPI_CALL vkGetImageMemoryRequirements(VkDevice,VkImage,VkMemoryRequirements*p){p->size=4096;p->memoryTypeBits=1;}
VKAPI_ATTR VkResult VKAPI_CALL vkAllocateMemory(VkDevice,const VkMemoryAllocateInfo*,const VkAllocationCallbacks*,VkDeviceMemory*out){*out=H<VkDeviceMemory>(next_image++);return VK_SUCCESS;}
VKAPI_ATTR VkResult VKAPI_CALL vkBindImageMemory(VkDevice,VkImage,VkDeviceMemory,VkDeviceSize){return VK_SUCCESS;}
VkImageViewCreateInfo last_view{};
VKAPI_ATTR VkResult VKAPI_CALL vkCreateImageView(VkDevice,const VkImageViewCreateInfo*p,const VkAllocationCallbacks*,VkImageView*out){
 last_view=*p;*out=H<VkImageView>(next_image++);return VK_SUCCESS;}
constexpr int ANDROID_LOG_INFO=1,ANDROID_LOG_WARN=2;template<class...T>int __android_log_print(T...){return 0;}
int g_driver_dispatch{};bool g_driver_optimization_enabled{};
template<class...T>void ImageBarrier(T...){}
VKAPI_ATTR void VKAPI_CALL vkCmdCopyBufferToImage(VkCommandBuffer,VkBuffer,VkImage,VkImageLayout,uint32_t,const VkBufferImageCopy*){++copies;}
struct Binding{uint64_t guest_address=100;unsigned type=9,width=32,height=32,depth=1,tile_mode=27,format=1;
 bool read=true,written=false,atomic=false;std::array<uint32_t,8>descriptor{};unsigned descriptor_dword_count=8;};
using Gen5ImageBinding=Binding;
template<class...T>bool TransformGen5GuestImage(bool,std::span<const uint8_t>,std::span<uint8_t> out,T...){++converted;std::fill(out.begin(),out.end(),0x6B);return true;}
template<class...T>bool UploadAgcSampledMipZero(const AgcSampledMipZero&,std::span<const uint8_t>,std::span<uint8_t>out,T...){++converted;std::fill(out.begin(),out.end(),0x6B);return true;}
template<class F>bool UploadGen5ImageSnapshot(Presenter&,bool,const Gen5ImageUploadKey&,std::span<const uint8_t>,std::span<uint8_t>,F f){return f();}
'''.replace('FIELDS', self.fields(text)) + self.helpers(text) + '\n'

    def test_actual_mode_certificate_and_busy_retired_owner_lifetime(self):
        text = SOURCE.read_text()
        gfx = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        native = support.block(gfx, '    struct NativeImage {') + ';\n'
        candidate = 'template<class Binding,class Image>\n' + support.block(text, 'bool Gen5SharedSampledCreationCandidate(')
        gate = support.block(text, 'bool Gen5GraphicsSampledSharedPinsEnabled(')
        self.execute(native + candidate + r'''
std::string g_pipeline_cache_title="PPSA28997";bool marker{};
bool Ps5TitleScopedDiagnosticEnabled(const char*m){assert(std::string(m)=="diag-ps5-graphics-sampled-shared-pins-scoped");return marker;}
''' + gate + r'''
int main(){
 assert(!Gen5GraphicsSampledSharedPinsEnabled());marker=true;assert(Gen5GraphicsSampledSharedPinsEnabled());
 g_pipeline_cache_title="PPSA02929";assert(!Gen5GraphicsSampledSharedPinsEnabled());g_pipeline_cache_title="PPSA28997";
 Presenter p;ApplyGen5SharedSampledMode(p);assert(!p.graphics_sampled_shared_pins_diagnostic);
 p.graphics_sampled_shared_pins_requested=true;p.deferred_draws.emplace_back();ApplyGen5SharedSampledMode(p);
 assert(!p.graphics_sampled_shared_pins_diagnostic);p.deferred_draws.clear();ApplyGen5SharedSampledMode(p);
 assert(p.graphics_sampled_shared_pins_diagnostic&&p.graphics_sampled_shared_device_generation==1);
 Binding b;NativeImage n;n.format=VK_FORMAT_R8G8B8A8_UNORM;n.element_width=n.element_height=32;n.element_bytes=4;
 assert(Gen5SharedSampledCreationCandidate(true,b,n,false,false));
 for(unsigned mode=0;mode<13;++mode){auto v=b;NativeImage im;im.format=n.format;im.element_width=im.element_height=32;im.element_bytes=4;
  if(mode==1)v.written=true;if(mode==2)v.atomic=true;if(mode==3)v.read=false;if(mode==4)v.type=11;
  if(mode==5)v.depth=2;if(mode==6)im.sampled_mip_zero.active=true;if(mode==7)im.aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT;
  if(mode==8)im.element_width=8;if(mode==9)im.pending_adopted=true;if(mode==10)im.element_bytes=3;
  assert(!Gen5SharedSampledCreationCandidate(mode!=0,v,im,mode==11,mode==12));}
 Gen5RetainedImageKey key{};auto source=std::make_unique<uint8_t[]>(4096);std::memset(source.get(),0x51,4096);
 Gen5RetainedImage resource{H<VkImage>(9),H<VkDeviceMemory>(10),H<VkImageView>(11),4096};
 for(unsigned mode=0;mode<3;++mode){auto*old=source.get();assert(!AdoptGen5SharedSampledAfterRetirement(p,key,source,4096,resource,
   mode==0?2:1,mode!=1,mode!=2));assert(source.get()==old&&resource.image==H<VkImage>(9));}
 assert(AdoptGen5SharedSampledAfterRetirement(p,key,source,4096,resource,1,true,true));assert(!source&&!resource.image);
 std::vector<uint8_t> fresh(4096,0x51);auto first=p.graphics_sampled_shared_images.FindReady(key,fresh,1);
 assert(first);busy_images.insert(I(first->ResourceValue().image));auto second=p.graphics_sampled_shared_images.FindReady(key,fresh,1);
 assert(second&&first->ResourceValue().image==second->ResourceValue().image&&p.graphics_sampled_shared_images.stats.busy_shared_hits==1);
 fresh.back()^=1;assert(!p.graphics_sampled_shared_images.FindReady(key,fresh,1));fresh.back()^=1;
 assert(!p.graphics_sampled_shared_images.FindReady(key,fresh,2));
 p.graphics_sampled_shared_pins_requested=false;ApplyGen5SharedSampledMode(p);
 assert(!p.graphics_sampled_shared_pins_diagnostic&&!Gen5MayReturnLegacySampled(p));
 assert(p.graphics_sampled_shared_live_owners==1&&p.graphics_sampled_shared_cached_entries==0);
 first.reset();assert(destroyed_images==0);busy_images.clear();second.reset();assert(destroyed_images==1);
 CaptureGen5SharedSampledCounters(p);assert(Gen5MayReturnLegacySampled(p)&&!p.graphics_sampled_shared_live_bytes);
 // Execute the production adapter's NEW final-owner deleter, not a fixture
 // replacement. Fresh source and real-retirement gates above stay mandatory.
 p.graphics_sampled_shared_pins_requested=true;ApplyGen5SharedSampledMode(p);
 p.shared_image_allocation_flow=true;assert(p.shared_image_allocations.Open({1,1}));
 source=std::make_unique<uint8_t[]>(4096);std::memset(source.get(),0x51,4096);
 resource={H<VkImage>(19),H<VkDeviceMemory>(20),H<VkImageView>(21),4096};
 Gen5ImageAllocationKey allocation_key{};allocation_key[0]=3;
 StampGen5ImageAllocation(resource,allocation_key,true,1);
 assert(AdoptGen5SharedSampledAfterRetirement(p,key,source,4096,resource,1,true,true));
 auto held=p.graphics_sampled_shared_images.FindReady(key,fresh,1);assert(held);
 p.graphics_sampled_shared_images.ClearLookup();assert(!p.shared_image_allocations.Snapshot().entries);
 held.reset();assert(p.shared_image_allocations.Snapshot().entries==1&&destroyed_images==1);
 assert(p.shared_image_allocations.Take({1,1},allocation_key,4096,resource)&&resource.image==H<VkImage>(19));
 auto finish=MakeGen5SharedImageDeleter(p,allocation_key,true,4096,1);finish(resource);
 p.shared_image_allocations.Close();assert(destroyed_images==2);
 device_alive=false; // All owners/deleters ran BEFORE device destruction.
}
''', preamble=self.common(text))

    def test_actual_upload_full_fresh_bytes_create_ci_hit_zero_and_command_skip(self):
        text = SOURCE.read_text(); gfx = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        native = support.block(gfx, '    struct NativeImage {') + ';\n'
        upload = support.block(gfx, '    const auto upload_guest_image =') + ';\n'
        create = 'VkResult image_create_failure=VK_SUCCESS;\n' + support.block(gfx, '    const auto create_image =') + ';\n'
        copy_start = gfx.index('    DriverCommandState driver_state{};')
        copy = support.block(gfx[copy_start:], '    for (std::size_t index = 0; index < images.size(); ++index) {')
        candidate = 'template<class Binding,class Image>\n' + support.block(text, 'bool Gen5SharedSampledCreationCandidate(')
        functions = '\n'.join(support.block(text, name) for name in (
            'VkImageType Gen5ComputeImageType(', 'VkImageViewType Gen5ComputeImageViewType(',
            'bool Gen5ImageFormatFeaturesSupported('))
        self.execute(native + candidate + functions + r'''
struct GpuDetileJob{Gen5ReusableHostBuffer source;Gen5GpuDetilePlan plan;Gen5GpuDetileDispatch dispatch;size_t offset{};};
int main(){
 Presenter presenter;presenter.graphics_sampled_shared_pins_requested=true;ApplyGen5SharedSampledMode(presenter);
 std::vector<uint8_t> canonical(65536,0x51);bool read_ok=true;
 auto read_bytes=[&](void*,uint64_t,void*out,size_t bytes){++reads;assert(bytes==canonical.size());std::memcpy(out,canonical.data(),read_ok?bytes:1);return read_ok;};
 void*memory_context{};struct{bool native_raster_domain=true;}draw;bool retain_sampled=true,reuse_images=false;
 bool legacy_sampled_allowed=Gen5MayReturnLegacySampled(presenter);
 struct{std::vector<Binding>images{Binding{}};}pixel_program;
 std::array<uint64_t,2>depth_addresses{};std::array<std::vector<uint8_t>,2>depth_guest_snapshots;
 std::vector<NativeImage>images(2);std::vector<uint8_t>storage(8192,0xD7);
 Gen5ReusableHostBuffer staging;staging.map=storage.data();staging.buffer=H<VkBuffer>(1);
 size_t retained_sampled_source_bytes{},gpu_detile_bytes{};std::unordered_set<size_t>gpu_detile_offsets;std::vector<GpuDetileJob>gpu_detile_jobs;
 auto create_buffer=[](auto&&...){return false;};auto destroy_buffer=[](auto&){};
''' + upload + create + r'''
 auto setup=[&](NativeImage&n){n.element_width=n.element_height=32;n.element_bytes=4;n.format=VK_FORMAT_R8G8B8A8_UNORM;
  n.guest_size=canonical.size();n.linear_size=4096;};
 setup(images[0]);auto&n=images[0];assert(upload_guest_image(pixel_program.images[0],n));assert(reads==1&&!n.retained_hit&&converted==1);
 assert(create_image(n,32,32,1,1,VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_SAMPLED_BIT,9));
 n.shared_creation_admitted=n.shared_candidate;assert(image_creates==1);
 Gen5RetainedImage retired{n.image,n.memory,n.view,n.allocation_bytes};
 assert(!AdoptGen5SharedSampledAfterRetirement(presenter,n.retained_key,n.retained_source,n.guest_size,retired,n.shared_generation,true,false));
 assert(AdoptGen5SharedSampledAfterRetirement(presenter,n.retained_key,n.retained_source,n.guest_size,retired,n.shared_generation,true,true));
 n={};setup(images[0]);std::fill(storage.begin(),storage.end(),0xD7);
 assert(upload_guest_image(pixel_program.images[0],images[0]));assert(reads==2&&converted==1&&images[0].shared_pin);
 for(size_t i=0;i<4096;++i)assert(storage[i]==0);for(size_t i=4096;i<storage.size();++i)assert(storage[i]==0xD7);
 assert(create_image(images[0],32,32,1,1,VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_SAMPLED_BIT,9));assert(image_creates==1);
 setup(images[1]);images[1].staging_offset=4096;assert(upload_guest_image(pixel_program.images[0],images[1]));
 assert(reads==3&&images[0].image==images[1].image&&presenter.graphics_sampled_shared_images.stats.busy_shared_hits==1);
 for(size_t i=0;i<8192;++i)assert(storage[i]==0);images.resize(1);VkCommandBuffer command_buffer=H<VkCommandBuffer>(1);
''' + copy + r'''
 assert(copies==0); // Exact production retained-hit skip, not a new readiness gate.
 presenter.gen5_format_capabilities.supported=false;
 assert(!create_image(images[0],32,32,1,1,VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_SAMPLED_BIT,9));
 presenter.gen5_format_capabilities.supported=true;images[0]={};setup(images[0]);canonical.back()^=1;
 assert(upload_guest_image(pixel_program.images[0],images[0]));assert(reads==4&&!images[0].retained_hit&&converted==2);
 for(size_t i=0;i<4096;++i)assert(storage[i]==0x6B);
 read_ok=false;images[0]={};setup(images[0]);assert(!upload_guest_image(pixel_program.images[0],images[0]));assert(reads==5&&converted==2);
 presenter.graphics_sampled_shared_images.ClearLookup();assert(destroyed_images==1);
}
''', preamble=self.common(text))

    def test_actual_pin_reserve_is_allocation_free_without_pins_and_transactional_with_pins(self):
        gfx = support.block(SOURCE.read_text(), 'bool ExecuteVulkanGen5Graphics(')
        start = gfx.index('    std::vector<Gen5SharedGraphicsSampledPin> deferred_shared_pins;')
        reserve = gfx[start:gfx.index('#endif', start)]
        self.execute(r'''
int main(){
 struct Image{Gen5SharedGraphicsSampledPin shared_pin;Gen5GraphicsLinearUploadPin linear_upload_pin;NativeBuffer linear_upload_buffer;};
 for(bool has_pin:{false,true}){
  std::vector<Image> images(2);
  if(has_pin){Gen5RetainedImageKey key{};auto s=std::make_unique<uint8_t[]>(4);Gen5RetainedImage image{H<VkImage>(9),H<VkDeviceMemory>(10),H<VkImageView>(11),4};
   Gen5SharedGraphicsSampledCache cache;images[0].shared_pin=cache.AdoptRetired(key,s,4,image,4,1,{true,true,true},{H<VkDevice>(1),vkDestroyImageView,vkDestroyImage,vkFreeMemory});assert(images[0].shared_pin);}
  bool deferred_submission=true;const auto allocations_before=allocations_seen;fail_new=true;
''' + reserve + r'''
  if(has_pin){assert(!deferred_submission&&!fail_new&&images[0].shared_pin);}
  else {assert(deferred_submission&&fail_new&&allocations_seen==allocations_before);fail_new=false;}
 }
}
''', preamble=self.common(SOURCE.read_text()))

    def test_actual_deferred_transfer_fresh_mapped_views_pending_and_predevice_release(self):
        text = SOURCE.read_text(); gfx = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        native = support.block(gfx, '    struct NativeImage {') + ';\n'
        at = gfx.index('        owned.shared_sampled_pins =')
        move_pins = gfx[at:gfx.index('#endif', at)]
        at = gfx.index('        for (auto& image : images) {', at)
        transfer = support.block(gfx[at:], '        for (auto& image : images) {')
        at = gfx.index('        for (std::size_t index = 0; index < images.size(); ++index) {', gfx.index('        const auto add_bytes ='))
        charge = support.block(gfx, '        const auto queued_pin =') + ';\n' + support.block(
            gfx[at:], '        for (std::size_t index = 0; index < images.size(); ++index) {')
        clear = support.block(text, 'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        destroy = support.block(text, 'void DestroyPresenter(')
        teardown = destroy[destroy.index('    StopAsyncPipelineState('):destroy.index('    DestroyGen5ComputePipelineCache(')]
        self.assertLess(destroy.index('graphics_sampled_shared_images.ClearLookup()'), destroy.index('vkDestroyDevice('))
        self.assertLess(clear.index('for (auto view : draw.views)'), clear.index('draw.shared_sampled_pins.clear()'))
        extra = r'''
template<class...T>void DestroyNoop(T...){assert(device_alive);}
#define vkDestroyFence DestroyNoop
#define vkDestroyDescriptorPool DestroyNoop
#define vkDestroyPipeline DestroyNoop
#define vkDestroyFramebuffer DestroyNoop
#define vkDestroyRenderPass DestroyNoop
#define vkDestroyPipelineLayout DestroyNoop
#define vkDestroyDescriptorSetLayout DestroyNoop
#define vkDestroyShaderModule DestroyNoop
#define vkDestroySampler DestroyNoop
#define vkUnmapMemory DestroyNoop
#define vkDestroyBuffer DestroyNoop
VKAPI_ATTR void VKAPI_CALL vkFreeCommandBuffers(VkDevice,VkCommandPool,uint32_t,const VkCommandBuffer*){
 assert(device_alive&&busy_images.empty());events.push_back("command");}
void DestroyGen5RetiredCommands(int&){}
void StopAsyncPipelineState(Presenter&){events.push_back("stop");}
VkResult WaitForPresenterDeviceRetirement(Presenter&){busy_images.clear();events.push_back("retired");return VK_SUCCESS;}
'''
        funcs = '\n'.join(support.block(text, name) for name in (
            'VkImageViewType Gen5ComputeImageViewType(', 'VkImageView Gen5ResolveSampledView('))
        self.execute(native + extra + clear + funcs + r'''
void teardown(Presenter& presenter){
''' + teardown + r'''
 assert(presenter.graphics_sampled_shared_images.LiveOwners()==0);device_alive=false;events.push_back("device");
}
Gen5DeferredDrawResources queue(Presenter&presenter,Gen5SharedGraphicsSampledPin pin,unsigned mapping){
 std::vector<NativeImage>images(1);auto&image=images[0];image.shared_pin=std::move(pin);
 const auto&r=image.shared_pin->ResourceValue();image.image=r.image;image.memory=r.memory;image.view=r.view;
 image.allocation_bytes=r.allocation_bytes;image.guest_size=image.shared_pin->SourceBytes();image.retained_hit=image.retained_sampled=true;
 size_t bytes{};auto add_bytes=[&](size_t n){bytes+=n;};
''' + charge + r'''
 assert(bytes==(presenter.deferred_draws.empty() ? image.shared_pin->SourceBytes()+image.shared_pin->AllocationBytes() : 0));
 Gen5DeferredDrawResources owned;std::vector<Gen5SharedGraphicsSampledPin>deferred_shared_pins;deferred_shared_pins.reserve(images.size());
 std::vector<Gen5GraphicsLinearUploadPin>deferred_linear_pins;std::vector<NativeBuffer>deferred_linear_buffers;
''' + move_pins + '\n' + transfer + r'''
 assert(!image.shared_pin&&!image.image&&owned.images.empty()&&owned.sampled.empty()&&owned.shared_sampled_pins.size()==1);
 Binding guest;guest.descriptor[3]=mapping;VkImageView owned_view{};
 auto view=Gen5ResolveSampledView(presenter.device,true,1,guest,r.image,VK_FORMAT_R8G8B8A8_UNORM,VK_IMAGE_ASPECT_COLOR_BIT,1,r.view,owned_view);
 assert(view==owned_view&&view!=r.view);owned.views.push_back(view);return owned;
}
int main(){
 for(bool do_teardown:{false,true}){
  device_alive=true;Presenter presenter;presenter.graphics_sampled_shared_pins_requested=true;ApplyGen5SharedSampledMode(presenter);
  Gen5RetainedImageKey key{};auto s=std::make_unique<uint8_t[]>(4096);std::memset(s.get(),0x51,4096);
  Gen5RetainedImage resource{H<VkImage>(9),H<VkDeviceMemory>(10),H<VkImageView>(11),4096};
  assert(AdoptGen5SharedSampledAfterRetirement(presenter,key,s,4096,resource,1,true,true));std::vector<uint8_t>fresh(4096,0x51);
  auto first=presenter.graphics_sampled_shared_images.FindReady(key,fresh,1);auto image=first->ResourceValue().image;
  presenter.deferred_draws.push_back(queue(presenter,std::move(first),0x800));assert(last_view.components.a==VK_COMPONENT_SWIZZLE_R);
  auto second=presenter.graphics_sampled_shared_images.FindReady(key,fresh,1);
  presenter.deferred_draws.push_back(queue(presenter,std::move(second),0x22c));assert(last_view.components.a==VK_COMPONENT_SWIZZLE_ONE);
  assert(presenter.graphics_sampled_shared_images.stats.busy_shared_hits==1);busy_images.insert(I(image));events.clear();
  if(do_teardown){teardown(presenter);assert(events.front()=="stop"&&events[1]=="retired"&&events.back()=="device");device_alive=true;continue;}
  presenter.graphics_sampled_shared_pins_requested=false;ApplyGen5SharedSampledMode(presenter);assert(!Gen5MayReturnLegacySampled(presenter));
  std::array<VkCommandBuffer,2>commands{H<VkCommandBuffer>(1),H<VkCommandBuffer>(2)};
  auto plan=Gen5JointPublicationPlan<VkCommandBuffer,VkFence>::Build(true,true,commands,0,H<VkCommandBuffer>(3),H<VkFence>(4));
  auto release=[&](bool success){busy_images.clear();for(auto&d:presenter.deferred_draws)d.shared_retired_success=success;ClearGen5DeferredDrawsAfterRetirement(presenter);};
  auto pending=Gen5SubmitJointPublication(plan,[]{return false;},[]{return Gen5JointPublicationCompletion::Rejected;},
    [](auto,auto){return Gen5JointPublicationCompletion::Pending;},release);
  assert(!pending.CanReleasePublication()&&presenter.deferred_draws.size()==2&&presenter.graphics_sampled_shared_images.LiveOwners()==1);
  auto done=Gen5SubmitJointPublication(plan,[]{return false;},[]{return Gen5JointPublicationCompletion::Rejected;},
    [](auto,auto){return Gen5JointPublicationCompletion::Retired;},release);
  assert(done.CanPublish()&&presenter.deferred_draws.empty()&&Gen5MayReturnLegacySampled(presenter));
  // Both draw alias views precede the LAST owner's identity-view/image release.
  assert(events==std::vector<std::string>({"view","view","view","image"}));
 }
}
''', preamble=self.common(text))

    def test_actual_synchronous_cleanup_adoption_setup_failures_and_pin_borrowed_handles(self):
        text = SOURCE.read_text(); gfx = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        native = support.block(gfx, '    struct NativeImage {') + ';\n'
        raw = support.block(gfx, '    const auto destroy_image_raw =') + ';\n'
        cleanup = support.block(gfx, '    const auto destroy_image =') + ';\n'
        buffer_cleanup = support.block(gfx, '    const auto destroy_buffer_raw =') + ';\n'
        self.execute(native + r'''
int main(){
 for(unsigned scenario=0;scenario<7;++scenario){
  Presenter presenter;presenter.graphics_sampled_shared_pins_requested=true;ApplyGen5SharedSampledMode(presenter);
  bool reuse_images=false,pool_resources_retired=true,color_publication_complete=scenario!=2;
  bool commands_submitted_and_retired=scenario!=1;
''' + buffer_cleanup + raw + cleanup + r'''
  NativeImage image;image.image=H<VkImage>(100+scenario);image.memory=H<VkDeviceMemory>(200+scenario);image.view=H<VkImageView>(300+scenario);
  image.allocation_bytes=image.guest_size=4096;image.retained_source=std::make_unique<uint8_t[]>(4096);
  std::memset(image.retained_source.get(),0x51,4096);image.retained_sampled=image.shared_candidate=true;
  image.shared_creation_admitted=scenario!=3;image.shared_generation=scenario==4?2:1;
  if(scenario==6){presenter.graphics_sampled_shared_pins_requested=false;ApplyGen5SharedSampledMode(presenter);}
  const auto before=destroyed_images;fail_new=scenario==5;destroy_image(image);fail_new=false;
  assert(!image.image&&!image.memory&&!image.view&&!image.retained_source);
  if(scenario==0){assert(destroyed_images==before&&presenter.graphics_sampled_shared_images.LiveOwners()==1);
   std::vector<uint8_t>fresh(4096,0x51);Gen5RetainedImageKey key{};NativeImage borrowed;
   borrowed.shared_pin=presenter.graphics_sampled_shared_images.FindReady(key,fresh,1);assert(borrowed.shared_pin);
   auto&r=borrowed.shared_pin->ResourceValue();borrowed.image=r.image;borrowed.memory=r.memory;borrowed.view=r.view;
   destroy_image(borrowed);assert(!borrowed.image&&!borrowed.shared_pin&&destroyed_images==before);
   presenter.graphics_sampled_shared_images.ClearLookup();assert(destroyed_images==before+1);
  }else if(scenario==6){assert(destroyed_images==before&&presenter.retained_graphics_sampled.EntryCount()==1);
   presenter.retained_graphics_sampled.Clear([&](auto&resource){vkDestroyImage(presenter.device,resource.image,nullptr);resource={};});
   assert(destroyed_images==before+1);
  }else assert(destroyed_images==before+1&&presenter.graphics_sampled_shared_images.LiveOwners()==0);
 }
}
''', preamble=self.common(text))

    def test_whole_ps4_preprocessed_presenter_matches_actual_stage_baseline(self):
        baseline = Path('F:/lsx4-astro-diagnostics-20261010/sons-stage-accounting-built-source-20261017/vulkan_presenter.cpp')
        self.assertEqual(hashlib.sha256(baseline.read_bytes()).hexdigest(),
                         '73d6331e22c60be0b892e17a09f335ec01ad74bfb83e07cae65ccba1d9b5f73c')
        compiler, env, msvc = support.compiler_command(); tokens = []
        with tempfile.TemporaryDirectory(prefix='lsx4-shared-pins-ps4-') as directory:
            cpp = Path(directory) / 'compare.cpp'
            for path in (baseline, SOURCE):
                text = re.sub(r'^\s*#include[^\n]*', '', path.read_text(), flags=re.M)
                cpp.write_text('#define __ANDROID__ 1\n' + text.replace('__LINE__', 'TEST_SOURCE_LINE'))
                args = ['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]
                result = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]', result.stdout))
        self.assertEqual(tokens[0], tokens[1], 'Shared pins changed PS4 tokens')

    def publisher_fixture(self, cpp):
        """Extend old Vulkan doubles honestly; keep actual publisher/retire bodies."""
        if 'bool AdoptGen5SharedSampledAfterRetirement(' in cpp:


            return cpp
        text = SOURCE.read_text()
        cpp = cpp.replace('#define LSX4_PS5_DESKTOP_PATH 1',
            '#define LSX4_PS5_DESKTOP_PATH 1\n#include "gen5_shared_sampled_cache.h"', 1)
        resource = support.block(cpp, 'struct Gen5RetainedImage{')
        cpp = cpp.replace(resource, support.block(text, 'struct Gen5RetainedImage {'), 1)
        types = support.block(text, 'struct Gen5SharedSampledDeleter {') + r''';
using Gen5SharedGraphicsSampledCache=Gen5SharedSampledCache<Gen5RetainedImageKey,Gen5RetainedImage,Gen5SharedSampledDeleter>;
using Gen5SharedGraphicsSampledPin=Gen5SharedGraphicsSampledCache::Pin;
'''
        pos = cpp.index('struct Gen5DeferredDrawResources {'); cpp = cpp[:pos] + types + cpp[pos:]
        presenter = support.block(cpp, 'struct Presenter {')
        cpp = cpp.replace(presenter, presenter[:-1] + '\nuint64_t graphics_pipeline_device_generation=1;\n' +
                          self.fields(text) + '\n}', 1)


        cpp = cpp.replace('void vkFreeMemory(VkDevice,VkDeviceMemory,const void*)',
                          'void vkFreeMemory(VkDevice,VkDeviceMemory,const VkAllocationCallbacks*)')
        bridges = r'''
#undef vkDestroyImageView
#undef vkDestroyImage
VKAPI_ATTR void VKAPI_CALL vkDestroyImageView(VkDevice,VkImageView,const VkAllocationCallbacks*){assert(!inflight);}
VKAPI_ATTR void VKAPI_CALL vkDestroyImage(VkDevice,VkImage,const VkAllocationCallbacks*){assert(!inflight);}
'''
        pos = cpp.index('class SlowSubmitReport')
        return cpp[:pos] + bridges + self.helpers(text, mode=False) + cpp[pos:]

    def test_actual_publisher_68_baseline_fault_cases_and_new_retired_input_after_output_write_failure(self):
        captured = []
        fixture = joint.JointPublicationWiring()
        fixture.execute = captured.append
        fixture.test_real_publisher_joint_off_setup_faults_wait_errors_depth_htile_and_oracles()
        cpp, main = captured[0].rsplit('\nint main(){', 1)
        cpp = self.publisher_fixture(cpp)


        self.execute(cpp + '\nint main(){' + main, preamble='')
        main = re.sub(r'const std::array<unsigned,34> cases\{[^}]+\};',
                      'const std::array<unsigned,8> cases{0,50,51,52,53,54,55,69};', main)
        main = main.replace('Presenter p;p.wait_semaphores=timeline_wait;',
            'Presenter p;p.graphics_sampled_shared_pins_diagnostic=true;'
            'p.graphics_sampled_shared_pins_requested=true;p.wait_semaphores=timeline_wait;')
        main = main.replace('   p.deferred_draw_bytes+=draw.bytes;', r'''
   auto&input=draw.sampled.back();input.key[0]=id;input.shared_candidate=input.shared_creation_admitted=true;
   input.shared_generation=1;std::memset(input.source.get(),0x51,input.guest_bytes);
   input.image.image=H<VkImage>(1000+id);input.image.memory=H<VkDeviceMemory>(2000+id);input.image.view=H<VkImageView>(3000+id);
   p.deferred_draw_bytes+=draw.bytes;''')
        main = main.replace('&&cache_returns==expected_owners', '&&cache_returns==0')
        anchor = '  const bool setup_retry='
        pos = main.index(anchor)
        main = main[:pos] + r'''
  // This promotes READONLY INPUTS after real successful GPU retirement, not
  // canonical output success. mode69 fails its FIRST canonical write below.
  const bool input_ready=mode==0||mode==51||mode==55||mode==69;
  assert(p.graphics_sampled_shared_images.stats.admissions==(input_ready?expected_owners:0));
  if(input_ready){Gen5RetainedImageKey key{};key[0]=200;std::vector<uint8_t>fresh_input(4,0x51);
   auto input=p.graphics_sampled_shared_images.FindReady(key,fresh_input,1);assert(input&&input->ResourceValue().image==H<VkImage>(1200));
   fresh_input.back()^=1;assert(!p.graphics_sampled_shared_images.FindReady(key,fresh_input,1));
   p.graphics_sampled_shared_images.ClearLookup();assert(p.graphics_sampled_shared_images.LiveOwners()==1);
   input.reset();assert(p.graphics_sampled_shared_images.LiveOwners()==0);
  }
''' + main[pos:]
        self.execute(cpp + '\nint main(){' + main, preamble='')


if __name__ == '__main__':
    unittest.main()

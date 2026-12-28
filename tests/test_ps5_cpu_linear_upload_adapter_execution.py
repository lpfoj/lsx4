"""Execute the production CPU-linear source adapter with owned Vulkan doubles.

No device imports/actions.  The extracted adapter, packer, initializer, converter,
upload/copy selection and pin transfers execute; Vulkan execution is not claimed.
"""
from pathlib import Path
import hashlib
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_shared_sampled_pins_adapter_execution as shared

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'
BASELINE = Path('F:/lsx4-astro-diagnostics-20261010/sons-shared-shape-built-source-20261017/vulkan_presenter.cpp')
BASELINE_SHA = '506f630fe9d127b90053a8461818fb372462bd44654df38dbb012c6f9d71bc40'


class CpuLinearUploadAdapter(unittest.TestCase):
    execute = shared.SharedSampledPinsAdapter.execute

    def common(self, text):
        old = shared.SharedSampledPinsAdapter()
        code = old.common(text)
        code = code.replace('#include "gen5_shared_sampled_cache.h"', r'''
#include "gen5_shared_sampled_cache.h"
#include "gen5_sampled_source_window.h"
#include "gen5_early_draw_submission.h"
#include "gen5_color_retile_plan.h"
#include "gen5_color_padding_seed.h"
#include "gen5_host_memory_policy.h"
#include "gen5_fresh_upload.h"
#include "gen5_r8_microtile.h"
#include "gen5_mutable_depth_feedback.h"
#include "agc_video_scanout.h"
#include "agc_htile_uniform.h"
#include <map>
''', 1)
        code = code.replace('bool pending_image_pool_diagnostic{},render_capture{}', r'''
bool fresh_cpu_upload_flow{},fresh_pattern_upload_flow{},reference_combat_flow{};
struct{bool attachment_feedback_loop{};}capability_profile;
Gen5FreshUploadSelection<Gen5RetainedImageKey> fresh_cpu_upload_keys;
Gen5FreshDetilePlans fresh_cpu_detile_plans;
uint64_t fresh_cpu_gpu_uploads{},fresh_cpu_source_bytes{},fresh_cpu_fallbacks{};
bool resident_attachment_flow{},gen5_image_upload_cache_disabled{},gen5_cached_readback_disabled{},cached_upload_diagnostic{},
 gen5_redundant_zero_disabled{},color_padding_diagnostic{};
uint64_t color_padding_buffers{},color_padding_copied{},color_padding_skipped{};
std::shared_ptr<Probe> allocation_probe;
struct Scope{bool selected{};bool Selects(uint64_t,uint64_t)const{return selected;}}gpu_validation_scope;
bool pending_image_pool_diagnostic{},render_capture{}''', 1)
        code = code.replace('uint32_t FindMemoryType(Presenter&,uint32_t,VkMemoryPropertyFlags){return 0;}',
                            'uint32_t FindMemoryType(const Presenter&,uint32_t,VkMemoryPropertyFlags flags){assert(flags==VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT||(flags&'
                            '(VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT))=='
                            '(VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT));return 0;}')
        code = code.replace('unsigned descriptor_dword_count=8;', 'unsigned descriptor_dword_count=8;')
        code = code.replace('struct EmptyPool{', 'struct EmptyPool{template<class...T>bool TakeCompatible(T&&...){return false;}', 1)


        stub = support.block(code, 'template<class...T>bool TransformGen5GuestImage(')
        helpers = '\n'.join(support.block(text, name) for name in (
            'bool GetGen5SwizzlePattern(', 'std::size_t Gen5GuestImageStorageBytes(',
            'bool TransformGen5GuestImage('))
        helpers = helpers.replace('bool TransformGen5GuestImage(', 'bool ActualTransform(', 1)
        code = code.replace(stub, r'''
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
bool convert_ok=true,throw_convert{};
''' + helpers + r'''
template<class...T>bool TransformGen5GuestImage(bool to,std::span<const uint8_t>s,std::span<uint8_t>d,T...args){
 ++converted;if(throw_convert){throw_convert=false;throw std::bad_alloc();}return convert_ok&&ActualTransform(to,s,d,args...);}
''', 1)


        code = code.replace('bool device_alive=true;', r'''
struct HostAllocation{void*map{};size_t bytes{};};
std::map<uintptr_t,HostAllocation>host_memory;
std::map<uintptr_t,size_t>buffer_sizes;
unsigned buffer_failure{},buffer_creates{},buffer_destroys{},buffer_unmaps{},barriers{};
size_t requirements_extra=64;
bool host_allocating{};
bool device_alive=true;''', 1)
        code = code.replace('VKAPI_ATTR void VKAPI_CALL vkFreeMemory(VkDevice,VkDeviceMemory,const VkAllocationCallbacks*){assert(device_alive);}', r'''
VKAPI_ATTR void VKAPI_CALL vkFreeMemory(VkDevice,VkDeviceMemory m,const VkAllocationCallbacks*){
 assert(device_alive);auto i=host_memory.find(I(m));if(i!=host_memory.end()){std::free(i->second.map);host_memory.erase(i);}}
''', 1)
        code = code.replace('VKAPI_ATTR void VKAPI_CALL vkUnmapMemory(VkDevice,VkDeviceMemory){assert(device_alive);}',
                            'VKAPI_ATTR void VKAPI_CALL vkUnmapMemory(VkDevice,VkDeviceMemory){assert(device_alive);++buffer_unmaps;}',1)
        code = code.replace('VKAPI_ATTR void VKAPI_CALL vkDestroyBuffer(VkDevice,VkBuffer,const VkAllocationCallbacks*){assert(device_alive);}',
                            'VKAPI_ATTR void VKAPI_CALL vkDestroyBuffer(VkDevice,VkBuffer b,const VkAllocationCallbacks*){assert(device_alive);++buffer_destroys;buffer_sizes.erase(I(b));}',1)
        allocation = support.block(code, 'VKAPI_ATTR VkResult VKAPI_CALL vkAllocateMemory(')
        code = code.replace(allocation, r'''
VKAPI_ATTR VkResult VKAPI_CALL vkAllocateMemory(VkDevice,const VkMemoryAllocateInfo*p,const VkAllocationCallbacks*,VkDeviceMemory*out){
 if(host_allocating&&buffer_failure==2){buffer_failure=0;host_allocating=false;return VK_ERROR_OUT_OF_DEVICE_MEMORY;}
 *out=H<VkDeviceMemory>(next_image++);
 if(host_allocating){host_memory[I(*out)]={std::malloc(size_t(p->allocationSize)),size_t(p->allocationSize)};
  assert(host_memory[I(*out)].map);std::memset(host_memory[I(*out)].map,0xD7,size_t(p->allocationSize));host_allocating=false;}
 return VK_SUCCESS;}
''', 1)
        code = code.replace('template<class...T>void ImageBarrier(T...){}',
                            'template<class...T>void ImageBarrier(T...){++barriers;}')
        copy = support.block(code, 'VKAPI_ATTR void VKAPI_CALL vkCmdCopyBufferToImage(')
        code = code.replace(copy, r'''
struct Copy{VkBuffer buffer;VkImage image;VkBufferImageCopy region;};std::vector<Copy>copy_log;
VKAPI_ATTR void VKAPI_CALL vkCmdCopyBufferToImage(VkCommandBuffer,VkBuffer b,VkImage im,VkImageLayout,uint32_t count,const VkBufferImageCopy*p){
 assert(count==1);++copies;copy_log.push_back({b,im,*p});}
''', 1)
        code = code.replace('VKAPI_ATTR VkResult VKAPI_CALL vkQueueWaitIdle(VkQueue){return VK_SUCCESS;}',
            'VKAPI_ATTR VkResult VKAPI_CALL vkQueueWaitIdle(VkQueue){assert(false&&"Unexpected early retirement");return VK_ERROR_DEVICE_LOST;}')
        return code + r'''
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
using VulkanGen5CompareBytes=bool(*)(void*,uint64_t,std::span<const uint8_t>);
VulkanGen5CompareBytes direct_compare_hook{};
VulkanGen5CompareBytes ResolveVulkanGen5CompareBytes(VulkanGen5ReadBytes){return direct_compare_hook;}
using VulkanGen5CompareRetainedBytes=bool(*)(void*,uint64_t,std::span<const uint8_t>,Gen5MemoryContentProof&);
VulkanGen5CompareRetainedBytes ResolveVulkanGen5CompareRetainedBytes(VulkanGen5ReadBytes){return nullptr;}
using VulkanGen5CompareRetainedWindow=bool(*)(void*,uint64_t,size_t,size_t,std::span<const uint8_t>,Gen5MemoryContentProof&);
VulkanGen5CompareRetainedWindow window_compare_hook{};
VulkanGen5CompareRetainedWindow ResolveVulkanGen5CompareRetainedWindow(VulkanGen5ReadBytes){return window_compare_hook;}
using VulkanGen5ReadSourceWindow=bool(*)(void*,uint64_t,size_t,size_t,void*,size_t);
VulkanGen5ReadSourceWindow fresh_window_read_hook{};
VulkanGen5ReadSourceWindow ResolveVulkanGen5ReadSourceWindow(VulkanGen5ReadBytes){return fresh_window_read_hook;}
VulkanGen5CompareRetainedBytes ResolveVulkanGen5CompareFreshRetainedBytes(VulkanGen5ReadBytes){
 return +[](void*c,uint64_t a,std::span<const uint8_t>e,Gen5MemoryContentProof&){
  return direct_compare_hook&&direct_compare_hook(c,a,e);};}
VulkanGen5CompareRetainedWindow ResolveVulkanGen5CompareFreshRetainedWindow(VulkanGen5ReadBytes){return window_compare_hook;}
struct PendingCompareFixture{bool dirty{};}g_pending_colors;
bool pending_compare_overlap{},pending_compare_publish_ok=true;
unsigned pending_compare_breaks{},pending_compare_publications{};
bool(*pending_compare_publish_hook)(void*){};
bool Gen5PendingColorsOverlap(uint64_t,size_t){return pending_compare_overlap;}
void BreakVulkanGen5DrawRun(unsigned reason){assert(reason==0x210u);++pending_compare_breaks;}
bool PublishGen5PendingColorsLocked(Presenter&,VulkanGen5ReadBytes,VulkanGen5WriteBytes,void*context){
 ++pending_compare_publications;if(!pending_compare_publish_ok)return false;
 if(pending_compare_publish_hook&&!pending_compare_publish_hook(context))return false;
 g_pending_colors.dirty=false;return true;}
VKAPI_ATTR VkResult VKAPI_CALL vkCreateBuffer(VkDevice,const VkBufferCreateInfo*p,const VkAllocationCallbacks*,VkBuffer*out){
 assert(p->sharingMode==VK_SHARING_MODE_EXCLUSIVE&&!p->pNext&&!p->flags);
 ++buffer_creates;if(buffer_failure==1){buffer_failure=0;return VK_ERROR_OUT_OF_DEVICE_MEMORY;}
 *out=H<VkBuffer>(next_image++);buffer_sizes[I(*out)]=size_t(p->size);host_allocating=true;return VK_SUCCESS;}
VKAPI_ATTR void VKAPI_CALL vkGetBufferMemoryRequirements(VkDevice,VkBuffer b,VkMemoryRequirements*p){p->size=buffer_sizes.at(I(b))+requirements_extra;p->memoryTypeBits=1;}
VKAPI_ATTR VkResult VKAPI_CALL vkBindBufferMemory(VkDevice,VkBuffer,VkDeviceMemory,VkDeviceSize offset){
 assert(offset==0);if(buffer_failure==3){buffer_failure=0;return VK_ERROR_OUT_OF_DEVICE_MEMORY;}return VK_SUCCESS;}
VKAPI_ATTR VkResult VKAPI_CALL vkMapMemory(VkDevice,VkDeviceMemory m,VkDeviceSize offset,VkDeviceSize size,VkMemoryMapFlags,void**out){
 assert(offset==0&&size<=host_memory.at(I(m)).bytes);if(buffer_failure==4){buffer_failure=0;return VK_ERROR_MEMORY_MAP_FAILED;}
 *out=host_memory.at(I(m)).map;return VK_SUCCESS;}
template<class...T>void RecordGen5CachedUpload(T&&...){}
''' + support.block(text, 'VkResult AllocateGen5HostMemory(') + '\n'

    def parts(self):
        text = SOURCE.read_text()
        gfx = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        native = 'using NativeBuffer=Gen5ReusableHostBuffer;\n' + support.block(gfx, '    struct NativeImage {') + ';\n'
        predicate = '\n'.join('template<class Binding,class Image>\n' + support.block(text, name)
                             for name in ('bool Gen5CpuLinearUploadCandidate(', 'bool Gen5SharedSampledCreationCandidate('))
        at = gfx.index('    bool draw_may_gpu_detile') if '    bool draw_may_gpu_detile' in gfx else gfx.index('    const bool prepare_linear_uploads =')
        end = gfx.index('    // Retile only admitted native colors.', at)
        prepare = gfx[at:end].removesuffix('#endif\n')
        complete_at = gfx.index('    std::vector<Gen5CompleteUploadRange> complete_staging_uploads;', end)
        omission_at = gfx.index('    const bool omit_adopted_color_staging =')
        omission = gfx[omission_at:gfx.index(';', omission_at)+1]
        complete = omission + '\n' + gfx[complete_at:gfx.index('    if (!create_buffer(', complete_at)]
        upload = support.block(gfx, '    const auto upload_guest_image =') + ';\n'
        create_at = gfx.index('    const auto create_buffer =')
        create_body = gfx.index(') {', create_at) + 2
        create = gfx[create_at:create_body] + support.block(gfx[create_body:], '{') + ';\n'
        destroy = support.block(gfx, '    const auto destroy_buffer_raw =') + ';\n'
        probe_at = gfx.index('            const auto* const bytes =', gfx.index('    const auto upload_guest_image ='))
        probe = gfx[probe_at:gfx.index('            const auto stride =', probe_at)]
        copy_at = gfx.index('    DriverCommandState driver_state{};')
        copy = support.block(gfx[copy_at:], '    for (std::size_t index = 0; index < images.size(); ++index) {')
        return text, gfx, native + predicate, prepare, complete, upload, create, destroy, probe, copy

    def setup(self):
        text,gfx,types,prepare,complete,upload,create,destroy,probe,copy = self.parts()
        image_helpers='\n'.join(support.block(text,name) for name in (
            'VkImageType Gen5ComputeImageType(', 'VkImageViewType Gen5ComputeImageViewType(',
            'bool Gen5ImageFormatFeaturesSupported('))
        create_image=support.block(gfx,'    const auto create_image =')+';\n'
        body = types + image_helpers + r'''
struct GpuDetileJob{Gen5ReusableHostBuffer source;Gen5GpuDetilePlan plan;Gen5GpuDetileDispatch dispatch;size_t offset{};};
struct ColorRetileJob{unsigned slot{};Gen5ColorRetilePlan plan;};
struct Fixture{
 Presenter presenter;struct Draw{bool native_raster_domain=true;uint64_t vertex_shader_address=1,pixel_shader_address=2;}draw;
 struct{std::vector<Binding>images;}pixel_program;
 std::vector<NativeImage>images;std::array<NativeImage,8>color_images;NativeImage&target=color_images[0];
 unsigned primary_slot=0,color_count=2,color_mask=3,render_width=32,render_height=32;
 bool native_colors=true,retain_sampled=false,legacy_sampled_allowed=true,reuse_buffers=false;
 bool defer_colors=false,adopt_colors=false,reuse_images=false;
 size_t retained_sampled_source_bytes{},staging_size=777,gpu_detile_bytes{};
 using NativeBuffer=Gen5ReusableHostBuffer;NativeBuffer staging;
 std::array<unsigned,2>depth_bytes{},depth_tiles{24,24};std::array<uint64_t,2>depth_addresses{};
 std::array<std::vector<uint8_t>,2>depth_guest_snapshots;std::array<size_t,2>depth_offsets{},depth_linear_sizes{};
 std::vector<ColorRetileJob>color_retile_jobs;
 std::vector<GpuDetileJob>gpu_detile_jobs;std::unordered_set<size_t>gpu_detile_offsets;
 std::map<uint64_t,std::vector<uint8_t>>canonical;std::vector<uint64_t>read_order;
 void*memory_context{};bool read_ok=true;unsigned cleanup_calls{};std::string rejected;
 Fixture(){presenter.graphics_cpu_linear_upload_diagnostic=true;target.linear_size=412;color_images[1].linear_size=513;}
 void Add(unsigned address=0x10000,unsigned type=9){Binding b;b.guest_address=address;b.type=type;b.tile_mode=27;
  pixel_program.images.push_back(b);images.emplace_back();auto&n=images.back();n.format=VK_FORMAT_R8G8B8A8_UNORM;
  n.element_width=n.element_height=32;n.element_bytes=4;n.linear_size=4096;
  n.guest_size=Gen5GuestImageStorageBytes(32,32,27,4);n.staging_offset=123;
  auto&s=canonical[address];s.resize(n.guest_size);for(size_t i=0;i<s.size();++i)s[i]=uint8_t((i*19)^(i>>7)^address);}
 bool Read(void*,uint64_t address,void*out,size_t bytes){++reads;read_order.push_back(address);
  auto&s=canonical.at(address);assert(bytes==s.size());std::memcpy(out,s.data(),read_ok?bytes:1);return read_ok;}
 bool Prepare(){
 VulkanGen5ReadBytes submitted_read_bytes=nullptr;
 void*submitted_memory_context=this;
 struct{VulkanGen5ReadBytes read{};VulkanGen5WriteBytes write{};void*context;}pending_memory{nullptr,nullptr,this};
 auto read_bytes=[&](auto...args){return Read(args...);};
 auto cleanup=[&]{++cleanup_calls;};auto reject=[&](const char*s){rejected=s;return false;};
''' + destroy + create + prepare + r'''
 return true;}
 bool Upload(size_t index){auto read_bytes=[&](auto...args){return Read(args...);};
 auto create_buffer=[](auto&&...){return false;};auto destroy_buffer=[](auto&){};
''' + upload + r'''
 return upload_guest_image(pixel_program.images[index],images[index]);}
 std::vector<Gen5CompleteUploadRange> Complete(){
''' + complete + r'''
 return complete_staging_uploads;}
 const uint8_t* Probe(size_t index){const auto&native=images[index];
''' + probe + r'''
 return bytes;}
 void Copy(){VkCommandBuffer command_buffer=H<VkCommandBuffer>(1);
''' + copy + r'''
 }
 bool MakeImage(size_t index){VkResult image_create_failure=VK_SUCCESS;
''' + create_image + r'''
 auto&b=pixel_program.images[index];return create_image(images[index],b.width,b.height,b.depth,1,
  VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_SAMPLED_BIT,b.type);}
 void FreeLocal(){
''' + destroy + r'''
 for(auto&n:images){n.linear_upload_pin.reset();destroy_buffer_raw(n.linear_upload_buffer);}
 presenter.graphics_cpu_linear_uploads.ClearLookup();}
 ~Fixture(){FreeLocal();}
};
'''
        return text, gfx, body

    def test_actual_adopted_targets_have_no_unused_staging_and_fallbacks_keep_theirs(self):
        text,gfx,body = self.setup()
        self.execute(body + r'''
int main(){
 for(unsigned mode=0;mode<8;++mode){Fixture f;
  f.presenter.graphics_readonly_buffers_diagnostic=true;f.defer_colors=f.adopt_colors=true;
  if(mode==1)f.presenter.graphics_readonly_buffers_diagnostic=false;
  if(mode==2)f.defer_colors=false;if(mode==3)f.adopt_colors=false;
  if(mode==4)f.native_colors=false;if(mode==5)f.presenter.render_capture=true;
  if(mode==6)f.presenter.gpu_validation_scope.selected=true;
  if(mode==7)f.draw.native_raster_domain=false;
  // The final source does not need CPU-linear uploads to compact attachments.
  f.presenter.graphics_cpu_linear_upload_diagnostic=false;
  auto old=f.staging_size;assert(f.Prepare());
  assert(f.staging_size==(mode==0?0:old));
  auto ranges=f.Complete();if(mode==0)assert(ranges.empty());
 }
 Fixture f;f.presenter.graphics_readonly_buffers_diagnostic=true;f.defer_colors=f.adopt_colors=true;
 f.Add();f.Add(0x20000);f.pixel_program.images[1].written=true;
 // The writable image retains its real staging/readback allocation.
 f.depth_guest_snapshots[0].resize(128);f.depth_linear_sizes[0]=64;
 assert(f.Prepare());assert(f.images[0].staging_offset==SIZE_MAX);
 assert(f.images[1].staging_offset==0&&f.depth_offsets[0]==4096&&f.staging_size==4160);
 auto ranges=f.Complete();assert(ranges.size()==2);
 for(auto r:ranges)assert(r.offset+r.bytes<=f.staging_size);
 std::vector<uint8_t>buffer(f.staging_size+32,0xD7);f.staging.map=buffer.data();
 assert(InitializeGen5MappedUpload(buffer,f.staging_size,nullptr,ranges,true));
 assert(f.Upload(0)&&f.Upload(1));
 for(size_t i=f.staging_size;i<buffer.size();++i)assert(buffer[i]==0);
 f.FreeLocal();assert(host_memory.empty());
}
''', preamble=self.common(text))

    def test_actual_cold_content_uses_only_retired_matching_image_allocation(self):
        text,gfx,body = self.setup()
        common = self.common(text).replace('#include "gen5_shared_sampled_cache.h"',
            '#include "gen5_shared_sampled_cache.h"\n#include "gen5_retired_resource_pool.h"', 1)
        common = common.replace('FormatCache gen5_format_capabilities;EmptyPool retired_graphics_images;',
            'FormatCache gen5_format_capabilities;Gen5RetiredResourcePool<Gen5ImageAllocationKey,Gen5RetainedImage> retired_graphics_images;')
        self.execute(body + r'''
int main(){Fixture f;f.Add();f.reuse_images=true;auto&n=f.images[0];
 assert(f.Prepare()&&f.MakeImage(0));auto handle=n.image;auto key=n.allocation_key;
 Gen5RetainedImage r{n.image,n.memory,n.view,n.allocation_bytes};
 auto destroy=[&](auto&v){vkDestroyImageView(f.presenter.device,v.view,nullptr);
  vkDestroyImage(f.presenter.device,v.image,nullptr);vkFreeMemory(f.presenter.device,v.memory,nullptr);v={};};
 busy_images.insert(I(handle));
 assert(!f.presenter.retired_graphics_images.Return(key,r,4096,false,destroy));
 assert(r.image==handle&&!f.presenter.retired_graphics_images.Count());
 busy_images.clear();assert(f.presenter.retired_graphics_images.Return(key,r,4096,true,destroy));
 n.image={};n.memory={};n.view={};n.allocation_bytes=0;
 n.retained_source.reset(new uint8_t[n.guest_size]);auto*source=n.retained_source.get();
 f.presenter.graphics_readonly_buffers_diagnostic=true;
 auto before=image_creates;assert(f.MakeImage(0));
 assert(image_creates==before&&n.image==handle&&n.retained_source.get()==source&&!n.retained_hit);
 assert(!f.presenter.retired_graphics_images.Count());
 // It is an allocation hit, NOT a content hit: the actual whole-image upload runs.
 f.Copy();assert(copy_log.back().image==handle&&copies==1);
 r={n.image,n.memory,n.view,n.allocation_bytes};n.image={};n.memory={};n.view={};destroy(r);
 f.FreeLocal();assert(host_memory.empty()&&destroyed_images==1);
}
''', preamble=common)

    def test_actual_prepare_fullfresh_conversion_cachehit_change_and_owned_fallback(self):
        text,gfx,body = self.setup()
        self.execute(body + r'''
int main(){
 for(unsigned fault=0;fault<10;++fault){Fixture f;f.Add();auto&n=f.images[0];
  if(fault==5)convert_ok=false;if(fault==6)f.presenter.graphics_cpu_linear_uploads=Gen5GraphicsLinearUploadCache(1,1);
  if(fault==8)throw_convert=true;
  if(fault==9)requirements_extra=Gen5GraphicsLinearUploadCache::MaxLiveBytes;
  if(fault<5)buffer_failure=fault;
  auto before=reads;assert(f.Prepare());assert(reads==before+1);
  requirements_extra=64;
  if((fault>=1&&fault<=5)||fault==8||fault==9){assert(!n.upload_prepared&&n.prepared_source&&!n.linear_upload_pin&&!n.linear_upload_buffer.buffer);
   auto*owned=n.prepared_source.get();convert_ok=true;
   std::vector<uint8_t>staging(f.staging_size,0xD7);f.staging.map=staging.data();f.staging.buffer=H<VkBuffer>(1);
   auto fresh=f.canonical.at(0x10000);f.canonical.at(0x10000).back()^=0x41;
   assert(f.Upload(0)&&reads==before+1&&n.prepared_source.get()==owned);
   std::vector<uint8_t>expected(n.linear_size);assert(ActualTransform(true,fresh,expected,27,32,32,4,true));
   assert(std::equal(expected.begin(),expected.end(),staging.begin()+n.staging_offset));
  }else{
   assert(n.upload_prepared&&!n.retained_hit&&!n.prepared_source&&n.staging_offset==SIZE_MAX);
   assert(bool(n.linear_upload_pin)==(fault!=6));assert(bool(n.linear_upload_buffer.buffer)==(fault==6));
   std::vector<uint8_t>expected(n.linear_size);assert(ActualTransform(true,f.canonical.at(0x10000),expected,27,32,32,4,true));
   assert(std::equal(expected.begin(),expected.end(),f.Probe(0)));
   std::vector<uint8_t>staging(f.staging_size,0xD7);f.staging.map=staging.data();f.staging.buffer=H<VkBuffer>(1);
   const auto calls=converted;assert(f.Upload(0)&&reads==before+1&&converted==calls);
   assert(std::all_of(staging.begin(),staging.end(),[](auto b){return b==0xD7;}));
   f.Copy();assert(copy_log.back().buffer!=f.staging.buffer&&copy_log.back().region.bufferOffset==0);
   if(fault==0){auto pin=n.linear_upload_pin;auto buffer=pin->ResourceValue().buffer;
    n.linear_upload_pin.reset();n.upload_prepared=false;assert(f.Prepare());assert(f.presenter.graphics_linear_hits==1&&reads==before+2);
    assert(n.linear_upload_pin->ResourceValue().buffer==buffer);
    n.linear_upload_pin.reset();n.upload_prepared=false;f.canonical.at(0x10000).back()^=1;
    assert(f.Prepare()&&reads==before+3&&f.presenter.graphics_linear_hits==1);
    assert(n.linear_upload_pin->ResourceValue().buffer!=buffer);pin.reset();}
  }
 }
 Fixture bad;bad.Add();bad.read_ok=false;auto before=reads;
 assert(!bad.Prepare()&&reads==before+1&&bad.cleanup_calls==1&&bad.rejected=="linear-upload-source-read");
 assert(!bad.images[0].upload_prepared&&!bad.images[0].linear_upload_pin);
 Fixture oom;oom.Add();before=reads;fail_new=true;
 assert(oom.Prepare()&&reads==before&&!oom.images[0].prepared_source&&!oom.images[0].upload_prepared&&!fail_new);
 std::vector<uint8_t>staging(oom.staging_size);oom.staging.map=staging.data();
 assert(oom.Upload(0)&&reads==before+1); // Allocation refusal takes old full ReadAll exactly once.
 assert(host_memory.empty());
}
''', preamble=self.common(text))

    def test_actual_mixed_packing_complete_init_gpu_image_zero_probe_and_copy(self):
        text,gfx,body = self.setup()
        self.execute(body+r'''
int main(){
 Fixture f;f.Add(0x10000);f.Add(0x20000);f.Add(0x30000);f.Add(0,0);
 f.images[3].linear_size=7;f.images[3].guest_size=7;
 f.depth_bytes={4,1};f.depth_addresses={0x30000,0x50000};
 f.depth_guest_snapshots[0].resize(f.images[2].guest_size,0xA5);f.depth_guest_snapshots[1].resize(40,0xB6);
 f.depth_linear_sizes={4096,40};
 f.retain_sampled=true;f.presenter.graphics_sampled_shared_pins_requested=true;ApplyGen5SharedSampledMode(f.presenter);
 auto&b=f.pixel_program.images[1];auto&n=f.images[1];
 auto upload_key=MakeGen5ImageUploadKey(b.guest_address,b.tile_mode,n.element_width,n.element_height,n.element_bytes,b.depth,n.guest_size,n.linear_size,n.sampled_mip_zero);
 auto key=MakeGen5RetainedSampledKey(upload_key,n.format,b.type,b.width,b.height,b.depth,n.aspect_mask,n.linear_size,n.guest_size);
 auto s=std::make_unique<uint8_t[]>(n.guest_size);std::memcpy(s.get(),f.canonical.at(b.guest_address).data(),n.guest_size);
 Gen5RetainedImage im{H<VkImage>(99),H<VkDeviceMemory>(98),H<VkImageView>(97),4096};
 auto gpu=f.presenter.graphics_sampled_shared_images.AdoptRetired(key,s,n.guest_size,im,4096,1,{true,true,true},{f.presenter.device,vkDestroyImageView,vkDestroyImage,vkFreeMemory});
 assert(gpu);assert(f.Prepare());assert(f.read_order==std::vector<uint64_t>({0x10000,0x20000}));
 assert(f.images[0].staging_offset==SIZE_MAX&&!f.images[0].retained_hit);
 assert(f.images[1].upload_prepared&&f.images[1].retained_hit&&!f.images[1].linear_upload_pin&&f.images[1].staging_offset==0);
 assert(!f.images[2].upload_prepared&&f.images[2].staging_offset==4096);
 assert(f.images[3].staging_offset==8192&&f.target.staging_offset==8448&&f.color_images[1].staging_offset==8960);
 assert(f.depth_offsets[0]==9728&&f.depth_offsets[1]==13824&&f.staging_size==13864);
 // Build the ACTUAL broad retile descriptor only AFTER repacking.  Every
 // descriptor/table index refers to the compact allocation, never SIZE_MAX.
 Gen5ColorRetilePlan plan;auto colorS=Gen5GuestImageStorageBytes(32,32,27,4);
 assert(MakeGen5ColorRetilePlan(27,32,32,4,colorS,4096,f.depth_offsets[0],f.staging_size,256,1u<<24,plan));
 f.color_retile_jobs.push_back({0,plan});f.staging_size=plan.staging_end;
 auto complete=f.Complete();assert(complete.size()==7);
 for(auto r:complete)assert(r.offset!=SIZE_MAX&&r.offset+r.bytes<=f.staging_size);
 std::vector<uint8_t>staging(f.staging_size+19,0xD7);f.staging.map=staging.data();f.staging.buffer=H<VkBuffer>(1);
 assert(InitializeGen5MappedUpload(staging,f.staging_size,nullptr,complete,true));
 for(size_t i=f.staging_size;i<staging.size();++i)assert(staging[i]==0);
 for(size_t i=8192;i<8448;++i)assert(staging[i]==0); // null slice + alignment gap remain initialized.
 auto old_reads=reads;assert(f.Upload(0)&&f.Upload(1)&&f.Upload(2)&&f.Upload(3)&&reads==old_reads);
 for(size_t i=0;i<4096;++i)assert(staging[i]==0); // GPU-image hit old L zero PRESERVED.
 assert(f.Probe(1)==staging.data());assert(f.Probe(0)!=staging.data());
 assert(f.Probe(2)==staging.data()+4096&&f.Probe(3)==staging.data()+8192);
 f.Copy();assert(copy_log.size()==3&&copy_log[0].buffer!=f.staging.buffer);
 assert(copy_log[1].buffer==f.staging.buffer&&copy_log[1].region.bufferOffset==4096);
 assert(copy_log[2].buffer==f.staging.buffer&&copy_log[2].region.bufferOffset==8192);
 gpu.reset();f.images[1].shared_pin.reset();f.presenter.graphics_sampled_shared_images.ClearLookup();
}
''',preamble=self.common(text))

    def test_actual_fresh_image_ci_capabilities_remapped_view_and_full_upload(self):
        text,gfx,body=self.setup()
        view='\n'.join(support.block(text,name) for name in ('VkImageView Gen5ResolveSampledView(',))
        self.execute(body+view+r'''
int main(){Fixture f;f.Add();assert(f.Prepare());auto&n=f.images[0];assert(n.linear_upload_pin&&!n.retained_hit&&!n.image);
 f.presenter.gen5_format_capabilities.supported=false;auto before=image_creates;
 assert(!f.MakeImage(0)&&image_creates==before&&!n.image); // No cache authority bypasses real CI admission.
 f.presenter.gen5_format_capabilities.supported=true;assert(f.MakeImage(0)&&image_creates==before+1);
 auto first=n.image;assert(last_view.format==n.format&&last_view.components.r==VK_COMPONENT_SWIZZLE_IDENTITY);
 auto descriptor=f.pixel_program.images[0];descriptor.descriptor[3]=0x800;VkImageView owned_view{};
 auto actual=Gen5ResolveSampledView(f.presenter.device,true,1,descriptor,n.image,n.format,n.aspect_mask,1,n.view,owned_view);
 assert(actual==owned_view&&actual!=n.view&&last_view.components.a==VK_COMPONENT_SWIZZLE_R);
 f.staging.buffer=H<VkBuffer>(1);auto old_barriers=barriers;f.Copy();assert(copies==1&&barriers==old_barriers+2);
 assert(copy_log.back().image==first&&copy_log.back().buffer==n.linear_upload_pin->ResourceValue().buffer);
 vkDestroyImageView(f.presenter.device,owned_view,nullptr);vkDestroyImageView(f.presenter.device,n.view,nullptr);
 vkDestroyImage(f.presenter.device,n.image,nullptr);n.image={};n.view={};n.memory={};
 // A later exact CPU-L cache hit still creates a DIFFERENT VkImage and copies
 // the whole current extent. It is never converted into retained_hit.
 n.linear_upload_pin.reset();n.upload_prepared=false;assert(f.Prepare()&&f.presenter.graphics_linear_hits==1);
 assert(f.MakeImage(0)&&n.image!=first&&!n.retained_hit&&image_creates==before+2);f.Copy();assert(copies==2);
 vkDestroyImageView(f.presenter.device,n.view,nullptr);vkDestroyImage(f.presenter.device,n.image,nullptr);n.image={};n.view={};n.memory={};
}
''',preamble=self.common(text))

    def test_actual_deferred_pin_and_exclusive_fallback_transfer_pending_retirement_and_teardown(self):
        text,gfx,body = self.setup()
        at=gfx.index('    std::vector<Gen5SharedGraphicsSampledPin> deferred_shared_pins;')
        reserve=gfx[at:gfx.index('#endif',at)]
        at=gfx.index('        owned.shared_sampled_pins =',at)
        moves=gfx[at:gfx.index('#endif',at)]
        at=gfx.index('        for (auto& image : images) {',at)
        transfer=support.block(gfx[at:],'        for (auto& image : images) {')
        clear=support.block(text,'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        destroy=support.block(text,'void DestroyPresenter(')
        teardown=destroy[destroy.index('    StopAsyncPipelineState('):destroy.index('    DestroyGen5ComputePipelineCache(')]
        self.assertLess(destroy.index('graphics_cpu_linear_uploads.ClearLookup()'),destroy.index('vkDestroyDevice('))
        self.assertLess(clear.index('vkFreeCommandBuffers('),clear.index('draw.linear_upload_pins.clear()'))
        self.assertLess(clear.index('for (auto view : draw.views)'),clear.index('draw.linear_upload_pins.clear()'))
        extra=r'''
bool gpu_pending{};
template<class...T>void DestroyNoop(T...){assert(device_alive&&!gpu_pending);}
#define vkDestroyFence DestroyNoop
#define vkDestroyDescriptorPool DestroyNoop
#define vkDestroyPipeline DestroyNoop
#define vkDestroyFramebuffer DestroyNoop
#define vkDestroyRenderPass DestroyNoop
#define vkDestroyPipelineLayout DestroyNoop
#define vkDestroyDescriptorSetLayout DestroyNoop
#define vkDestroyShaderModule DestroyNoop
#define vkDestroySampler DestroyNoop
VKAPI_ATTR void VKAPI_CALL vkFreeCommandBuffers(VkDevice,VkCommandPool,uint32_t,const VkCommandBuffer*){
 assert(device_alive&&!gpu_pending);events.push_back("command");}
void DestroyGen5RetiredCommands(int&){}
void StopAsyncPipelineState(Presenter&){events.push_back("stop");}
VkResult WaitForPresenterDeviceRetirement(Presenter&){gpu_pending=false;events.push_back("retired");return VK_SUCCESS;}
'''
        self.execute(body+extra+clear+r'''
void teardown(Presenter&presenter){
'''+teardown+r'''
 assert(!presenter.graphics_cpu_linear_uploads.LiveOwners());events.push_back("device");device_alive=false;
}
Gen5DeferredDrawResources Queue(Presenter&presenter,std::vector<NativeImage>&images,unsigned identity){
 bool deferred_submission=true;
'''+reserve+r'''
 assert(deferred_submission);Gen5DeferredDrawResources owned;
'''+moves+r'''
 owned.images.reserve(images.size());owned.sampled.reserve(images.size());
'''+transfer+r'''
 owned.command_buffer=H<VkCommandBuffer>(identity);owned.views.push_back(H<VkImageView>(identity+100));
 owned.descriptor_pools.push_back(H<VkDescriptorPool>(identity+200));return owned;
}
int main(){
 // Actual empty-owner guard does not allocate merely because the axis exists.
 {std::vector<NativeImage>images(1);bool deferred_submission=true;fail_new=true;const auto before=allocations_seen;
'''+reserve+r'''
  assert(deferred_submission&&fail_new&&allocations_seen==before);fail_new=false;}
 // Actual reserve failure retains BOTH local owner kinds for synchronous use.
 for(bool raw:{false,true}){Fixture f;f.Add();if(raw)f.presenter.graphics_cpu_linear_uploads=Gen5GraphicsLinearUploadCache(1,1);
  assert(f.Prepare());auto&images=f.images;bool deferred_submission=true;fail_new=true;
'''+reserve+r'''
  assert(!deferred_submission&&!fail_new);
  assert(raw?bool(images[0].linear_upload_buffer.buffer):bool(images[0].linear_upload_pin));}
 for(unsigned finish=0;finish<4;++finish){
  Presenter p;Fixture owner;owner.Add();assert(owner.Prepare());auto pin=owner.images[0].linear_upload_pin;
  auto source=owner.canonical.at(0x10000);auto buffer=pin->ResourceValue().buffer;auto before=buffer_destroys;
  for(unsigned i=0;i<15;++i){std::vector<NativeImage>images(1);images[0].linear_upload_pin=pin;
   images[0].image=H<VkImage>(1000+i);images[0].memory=H<VkDeviceMemory>(2000+i);images[0].view=H<VkImageView>(3000+i);
   p.deferred_draws.push_back(Queue(p,images,i+1));assert(!images[0].image&&!images[0].linear_upload_pin);
   assert(p.deferred_draws.back().images.size()==1&&p.deferred_draws.back().linear_upload_pins.size()==1);}
  Fixture raw;raw.Add(0x20000);raw.presenter.graphics_cpu_linear_uploads=Gen5GraphicsLinearUploadCache(1,1);assert(raw.Prepare());
  auto raw_buffer=raw.images[0].linear_upload_buffer.buffer;assert(raw_buffer);
  raw.images[0].image=H<VkImage>(1100);raw.images[0].memory=H<VkDeviceMemory>(2100);raw.images[0].view=H<VkImageView>(3100);
  p.deferred_draws.push_back(Queue(p,raw.images,16));assert(!raw.images[0].image&&!raw.images[0].linear_upload_buffer.buffer);
  assert(p.deferred_draws.size()==16&&p.deferred_draws.back().images.size()==1&&p.deferred_draws.back().linear_upload_buffers.size()==1);
  owner.images[0].linear_upload_pin.reset();owner.presenter.graphics_cpu_linear_uploads.ClearLookup();pin.reset();
  assert(buffer_destroys==before&&buffer_sizes.contains(I(buffer))&&buffer_sizes.contains(I(raw_buffer)));
  gpu_pending=true;std::array<VkCommandBuffer,16>commands{};for(unsigned i=0;i<16;++i)commands[i]=H<VkCommandBuffer>(i+1);
  auto plan=Gen5JointPublicationPlan<VkCommandBuffer,VkFence>::Build(true,true,commands,0,H<VkCommandBuffer>(17),H<VkFence>(18));assert(plan.Ready());
  auto release=[&](bool success){gpu_pending=false;for(auto&d:p.deferred_draws)d.shared_retired_success=success;ClearGen5DeferredDrawsAfterRetirement(p);};
  auto pending=Gen5SubmitJointPublication(plan,[]{return false;},[]{return Gen5JointPublicationCompletion::Rejected;},
   [](auto,auto){return Gen5JointPublicationCompletion::Pending;},release);
  assert(!pending.CanReleasePublication()&&p.deferred_draws.size()==16&&buffer_destroys==before);
  events.clear();
  if(finish==3){teardown(p);assert(events[0]=="stop"&&events[1]=="retired"&&events.back()=="device");device_alive=true;}
  else{auto completion=finish==0?Gen5JointPublicationCompletion::Retired:finish==1?Gen5JointPublicationCompletion::RetiredError:Gen5JointPublicationCompletion::DeviceLost;
   auto retired=Gen5SubmitJointPublication(plan,[]{return false;},[]{return Gen5JointPublicationCompletion::Rejected;},
    [&](auto,auto){return completion;},release);assert(retired.CanReleasePublication()&&retired.CanPublish()==(finish==0));}
  assert(p.deferred_draws.empty()&&buffer_destroys==before+2&&!buffer_sizes.contains(I(buffer))&&!buffer_sizes.contains(I(raw_buffer)));
 }
 assert(host_memory.empty());
}
''',preamble=self.common(text))

    def test_actual_default_off_exclusions_selector_and_whole_ps4_tokens(self):
        text,gfx,body = self.setup()
        gate=support.block(text,'bool Gen5GraphicsCpuLinearUploadEnabled(')
        self.execute(body+r'''
std::string g_pipeline_cache_title="PPSA28997";bool marker{};
bool Ps5TitleScopedDiagnosticEnabled(const char*s){assert(std::string(s)=="diag-ps5-graphics-cpu-linear-upload-scoped");return marker;}
'''+gate+r'''
int main(){assert(!Gen5GraphicsCpuLinearUploadEnabled());marker=true;assert(Gen5GraphicsCpuLinearUploadEnabled());
 g_pipeline_cache_title="PPSA02929";assert(!Gen5GraphicsCpuLinearUploadEnabled());
 for(unsigned mode=0;mode<14;++mode){Fixture f;f.Add();auto&n=f.images[0];auto&b=f.pixel_program.images[0];
  if(mode==0)f.presenter.graphics_cpu_linear_upload_diagnostic=false;if(mode==1)f.draw.native_raster_domain=false;
  if(mode==2)f.presenter.permanently_failed=true;if(mode==3)f.presenter.gen5_image_upload_cache_disabled=true;
  if(mode==4){f.presenter.gpu_detile_diagnostic=true;f.presenter.queue_supports_compute=true;
   auto&l=f.presenter.physical_properties.limits;l.maxComputeWorkGroupInvocations=l.maxComputeWorkGroupSize[0]=128;
   l.maxComputeWorkGroupCount[0]=l.maxComputeWorkGroupCount[1]=1;l.maxPerStageDescriptorStorageBuffers=l.maxDescriptorSetStorageBuffers=2;
   l.maxPushConstantsSize=28;l.maxStorageBufferRange=1u<<26;n.linear_size=4u*1024u*1024u;}
  if(mode==5)f.presenter.render_capture=true;
  if(mode==6)f.presenter.gpu_validation_scope.selected=true;if(mode==7)b.written=true;if(mode==8)b.atomic=true;
  if(mode==9)b.read=false;if(mode==10)n.aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT;if(mode==11)b.tile_mode=0;
  if(mode==12)n.pending_adopted=true;if(mode==13)n.linear_size=4095;
  auto before=reads;assert(f.Prepare()&&reads==before&&!n.upload_prepared&&!n.linear_upload_pin&&!n.linear_upload_buffer.buffer);
  if(mode<=6)assert(f.staging_size==777&&n.staging_offset==123);
 }
 Fixture small;small.Add();small.presenter.gpu_detile_diagnostic=true;
 // A global marker with no actual potential GPU producer is not a capture.
 assert(small.Prepare()&&small.images[0].linear_upload_pin);
}
''',preamble=self.common(text))
        self.assertEqual(hashlib.sha256(BASELINE.read_bytes()).hexdigest(),BASELINE_SHA)
        compiler,env,msvc=support.compiler_command();tokens=[]
        with tempfile.TemporaryDirectory(prefix='lsx4-cpu-linear-ps4-') as directory:
            cpp=Path(directory)/'compare.cpp'
            for path in (BASELINE,SOURCE):
                source=re.sub(r'^\s*#include[^\n]*','',path.read_text(),flags=re.M)
                cpp.write_text('#define __ANDROID__ 1\n'+source.replace('__LINE__','TEST_SOURCE_LINE'))
                result=subprocess.run(compiler+(['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]),cwd=directory,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]',result.stdout))
        self.assertEqual(tokens[0],tokens[1],'CPU-linear adapter changed PS4 body tokens')

    def test_actual_exact_source_scratch_warm_hits_mixed_sizes_and_same_source_fallbacks(self):
        text,gfx,body = self.setup()
        self.execute(body+r'''
int main(){
 // First MISS transfers exact S to its immutable owner. Second HIT warms the
 // dedicated source scratch. Third and later HITs must not allocate/free S.
 {Fixture f;f.Add();f.read_order.reserve(128);assert(f.Prepare());auto&n=f.images[0];
  auto immutable=n.linear_upload_pin;assert(immutable&&!f.presenter.graphics_linear_source_scratch.RetainedBytes());
  n.linear_upload_pin.reset();n.upload_prepared=false;assert(f.Prepare());
  assert(f.presenter.graphics_linear_source_scratch.RetainedBytes()==n.guest_size);
  const auto allocations_before=allocations_seen,creates_before=buffer_creates,converts_before=converted;
  const auto reads_before=reads;fail_new=true;
  for(unsigned iteration=0;iteration<64;++iteration){
   n.linear_upload_pin.reset();n.upload_prepared=false;assert(f.Prepare());
   assert(n.linear_upload_pin.get()==immutable.get()&&!n.prepared_source&&!n.linear_upload_buffer.buffer);
  }
  assert(fail_new&&allocations_seen==allocations_before&&buffer_creates==creates_before&&converted==converts_before);
  assert(reads==reads_before+64&&f.presenter.graphics_linear_hits==65);fail_new=false;
  // Reused allocation is not reused content: a changed LAST source byte must
  // produce a new immutable L owner, keeping the older pinned S/L unchanged.
  const auto old_last=immutable->Source().back();f.canonical.at(0x10000).back()^=1;
  n.linear_upload_pin.reset();n.upload_prepared=false;assert(f.Prepare());
  assert(n.linear_upload_pin.get()!=immutable.get()&&immutable->Source().back()==old_last);
  assert(n.linear_upload_pin->Source().back()==uint8_t(old_last^1));
  // Partial failed read cannot become a cache HIT or a prepared upload.
  n.linear_upload_pin.reset();n.upload_prepared=false;f.read_ok=false;
  const auto hits=f.presenter.graphics_linear_hits;assert(!f.Prepare());
  assert(f.presenter.graphics_linear_hits==hits&&!n.upload_prepared&&!n.prepared_source);
  f.read_ok=true;assert(f.Prepare()&&f.presenter.graphics_linear_hits==hits+1);
 }
 // Different exact sizes may replace the one-slot scratch; they may never
 // retain a larger allocation while charging only the smaller source bytes.
 {Fixture f;f.Add(0x10000);f.Add(0x20000);auto&wide=f.images[1];auto&binding=f.pixel_program.images[1];
  binding.width=64;wide.element_width=64;wide.linear_size=64u*32u*4u;
  wide.guest_size=Gen5GuestImageStorageBytes(64,32,27,4);auto&s=f.canonical.at(0x20000);
  s.resize(wide.guest_size);for(size_t i=0;i<s.size();++i)s[i]=uint8_t(i*23);
  f.read_order.reserve(32);assert(f.Prepare());
  assert(f.images[0].linear_upload_pin&&wide.linear_upload_pin);
  assert(f.images[0].linear_upload_pin->SourceBytes()==f.images[0].guest_size&&wide.linear_upload_pin->SourceBytes()==wide.guest_size);
  for(auto&image:f.images){image.linear_upload_pin.reset();image.upload_prepared=false;}
  auto before=reads;assert(f.Prepare()&&reads==before+2&&f.presenter.graphics_linear_hits==2);
  // Changed geometry keeps the old immutable shape alive and makes a new
  // exact-size source after the same one full read, not a shape-only hit.
  auto old_wide=wide.linear_upload_pin;wide.linear_upload_pin.reset();wide.upload_prepared=false;
  for(auto&image:f.images){image.linear_upload_pin.reset();image.upload_prepared=false;}
  binding.width=96;wide.element_width=96;wide.linear_size=96u*32u*4u;
  wide.guest_size=Gen5GuestImageStorageBytes(96,32,27,4);s.resize(wide.guest_size,0x72);
  before=reads;assert(f.Prepare()&&reads==before+2&&wide.linear_upload_pin.get()!=old_wide.get());
  assert(wide.linear_upload_pin->SourceBytes()==wide.guest_size&&old_wide->LinearBytes()==64u*32u*4u);
 }
 // Cold scratch allocation failure happens BEFORE ReadAll. It must preserve
 // the old path, which then performs its one full current read normally.
 {Fixture f;f.Add();auto before=reads;fail_new=true;assert(f.Prepare()&&!fail_new&&reads==before);
  auto&n=f.images[0];assert(!n.upload_prepared&&!n.prepared_source&&!n.linear_upload_pin);
  std::vector<uint8_t>staging(f.staging_size,0xD7);f.staging.map=staging.data();
  assert(f.Upload(0)&&reads==before+1);
 }
 // On every post-read optional failure the exact lease is promoted BEFORE
 // losing its scope. The old fallback sees precisely that S even if canonical
 // bytes change meanwhile; no stale loan and no second ReadAll is allowed.
 for(unsigned fault:{1u,2u,3u,4u,5u,6u}){Fixture f;f.Add();f.read_order.reserve(4);
  if(fault<=4)buffer_failure=fault;if(fault==5)convert_ok=false;if(fault==6)throw_convert=true;
  const auto source=f.canonical.at(0x10000);auto before=reads;assert(f.Prepare()&&reads==before+1);convert_ok=true;
  auto&n=f.images[0];assert(!n.upload_prepared&&n.prepared_source&&!n.linear_upload_pin&&!n.linear_upload_buffer.buffer);
  auto*exact=n.prepared_source.get();assert(std::equal(source.begin(),source.end(),exact));
  f.canonical.at(0x10000).back()^=0x55;std::vector<uint8_t>staging(f.staging_size,0xD7);f.staging.map=staging.data();
  assert(f.Upload(0)&&reads==before+1&&n.prepared_source.get()==exact);
  std::vector<uint8_t>expected(n.linear_size);assert(ActualTransform(true,source,expected,27,32,32,4,true));
  assert(std::equal(expected.begin(),expected.end(),staging.begin()+n.staging_offset));
 }
 // A valid cached source can exceed the conservative per-draw charge after
 // repeated borrowing. Fifth borrow must fall back WITH its just-read S.
 {Fixture f;f.Add();f.read_order.reserve(16);requirements_extra=31u*1024u*1024u-4096u;
  assert(f.Prepare());requirements_extra=64;auto original=f.images[0].linear_upload_pin;
  assert(original->AllocationBytes()==31u*1024u*1024u);
  f.images[0].linear_upload_pin.reset();f.images[0].upload_prepared=false;
  for(unsigned i=0;i<4;++i)f.Add(0x10000);auto before=reads;assert(f.Prepare()&&reads==before+5);
  for(unsigned i=0;i<4;++i)assert(f.images[i].linear_upload_pin.get()==original.get()&&f.images[i].upload_prepared);
  auto&last=f.images[4];assert(!last.upload_prepared&&!last.linear_upload_pin&&last.prepared_source);
  assert(last.staging_offset!=SIZE_MAX&&f.presenter.graphics_linear_hits==5);
  const auto source=f.canonical.at(0x10000);auto*exact=last.prepared_source.get();f.canonical.at(0x10000).back()^=0x66;
  std::vector<uint8_t>staging(f.staging_size,0xD7);f.staging.map=staging.data();
  assert(f.Upload(4)&&reads==before+5&&last.prepared_source.get()==exact);
  std::vector<uint8_t>expected(last.linear_size);assert(ActualTransform(true,source,expected,27,32,32,4,true));
  assert(std::equal(expected.begin(),expected.end(),staging.begin()+last.staging_offset));
 }
 assert(host_memory.empty());
}
''',preamble=self.common(text))

    def test_actual_allocation_pool_reconvert_seal_refusal_off_and_real_retirement(self):
        text,gfx,body = self.setup()
        refresh = support.block(text,'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        at = refresh.index('    presenter.graphics_cpu_linear_upload_diagnostic =')
        selected = refresh[at:refresh.index('#endif',at)]
        clear = support.block(text,'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        extra = r'''
bool selected=true,gpu_pending{};
bool Gen5GraphicsCpuLinearUploadEnabled(){return selected;}
void RefreshLinear(Presenter&presenter){
''' + selected + r'''
}
template<class...T>void DestroyNoop(T...){assert(device_alive&&!gpu_pending);}
#define vkDestroyFence DestroyNoop
#define vkDestroyDescriptorPool DestroyNoop
#define vkDestroyPipeline DestroyNoop
#define vkDestroyFramebuffer DestroyNoop
#define vkDestroyRenderPass DestroyNoop
#define vkDestroyPipelineLayout DestroyNoop
#define vkDestroyDescriptorSetLayout DestroyNoop
#define vkDestroyShaderModule DestroyNoop
#define vkDestroySampler DestroyNoop
VKAPI_ATTR void VKAPI_CALL vkFreeCommandBuffers(VkDevice,VkCommandPool,uint32_t,const VkCommandBuffer*){
 assert(device_alive&&!gpu_pending);events.push_back("command");}
'''
        self.execute(body+extra+clear+r'''
int main(){
 const auto domain=[](const Presenter&p){return Gen5CpuLinearAllocationDomainKey{
  reinterpret_cast<std::uintptr_t>(p.device),p.graphics_pipeline_device_generation,VK_BUFFER_USAGE_TRANSFER_SRC_BIT};};
 // Real preparation seals a CPU-produced immutable payload. The exact buffer
 // becomes allocation-only reusable ONLY after its LAST consumer releases it.
 {Fixture f;f.Add();RefreshLinear(f.presenter);assert(f.presenter.graphics_linear_allocation_pool.Snapshot().open);
  assert(f.Prepare());auto&n=f.images[0];auto borrower=n.linear_upload_pin;auto raw=borrower->ResourceValue().buffer;
  auto allocation=borrower->AllocationBytes();auto before_destroy=buffer_destroys;
  n.linear_upload_pin.reset();n.upload_prepared=false;f.presenter.graphics_cpu_linear_uploads.ClearLookup();
  assert(!f.presenter.graphics_linear_allocation_pool.Snapshot().entries);
  assert(!f.presenter.graphics_linear_allocation_pool.Take(domain(f.presenter),n.linear_size,allocation));
  borrower.reset();assert(buffer_destroys==before_destroy&&f.presenter.graphics_linear_allocation_pool.Snapshot().entries==1);
  // Old L is NOT content authority: a changed full fresh S requires another
  // complete ACTUAL transform after allocation checkout, before a new Seal.
  f.canonical.at(0x10000).front()^=0x31;f.canonical.at(0x10000).back()^=0x77;
  auto source=f.canonical.at(0x10000);auto before_reads=reads,before_creates=buffer_creates,before_convert=converted;
  assert(f.Prepare()&&reads==before_reads+1&&converted==before_convert+1&&buffer_creates==before_creates);
  assert(n.linear_upload_pin&&n.linear_upload_pin->ResourceValue().buffer==raw&&!n.retained_hit);
  assert(std::equal(source.begin(),source.end(),n.linear_upload_pin->Source().begin()));
  std::vector<uint8_t>expected(n.linear_size);assert(ActualTransform(true,source,expected,27,32,32,4,true));
  assert(std::equal(expected.begin(),expected.end(),f.Probe(0)));
  assert(f.presenter.graphics_linear_allocation_pool.Snapshot().hits==1);
  // Refused Seal keeps the checked-out complete private L as local fallback;
  // it cannot disappear into the cache or pool while this draw will read it.
  n.linear_upload_pin.reset();n.upload_prepared=false;f.presenter.graphics_cpu_linear_uploads.ClearLookup();
  assert(f.presenter.graphics_linear_allocation_pool.Snapshot().entries==1);
  f.presenter.graphics_cpu_linear_uploads=Gen5GraphicsLinearUploadCache(1,1);
  before_reads=reads;before_creates=buffer_creates;assert(f.Prepare()&&reads==before_reads+1&&buffer_creates==before_creates);
  assert(n.upload_prepared&&!n.linear_upload_pin&&n.linear_upload_buffer.buffer==raw);
  assert(!f.presenter.graphics_linear_allocation_pool.Snapshot().entries&&!f.presenter.graphics_cpu_linear_uploads.LiveOwners());
  f.staging.buffer=H<VkBuffer>(1);f.Copy();assert(copy_log.back().buffer==raw);
  assert(buffer_destroys==before_destroy);f.FreeLocal();assert(buffer_destroys==before_destroy+1);
 }
 // The ACTUAL refresh block closes the old pool BEFORE clearing lookup pins.
 // Reopening creates a different domain state even with the same device/gen;
 // old queued readers never refill the newly opened pool on late release.
 {Fixture f;f.Add();RefreshLinear(f.presenter);assert(f.Prepare());auto&n=f.images[0];
  auto old=n.linear_upload_pin;auto before=buffer_destroys;n.linear_upload_pin.reset();n.upload_prepared=false;
  selected=false;RefreshLinear(f.presenter);
  assert(!f.presenter.graphics_cpu_linear_upload_diagnostic&&!f.presenter.graphics_linear_allocation_pool.Snapshot().open);
  assert(!f.presenter.graphics_cpu_linear_uploads.CachedEntries()&&buffer_destroys==before);
  selected=true;RefreshLinear(f.presenter);assert(f.presenter.graphics_linear_allocation_pool.Snapshot().open);
  old.reset();assert(buffer_destroys==before+1&&!f.presenter.graphics_linear_allocation_pool.Snapshot().entries);
  assert(f.Prepare());selected=false;RefreshLinear(f.presenter);n.linear_upload_pin.reset();
  assert(!f.presenter.graphics_linear_allocation_pool.Snapshot().entries);
 }
 selected=true;
 // Pins queued by the old draw owner survive Pending. Actual deferred cleanup
 // may return an allocation only after the existing real-retirement callback.
 for(unsigned finish=0;finish<4;++finish){Fixture f;f.Add();RefreshLinear(f.presenter);assert(f.Prepare());
  auto&p=f.presenter;auto&n=f.images[0];auto raw=n.linear_upload_pin->ResourceValue().buffer;auto before=buffer_destroys;
  Gen5DeferredDrawResources draw;draw.command_buffer=H<VkCommandBuffer>(91);
  draw.linear_upload_pins.push_back(std::move(n.linear_upload_pin));p.deferred_draws.push_back(std::move(draw));
  p.graphics_cpu_linear_uploads.ClearLookup();assert(!p.graphics_linear_allocation_pool.Snapshot().entries&&buffer_destroys==before);
  gpu_pending=true;const std::array commands{H<VkCommandBuffer>(91)};
  const auto plan=Gen5JointPublicationPlan<VkCommandBuffer,VkFence>::Build(true,true,commands,0,H<VkCommandBuffer>(92),H<VkFence>(93));assert(plan.Ready());
  auto release=[&](bool success){gpu_pending=false;for(auto&owned:p.deferred_draws)owned.shared_retired_success=success;
   ClearGen5DeferredDrawsAfterRetirement(p);};
  auto pending=Gen5SubmitJointPublication(plan,[]{return false;},[]{return Gen5JointPublicationCompletion::Rejected;},
   [](auto,auto){return Gen5JointPublicationCompletion::Pending;},release);
  assert(!pending.CanReleasePublication()&&p.deferred_draws.size()==1&&buffer_destroys==before);
  assert(buffer_sizes.contains(I(raw))&&!p.graphics_linear_allocation_pool.Snapshot().entries);
  if(finish==2)p.permanently_failed=true;
  if(finish==3){selected=false;RefreshLinear(p);selected=true;}
  auto completion=finish==0?Gen5JointPublicationCompletion::Retired:
   finish==2?Gen5JointPublicationCompletion::DeviceLost:Gen5JointPublicationCompletion::RetiredError;
  auto done=Gen5SubmitJointPublication(plan,[]{return false;},[]{return Gen5JointPublicationCompletion::Rejected;},
   [&](auto,auto){return completion;},release);
  assert(done.CanReleasePublication()&&done.CanPublish()==(finish==0)&&p.deferred_draws.empty());
  if(finish<2){assert(buffer_destroys==before&&p.graphics_linear_allocation_pool.Snapshot().entries==1);
   p.graphics_linear_allocation_pool.CloseAndDrain();assert(buffer_destroys==before+1);}
  else assert(buffer_destroys==before+1&&!p.graphics_linear_allocation_pool.Snapshot().entries);
 }
 assert(host_memory.empty());
}
''',preamble=self.common(text))


if __name__=='__main__':
    unittest.main()

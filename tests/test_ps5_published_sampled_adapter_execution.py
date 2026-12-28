"""Execute actual final-publication/creation/consumer adapters with Vulkan doubles.

No device helpers or GPU execution.  The production converter, canonical writes,
cache, owner moves and real submit/wait control flow execute on the host.
"""
from pathlib import Path
import hashlib
import re
import subprocess
import tempfile
import unittest
from unittest import mock
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_shared_sampled_pins_adapter_execution as shared
from tests import test_ps5_joint_publication_wiring_execution as joint
from tests import test_ps5_cpu_linear_upload_adapter_execution as linear

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
CHECKPOINT = '0683af211218c456d8d6a707115bf050206be07cb838a7f459834c5c3b6efd84'


class PublishedSampledAdapter(unittest.TestCase):
    execute = shared.SharedSampledPinsAdapter.execute

    def source(self):
        text = SOURCE.read_text()
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), CHECKPOINT)
        return text

    def creation_types(self, text, code):
        code = code.replace('#include "gen5_shared_sampled_cache.h"',
                            '#include "gen5_shared_sampled_cache.h"\n#include "gen5_published_sampled_image.h"', 1)
        if 'struct Gen5PublishedSampledCreation {' not in code:
            at = code.index('struct Gen5RetainedImage {') if 'struct Gen5RetainedImage {' in code else code.index('struct Gen5RetainedImage{')
            types = '\n'.join(support.block(text, n) + ';' for n in (
                'struct Gen5PublishedSampledCreation {', 'struct Gen5PublishedColorSources {'))
            code = code[:at] + types + '\n' + code[at:]
        return code

    def graphics(self, text):



        start = text.index('bool ExecuteVulkanGen5Graphics(')
        return text[start:text.index('std::uint64_t GetVulkanPresentCount()', start)]

    def test_actual_target_combined_ci_fallback_identity_and_private_failure_cleanup(self):
        text = self.source(); gfx = self.graphics(text)
        common = self.creation_types(text, shared.SharedSampledPinsAdapter().common(text))
        common = common.replace('bool supported=true;', 'bool supported=true;bool reject_combined{};')
        common = common.replace('Result ImageProperties(VkPhysicalDevice,Query)', 'Result ImageProperties(VkPhysicalDevice,Query query)')
        common = common.replace('r.result=supported?VK_SUCCESS:VK_ERROR_FORMAT_NOT_SUPPORTED;',
            'r.result=(supported&&!(reject_combined&&(query.usage&VK_IMAGE_USAGE_SAMPLED_BIT)&&'
            '(query.usage&VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT)))?VK_SUCCESS:VK_ERROR_FORMAT_NOT_SUPPORTED;')
        create_stub = support.block(common, 'VKAPI_ATTR VkResult VKAPI_CALL vkCreateImage(')
        common = common.replace(create_stub, r'''
unsigned create_failure{};std::vector<VkImageCreateInfo> create_log;
VKAPI_ATTR VkResult VKAPI_CALL vkCreateImage(VkDevice,const VkImageCreateInfo*p,const VkAllocationCallbacks*,VkImage*out){
 create_log.push_back(*p);++image_creates;
 if((p->usage&VK_IMAGE_USAGE_SAMPLED_BIT)&&(p->usage&VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT)){
  if(create_failure==1)return VK_ERROR_OUT_OF_HOST_MEMORY;
  if(create_failure==2)return VK_ERROR_DEVICE_LOST;
 }
 *out=H<VkImage>(next_image++);return VK_SUCCESS;}
''')
        bind = support.block(common, 'VKAPI_ATTR VkResult VKAPI_CALL vkBindImageMemory(')
        common = common.replace(bind, r'''
VKAPI_ATTR VkResult VKAPI_CALL vkBindImageMemory(VkDevice,VkImage,VkDeviceMemory,VkDeviceSize){
 return create_failure==3&&(create_log.back().usage&VK_IMAGE_USAGE_SAMPLED_BIT)?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;}
''', 1)
        view = support.block(common, 'VKAPI_ATTR VkResult VKAPI_CALL vkCreateImageView(')
        common = common.replace(view, r'''
VKAPI_ATTR VkResult VKAPI_CALL vkCreateImageView(VkDevice,const VkImageViewCreateInfo*p,const VkAllocationCallbacks*,VkImageView*out){
 if(create_failure==4&&(create_log.back().usage&VK_IMAGE_USAGE_SAMPLED_BIT))return VK_ERROR_OUT_OF_HOST_MEMORY;
 last_view=*p;*out=H<VkImageView>(next_image++);return VK_SUCCESS;}
''', 1)
        image = support.block(gfx, '    struct NativeImage {') + ';\n'
        helpers = '\n'.join(support.block(text, n) for n in (
            'VkImageType Gen5ComputeImageType(', 'VkImageViewType Gen5ComputeImageViewType(',
            'bool Gen5ImageFormatFeaturesSupported('))
        create = support.block(gfx, '    const auto create_image =') + ';\n'
        target = support.block(gfx, '    const auto create_color_target =') + ';\n'
        at = gfx.rfind('            for(unsigned slot=0;slot<color_count;++slot)', 0,
                       gfx.index('pending_colors.slots[slot]={color.address'))
        handoff = support.block(gfx[at:], '            for(unsigned slot=0;slot<color_count;++slot)')
        at = gfx.index('            const auto& pending=pending_colors.slots[slot];')
        adopt = gfx[at:gfx.index('            continue;', at) + len('            continue;')]
        pending_types = '\n'.join(support.block(text, n) + ';' for n in (
            'struct Gen5PendingColor {', 'struct Gen5PendingColors {'))
        common = common.replace('bool pending_image_pool_diagnostic{},render_capture{}',
            'struct Validation{bool selects{};bool Selects(uint64_t,uint64_t)const{return selects;}}gpu_validation_scope;'
            'bool pending_image_pool_diagnostic{},render_capture{}')
        self.execute(image + pending_types + helpers + r'''
bool AgcDepthRangesOverlap(uint64_t a,size_t n,uint64_t b,size_t m){return n&&m&&a<b+m&&b<a+n;}
int main(){
 constexpr auto old_usage=VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
 for(unsigned scenario=0;scenario<12;++scenario){
  Presenter presenter;presenter.graphics_cpu_linear_upload_diagnostic=scenario!=1;
  presenter.graphics_sampled_shared_pins_diagnostic=scenario!=2;
  presenter.gen5_format_capabilities.reject_combined=scenario==3;
  presenter.gpu_validation_scope.selects=scenario==6;
  create_failure=scenario==4?1:scenario==5?2:scenario==10?3:scenario==11?4:0;create_log.clear();
  struct Color{uint64_t address=0x10000;unsigned tile=27;};
  struct Draw{uint64_t vertex_shader_address=1,pixel_shader_address=2;struct{std::array<Color,8>slots;}color_targets;}draw;
  std::array<NativeImage,8>color_images;auto&native=color_images[0];native.format=VK_FORMAT_R8G8B8A8_UNORM;
  native.element_bytes=4;native.linear_size=128*64*4;native.guest_size=65536;
  unsigned render_width=128,render_height=64,color_count=1,color_mask=1;bool defer_colors=scenario!=7,reuse_images=false;
  std::array<unsigned,2>depth_bytes{};std::array<uint64_t,2>depth_addresses{};
  std::array<std::vector<uint8_t>,2>depth_guest_snapshots;std::vector<uint8_t>depth_htile_snapshot;
  struct{uint64_t htile_address{};}depth_attachment;
  if(scenario==8){depth_bytes[0]=4;depth_addresses[0]=0x10000;depth_guest_snapshots[0].resize(65536);}
  if(scenario==9){color_count=2;color_mask=3;draw.color_targets.slots[1].address=0x10100;color_images[1].guest_size=65536;}
  VkResult image_create_failure=VK_SUCCESS;
''' + create + target + r'''
  const auto before=destroyed_images;const bool ok=create_color_target(native,draw.color_targets.slots[0],false);
  assert(ok==(scenario!=5));
  if(scenario==0){assert(create_log.size()==1&&create_log[0].usage==(old_usage|VK_IMAGE_USAGE_SAMPLED_BIT));
   auto&receipt=native.published_sampled_creation;assert(receipt.admitted&&receipt.generation==1);
   assert(receipt.image.extent.width==128&&receipt.image.extent.height==64&&receipt.view.image==native.image);
   assert(receipt.view.components.r==VK_COMPONENT_SWIZZLE_IDENTITY&&receipt.view.components.a==VK_COMPONENT_SWIZZLE_IDENTITY);
   assert(presenter.graphics_published_sampled_creations==1);
   Gen5PendingColors pending_colors;
''' + handoff + r'''
   assert(native.pending_adopted&&pending_colors.slots[0].image==native.image);
   assert(pending_colors.slots[0].sampled_creation.admitted&&pending_colors.slots[0].sampled_creation.view.image==native.image);
   NativeImage adopted;
   for(unsigned slot=0;slot<1;++slot){auto&image=adopted;
''' + adopt + r'''
   }
   assert(adopted.pending_adopted&&adopted.retained_hit&&adopted.image==native.image);
   assert(adopted.published_sampled_creation.admitted&&adopted.published_sampled_creation.generation==1);
  }else if(scenario==5){assert(presenter.permanently_failed&&create_log.size()==1&&!native.image&&!native.memory&&!native.view);}
  else {assert(!native.published_sampled_creation.admitted&&presenter.graphics_published_sampled_creations==0);
   assert(create_log.back().usage==old_usage);assert(create_log.size()==unsigned(scenario==4||scenario>=10?2:1));}
  assert(destroyed_images==before+unsigned(scenario>=10)); // Only failed PRIVATE partial creations are destroyed.
  if(native.view)vkDestroyImageView(presenter.device,native.view,nullptr);
  if(native.image)vkDestroyImage(presenter.device,native.image,nullptr);
  if(native.memory)vkFreeMemory(presenter.device,native.memory,nullptr);
 }
}
''', common)

    def publisher(self, text):
        cpp = joint.JointPublicationWiring().publisher_fixture()
        cpp = self.creation_types(text, cpp)
        if 'bool published_sampled_seed' not in support.block(cpp, 'struct Gen5RetainedImage'):
            old = support.block(cpp, 'struct Gen5RetainedImage')
            cpp = cpp.replace(old, old[:-1] + 'bool published_sampled_seed{};}', 1)


        for name in ('struct Gen5PublishedSampledCreation {', 'struct Gen5PublishedColorSources {'):
            definition = support.block(text, name) + ';\n'
            if definition in cpp:
                cpp = cpp.replace(definition, '', 1)
            at = cpp.index('struct Gen5PendingColor {')
            cpp = cpp[:at] + definition + cpp[at:]
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#define VK_NO_PROTOTYPES 1\n#include "gen5_published_sampled_image.h"\n' + cpp
        extra = r'''
std::vector<unsigned> dropped_images,returned_images;
bool pool_accept{},capture_oom{},adopt_oom{},arm_adopt_oom{};unsigned fail_write_at{},write_seen{};
void* operator new(size_t n){if(adopt_oom){adopt_oom=false;throw std::bad_alloc();}
 if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}void operator delete(void*p,size_t)noexcept{std::free(p);}
void* operator new[](size_t n,const std::nothrow_t&)noexcept{return capture_oom?nullptr:std::malloc(n?n:1);}
void operator delete[](void*p,const std::nothrow_t&)noexcept{std::free(p);}
struct PublishedPool{template<class K,class R,class D>bool Return(const K&,R&r,size_t,bool,D){
 assert(retired&&!inflight);returned_images.push_back(I(r.image));if(pool_accept){r={};return true;}return false;}};
'''
        at = cpp.index('struct Presenter {'); cpp = cpp[:at] + extra + cpp[at:]
        presenter = support.block(cpp, 'struct Presenter {')
        cpp = cpp.replace(presenter, presenter[:-1] +
                          'bool pending_image_pool_diagnostic=true;PublishedPool retired_graphics_images;}', 1)


        cpp = cpp.replace('address==1000', 'address==0x10000')

        stub = support.block(cpp, 'template<class...T>void ImageBarrier(')
        cpp = cpp.replace(stub, 'void ImageBarrier(VkCommandBuffer,VkImage,VkImageLayout,VkImageLayout,VkAccessFlags,VkAccessFlags,VkPipelineStageFlags,VkPipelineStageFlags,uint32_t=1,uint32_t=VK_IMAGE_ASPECT_COLOR_BIT);')
        barrier = support.block(cpp, 'void vkCmdPipelineBarrier(')
        cpp = cpp.replace(barrier, r'''
VkImageLayout color_layout=VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;
unsigned general_recorded{},general_executed{};
void vkCmdPipelineBarrier(VkCommandBuffer cb,VkPipelineStageFlags from,VkPipelineStageFlags to,
 VkDependencyFlags,uint32_t n,const VkMemoryBarrier*b,uint32_t,const VkBufferMemoryBarrier*,uint32_t ni,const VkImageMemoryBarrier*images){
 if(n&&to==VK_PIPELINE_STAGE_HOST_BIT&&recorded_compute)assert((from&VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT)&&(b->srcAccessMask&VK_ACCESS_SHADER_WRITE_BIT));
 for(unsigned i=0;i<ni;++i){auto image=images[i];if(I(image.image)==100){
  if(image.newLayout==VK_IMAGE_LAYOUT_GENERAL){++general_recorded;assert(image.srcAccessMask==VK_ACCESS_TRANSFER_READ_BIT&&image.dstAccessMask==VK_ACCESS_SHADER_READ_BIT);
   assert(from==VK_PIPELINE_STAGE_TRANSFER_BIT&&to==VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT);}
  ops[I(cb)].push_back([=]{assert(inflight);color_layout=image.newLayout;if(color_layout==VK_IMAGE_LAYOUT_GENERAL)++general_executed;});}}
}
''', 1)
        image_barrier = support.block(text, 'void ImageBarrier(')
        image_barrier = image_barrier.replace(' = 1u', '').replace(' = VK_IMAGE_ASPECT_COLOR_BIT', '')
        pos = cpp.index('class SlowSubmitReport'); cpp = cpp[:pos] + image_barrier + '\n' + cpp[pos:]
        destroy = support.block(cpp, 'VKAPI_ATTR void VKAPI_CALL vkDestroyImage(')
        cpp = cpp.replace(destroy, r'''
VKAPI_ATTR void VKAPI_CALL vkDestroyImage(VkDevice,VkImage image,const VkAllocationCallbacks*){
 assert(!inflight);if(image)dropped_images.push_back(I(image));}
''', 1)
        write = support.block(cpp, 'bool write(void*')
        cpp = cpp.replace(write, r'''
bool write(void*,uint64_t address,const void*input,size_t size){
 assert(retired&&!inflight);++write_count;++write_seen;order.push_back(5);
 const auto*begin=static_cast<const uint8_t*>(input);
 if(fail_write_at==write_seen){if(address==0x10000)published_color.assign(begin,begin+size/2);return false;}
 if(address==3000){++htile_count;assert(size==8&&published_color.size()&&published_depth.size()&&published_stencil.size());
  uint32_t word{};std::memcpy(&word,begin,4);assert(word==0x11223344);adopt_oom=arm_adopt_oom;return true;}
 auto&out=address==0x10000?published_color:address==2000?published_depth:published_stencil;
 out.assign(begin,begin+size);return true;}
''', 1)

        cpp += '\nstd::atomic<bool>g_pending_colors_active{true};\n'
        cpp += '\nstd::array<std::shared_ptr<const void>,3> g_pending_depth_mapping_pins;\n'
        if 'constexpr int ANDROID_LOG_INFO=' not in cpp:
            cpp += '\nconstexpr int ANDROID_LOG_INFO=4;\n'
        cpp += '\n'.join(support.block(text, n) for n in (
            'void DropGen5PendingColorsLocked(', 'void ReleaseGen5PendingColorsLocked('))
        return cpp

    def test_actual_final_release_same_fence_canonical_padding_and_all_failure_ownership(self):
        text = self.source(); cpp = self.publisher(text)
        self.execute(cpp + r'''
void setup(Presenter&p,unsigned scenario){
 mode=0;next_id=1;creates=submits=dispatches=color_cpu=read_count=write_count=htile_count=0;
 owners=cache_returns=buffer_returns=allocates=maps=binds=fence_creates=cb_creates=begins=ends=pools=sets=waits=queue_idles=0;
 inflight=retired=recorded_compute=false;write_seen=fail_write_at=general_recorded=general_executed=0;
 capture_oom=adopt_oom=arm_adopt_oom=false;pool_accept=false;dropped_images.clear();returned_images.clear();
 order.clear();published_color.clear();published_depth.clear();published_stencil.clear();submitted_order.clear();
 for(auto&op:ops)op.clear();for(auto&a:allocations)a.clear();drain_results.clear();drain_index=0;
 p.graphics_cpu_linear_upload_diagnostic=scenario!=1;p.graphics_sampled_shared_pins_diagnostic=true;
 p.pending_retile_diagnostic=scenario!=2;p.pending_retile_verification.remaining=0;
 p.pending_padding_direct_diagnostic=scenario==3;p.pending_padding_direct_verification.remaining=0;
 auto&l=p.physical_properties.limits;l.maxComputeWorkGroupInvocations=l.maxComputeWorkGroupSize[0]=128;
 l.maxComputeWorkGroupCount[0]=l.maxComputeWorkGroupCount[1]=65535;l.maxPerStageDescriptorStorageBuffers=l.maxDescriptorSetStorageBuffers=2;
 l.maxPushConstantsSize=32;l.minStorageBufferOffsetAlignment=256;l.maxStorageBufferRange=128u*1024u*1024u;
 g_pending_colors={};auto&pending=g_pending_colors;pending.active=pending.dirty=true;pending.device=p.device;
 pending.mask=1;pending.width=640;pending.height=360;pending.publishes=7;
 auto&c=pending.slots[0];c.address=0x10000;c.image=H<VkImage>(100);c.memory=H<VkDeviceMemory>(101);c.view=H<VkImageView>(102);
 c.tile=27;c.element_bytes=4;c.linear_size=640*360*4;c.guest_size=Gen5GuestImageStorageBytes(640,360,27,4);
 c.allocation_bytes=c.guest_size;c.allocation_pool_eligible=true;
 constexpr auto usage=VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
 c.sampled_creation.image={VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,nullptr,0,VK_IMAGE_TYPE_2D,VK_FORMAT_R8G8B8A8_UNORM,
  {640,360,1},1,1,VK_SAMPLE_COUNT_1_BIT,VK_IMAGE_TILING_OPTIMAL,usage,VK_SHARING_MODE_EXCLUSIVE,0,nullptr,VK_IMAGE_LAYOUT_UNDEFINED};
 c.sampled_creation.view={VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,nullptr,0,c.image,VK_IMAGE_VIEW_TYPE_2D,VK_FORMAT_R8G8B8A8_UNORM,
  {VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY},
  {VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1}};c.sampled_creation.generation=1;c.sampled_creation.admitted=true;
 pending.depth=true;pending.depth_image.image=H<VkImage>(103);pending.depth_aspect=VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT;
 pending.depth_addresses={2000,2500};pending.depth_tiles={24,24};pending.depth_bytes={4,1};pending.depth_publish={true,true};
 pending.depth_linear_sizes={c.linear_size,640u*360u};pending.depth_guest_sizes={Gen5GuestImageStorageBytes(640,360,24,4),Gen5GuestImageStorageBytes(640,360,24,1)};
 pending.htile_address=3000;pending.htile_bytes=8;pending.htile_word=0x11223344;
 linear_color.assign(c.linear_size,0);linear_depth.assign(c.linear_size,0);linear_stencil.assign(640*360,0);
 for(size_t i=0;i<linear_color.size();++i){linear_color[i]=uint8_t(i*31u^(i>>5));linear_depth[i]=uint8_t(i*17u);}
 for(size_t i=0;i<linear_stencil.size();++i)linear_stencil[i]=uint8_t(i*7u);
 fresh_color.assign(c.guest_size,0xa3);fresh_depth.assign(pending.depth_guest_sizes[0],0x71);fresh_stencil.assign(pending.depth_guest_sizes[1],0x39);
 if(scenario>=10&&scenario<=12)fail_write_at=scenario==10?1:scenario==11?2:4;
 if(scenario==13)capture_oom=true;if(scenario==14)arm_adopt_oom=true;
 if(scenario==15||scenario==18)c.sampled_creation.generation=2;if(scenario==16)pending.device=H<VkDevice>(99);
 if(scenario==17)c.sampled_creation.admitted=false;if(scenario==18)pool_accept=true;
 if(scenario==20)mode=50;if(scenario==21){mode=52;drain_results={VK_SUCCESS};}
 if(scenario==22)mode=54;if(scenario==23){mode=51;drain_results={VK_SUCCESS};}
 if(scenario==24)p.graphics_sampled_shared_images=Gen5SharedGraphicsSampledCache(1,1);
}
int main(){
 for(bool timeline:{false,true})for(unsigned scenario:{0u,1u,2u,3u,10u,11u,12u,13u,14u,15u,16u,17u,18u,20u,21u,22u,23u,24u}){
  Presenter p;setup(p,scenario);p.wait_semaphores=timeline_wait;g_readback_batch_enabled=timeline;
  // Actual queued owner exists, so the final publication executes the real
  // joint acceptance/wait/drain witness path, not an invented retirement flag.
  expected_owners=1;Gen5DeferredDrawResources draw;draw.command_buffer=H<VkCommandBuffer>(200);draw.fence=H<VkFence>(220);draw.bytes=64;
  p.deferred_draws.push_back(std::move(draw));p.deferred_draw_bytes=64;owners=1;
  const auto guest_size=g_pending_colors.slots[0].guest_size;
  ReleaseGen5PendingColorsLocked(p,read,write,nullptr);
  assert(!inflight&&owners==0&&!g_pending_colors.active&&!g_pending_colors.slots[0].image);
  const bool seed=scenario==0||scenario==2||scenario==3||scenario==23;
  assert(p.graphics_published_sampled_seeds==unsigned(seed));
  assert(p.graphics_sampled_shared_images.LiveOwners()==unsigned(seed));
  if(seed){assert(general_executed==1&&color_layout==VK_IMAGE_LAYOUT_GENERAL&&g_pending_colors.publishes==8);
   Gen5PublishedSampledImage shape{0x10000,640,360,27,4,VK_FORMAT_R8G8B8A8_UNORM,guest_size,linear_color.size()};
   Gen5PublishedSampledKey key{};assert(TryMakeGen5PublishedSampledKey(shape,published_color,key));
   auto pin=p.graphics_sampled_shared_images.FindReady(key,published_color,1);assert(pin&&pin->ResourceValue().published_sampled_seed);
   auto expected=fresh_color;assert(TransformGen5GuestImage(false,linear_color,expected,27,640,360,4,true));
   assert(published_color==expected&&std::equal(pin->Source().begin(),pin->Source().end(),expected.begin()));
   auto changed=published_color;changed.back()^=1;assert(!p.graphics_sampled_shared_images.FindReady(key,changed,1));
   assert(std::count(dropped_images.begin(),dropped_images.end(),100)==0&&returned_images.empty());
   p.graphics_sampled_shared_images.ClearLookup();assert(std::count(dropped_images.begin(),dropped_images.end(),100)==0);
   pin.reset();assert(std::count(dropped_images.begin(),dropped_images.end(),100)==1);
  }else{
   assert(p.graphics_sampled_shared_images.CachedEntries()==0);
   if(scenario==16)assert(dropped_images.empty()&&returned_images.empty()&&submits==1); // Old-device forget, queued draw drained only.
   else if(scenario==18)assert(std::count(returned_images.begin(),returned_images.end(),100)==1&&std::count(dropped_images.begin(),dropped_images.end(),100)==0);
   else assert(std::count(dropped_images.begin(),dropped_images.end(),100)==1);
  }
  if(scenario>=10&&scenario<=12){assert(write_seen==fail_write_at&&g_pending_colors.publishes==7);
   assert(p.graphics_sampled_shared_images.stats.admissions==0&&returned_images.empty());}
  if(scenario==20||scenario==21||scenario==22)assert(!write_count&&!read_count);
  if(scenario==21)assert(queue_idles==1&&p.joint_publication_retired==1);
  if(scenario==22)assert(p.permanently_failed);
  adopt_oom=capture_oom=false;
 }
 // A plain Publish and later clean final Release NEVER acquire a new GENERAL
 // retirement receipt or seed an image which may still be used as attachment.
 {Presenter p;setup(p,0);bool retired_witness{};assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&retired_witness));
  assert(retired_witness&&color_layout==VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL&&!general_recorded);
  assert(!p.graphics_published_sampled_seeds);auto count=submits;
  ReleaseGen5PendingColorsLocked(p,read,write,nullptr);assert(submits==count&&!p.graphics_published_sampled_seeds);}
}
''', preamble='')

    def test_actual_fresh_consumer_key_probe_view_and_deferred_pin_lifetime(self):
        text = self.source(); fixture = linear.CpuLinearUploadAdapter()
        original_block = support.block
        def select(source, name):
            return self.graphics(source) if name == 'bool ExecuteVulkanGen5Graphics(' else original_block(source, name)
        with mock.patch.object(support, 'block', side_effect=select):
            _,gfx,body = fixture.setup()
        common = self.creation_types(text, fixture.common(text))
        body = body.replace('bool MakeImage(size_t index){bool reuse_images=false;',
                            'bool MakeImage(size_t index){bool reuse_images=false;VkResult image_create_failure=VK_SUCCESS;')
        at = gfx.index('        owned.shared_sampled_pins =')
        move = gfx[at:gfx.index('#endif', at)]
        at = gfx.index('        for (auto& image : images) {', at)
        transfer = support.block(gfx[at:], '        for (auto& image : images) {')
        views = '\n'.join(support.block(text, n) for n in ('VkImageViewType Gen5ComputeImageViewType(', 'VkImageView Gen5ResolveSampledView('))

        views = support.block(text, 'VkImageView Gen5ResolveSampledView(')
        cleanup = r'''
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
VKAPI_ATTR void VKAPI_CALL vkFreeCommandBuffers(VkDevice,VkCommandPool,uint32_t,const VkCommandBuffer*){assert(busy_images.empty());}
''' + support.block(text, 'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        self.execute(body + views + cleanup + r'''
Gen5DeferredDrawResources queue(Fixture&f){
 auto&presenter=f.presenter;auto&images=f.images;Gen5DeferredDrawResources owned;
 std::vector<Gen5SharedGraphicsSampledPin>deferred_shared_pins;deferred_shared_pins.reserve(images.size());
 std::vector<Gen5GraphicsLinearUploadPin>deferred_linear_pins;std::vector<NativeBuffer>deferred_linear_buffers;
 owned.images.reserve(images.size());owned.sampled.reserve(images.size());
''' + move + transfer + r'''
 return owned;
}
int main(){
 Fixture f;f.Add();f.retain_sampled=true;f.presenter.graphics_sampled_shared_pins_requested=true;ApplyGen5SharedSampledMode(f.presenter);
 auto&n=f.images[0];auto&b=f.pixel_program.images[0];auto&canonical=f.canonical.at(b.guest_address);
 Gen5PublishedSampledImage shape{b.guest_address,b.width,b.height,b.tile_mode,n.element_bytes,n.format,n.guest_size,n.linear_size};
 Gen5PublishedSampledKey key{};assert(TryMakeGen5PublishedSampledKey(shape,canonical,key));
 Gen5PublishedColorSources capture;capture.Capture(0,canonical);
 Gen5RetainedImage image{H<VkImage>(900),H<VkDeviceMemory>(901),H<VkImageView>(902),65536,VK_IMAGE_LAYOUT_GENERAL,true};
 assert(AdoptGen5SharedSampledAfterRetirement(f.presenter,key,capture.sources[0],capture.sizes[0],image,1,true,true));
 assert(!image.image&&!capture.sources[0]);const auto before=converted;
 assert(f.Prepare()&&reads==1&&converted==before&&n.shared_pin&&n.retained_hit);
 assert(f.presenter.graphics_published_sampled_hits==1&&n.shared_pin->ResourceValue().image==H<VkImage>(900));
 std::vector<uint8_t>staging(f.staging_size+32,0xD7);f.staging.map=staging.data();f.staging.buffer=H<VkBuffer>(50);
 assert(f.Upload(0)&&reads==1&&converted==before);auto*probe=f.Probe(0);
 for(size_t i=0;i<n.linear_size;++i)assert(probe[i]==0); // KEEP working old L-zero semantics.
 f.Copy();assert(copies==0);assert(f.MakeImage(0)&&!image_creates);
 VkImageView owned_view{};b.descriptor[3]=0x800;
 auto view=Gen5ResolveSampledView(f.presenter.device,true,1,b,n.image,n.format,VK_IMAGE_ASPECT_COLOR_BIT,1,n.view,owned_view);
 assert(view==owned_view&&view!=H<VkImageView>(902)&&last_view.components.a==VK_COMPONENT_SWIZZLE_R);
 auto first=queue(f);assert(first.shared_sampled_pins.size()==1&&first.images.empty()&&first.sampled.empty());
 first.views.push_back(owned_view);
 auto configure=[&]{f.images[0]={};auto&v=f.images[0];v.format=VK_FORMAT_R8G8B8A8_UNORM;v.element_width=v.element_height=32;
  v.element_bytes=4;v.linear_size=4096;v.guest_size=65536;};
 configure();assert(f.Prepare()&&reads==2&&f.images[0].shared_pin);assert(f.presenter.graphics_sampled_shared_images.stats.busy_shared_hits>=1);
 auto second=queue(f);assert(second.shared_sampled_pins[0]==first.shared_sampled_pins[0]);
 // Exact canonical padding change misses after another full actual ReadAll.
 const auto changes=f.presenter.graphics_sampled_shared_images.stats.changed;
 canonical.back()^=1;configure();assert(f.Prepare()&&reads==3&&!f.images[0].shared_pin&&converted==before+1);
 assert(f.presenter.graphics_sampled_shared_images.stats.changed==changes+1); // Entry still present: actual full-byte mismatch.
 assert(first.shared_sampled_pins[0]->Source().back()!=canonical.back());
 // A failed full read never exposes a partial source as a cache hit.
 configure();f.read_ok=false;assert(!f.Prepare()&&reads==4&&!f.images[0].shared_pin);
 f.presenter.graphics_sampled_shared_images.ClearLookup();assert(destroyed_images==0);
 const auto count=destroyed_images;busy_images.insert(900);
 first.command_buffer=H<VkCommandBuffer>(1);second.command_buffer=H<VkCommandBuffer>(2);
 f.presenter.deferred_draws.push_back(std::move(first));f.presenter.deferred_draws.push_back(std::move(second));
 const std::array<VkCommandBuffer,2>commands{H<VkCommandBuffer>(1),H<VkCommandBuffer>(2)};
 auto plan=Gen5JointPublicationPlan<VkCommandBuffer,VkFence>::Build(true,true,commands,0,H<VkCommandBuffer>(3),H<VkFence>(4));
 auto release=[&](bool){busy_images.clear();ClearGen5DeferredDrawsAfterRetirement(f.presenter);};
 auto pending=Gen5SubmitJointPublication(plan,[]{return false;},[]{return Gen5JointPublicationCompletion::Rejected;},
  [](auto,auto){return Gen5JointPublicationCompletion::Pending;},release);
 assert(!pending.CanReleasePublication()&&f.presenter.deferred_draws.size()==2&&destroyed_images==count);
 events.clear();auto done=Gen5SubmitJointPublication(plan,[]{return false;},[]{return Gen5JointPublicationCompletion::Rejected;},
  [](auto,auto){return Gen5JointPublicationCompletion::Retired;},release);
 assert(done.CanPublish()&&f.presenter.deferred_draws.empty()&&destroyed_images==count+1);
 assert(events==std::vector<std::string>({"view","view","image"})); // Fresh alias view dies before immutable identity view/image.
}
''', common)

    def test_whole_ps4_tokens_and_no_new_global_selector(self):
        text = self.source()
        baseline = Path('F:/lsx4-astro-diagnostics-20261010/sons-published-sampled-source-prechange-20261017/vulkan_presenter.cpp')
        self.assertEqual(hashlib.sha256(baseline.read_bytes()).hexdigest(),
                         '91b831eae2855d19bfed5724a5cca17ddb4f045e9ab95d4425d5a952d778a0d7')
        compiler, env, msvc = support.compiler_command(); tokens = []
        with tempfile.TemporaryDirectory(prefix='lsx4-published-sampled-ps4-') as directory:
            cpp = Path(directory) / 'compare.cpp'
            for path in (baseline, SOURCE):
                body = re.sub(r'^\s*#include[^\n]*', '', path.read_text(), flags=re.M)
                cpp.write_text('#define __ANDROID__ 1\n' + body.replace('__LINE__', 'TEST_SOURCE_LINE'))
                args = ['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]
                result = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]', result.stdout))
        self.assertEqual(tokens[0], tokens[1])
        release = support.block(text, 'void ReleaseGen5PendingColorsLocked(')
        self.assertIn('presenter.graphics_cpu_linear_upload_diagnostic &&', release)
        self.assertIn('presenter.graphics_sampled_shared_pins_diagnostic', release)
        self.assertNotIn('Ps5TitleScopedDiagnosticEnabled', release)


if __name__ == '__main__':
    unittest.main()

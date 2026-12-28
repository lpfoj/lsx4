"""Run the actual PS5 publisher, deferred cleanup and blocking retirement chain."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_pending_retile_wiring_execution as pending
from tests import test_ps5_gpu_retirement_execution as retirement
from tests import test_ps5_pending_retile_publication_execution as retile_publication

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class JointPublicationWiring(unittest.TestCase):
    execute = pending.PendingRetileWiring.execute

    def test_actual_strict_joint_selector_and_existing_two_second_refresh(self):
        captured = []
        fixture = retile_publication.PendingRetilePublication()
        fixture.execute = captured.append
        fixture.test_exact_title_marker_and_same_submission_publication_wiring()
        self.execute(captured[0].replace('diag-ps5-pending-gpu-retile-scoped',
                                         'diag-ps5-joint-publication-scoped'))
        refresh = support.block(SOURCE.read_text(),
                                'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        self.assertIn('std::chrono::seconds(2)', refresh)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-joint-publication-scoped")', refresh)

    def test_ps4_preprocessed_changed_functions_match_installed_source(self):
        archived = Path('F:/lsx4-astro-diagnostics-20261010/sons-native-fullscreen-r8-built-source-20261017/vulkan_presenter.cpp')
        if not archived.exists():
            self.skipTest('The independently hashed installed-25EE source archive is host-local')
        compiler, env, msvc = support.compiler_command()
        names = ('struct Presenter {', 'VkResult RetireSubmittedQueueAfterWaitFailure(',
                 'VkResult WaitForSubmittedFenceAndRetire(', 'VkResult SubmitCommandBuffersAndRetire(',
                 'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {',
                 'bool PublishGen5PendingColorsLocked(')
        tokens = []
        with tempfile.TemporaryDirectory(prefix='lsx4-joint-ps4-preprocess-') as directory:
            cpp = Path(directory) / 'compare.cpp'
            for path in (archived, SOURCE):
                text = path.read_text()
                cpp.write_text('\n'.join(support.block(text, name) for name in names))
                args = ['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]
                result = subprocess.run(compiler + args, cwd=directory, env=env,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]', result.stdout))
        self.assertEqual(tokens[0], tokens[1], 'PS4 preprocessed bodies/signatures changed')

    def test_real_submit_witness_at_acceptance_and_real_retirement(self):
        text = SOURCE.read_text()
        source = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (
            ROOT / 'src/executor/ps5_desktop/gen5_joint_publication.h').as_posix() + '"\n'
        source += retirement.PREAMBLE + 'using namespace Lsx4::Ps5Desktop;\n'
        source += support.block(text, 'class SlowSubmitReport') + ';\n'
        source += '\n'.join(support.block(text, name) for name in (
            'VkResult RetireSubmittedQueueAfterWaitFailure(',
            'VkResult WaitForSubmittedFenceAndRetire(',
            'VkResult SubmitCommandBuffersAndRetire('))
        self.execute(source + r'''
int main(){
 const std::array<VkCommandBuffer,2> commands{11,12};
 for(bool timeline:{false,true})for(unsigned scenario=0;scenario<8;++scenario){
  reset();Presenter p;p.wait_semaphores=timeline_wait;g_readback_batch_enabled=timeline;
  Gen5SubmitRetirementWitness w{true,true,true};
  if(scenario==1)submit_result=VK_ERROR_OUT_OF_HOST_MEMORY;
  if(scenario==2){wait_result=VK_TIMEOUT;drains={VK_SUCCESS};}
  if(scenario==3){wait_result=VK_ERROR_OUT_OF_HOST_MEMORY;drains={VK_SUCCESS};}
  if(scenario==4){wait_result=VK_TIMEOUT;drains={VK_ERROR_OUT_OF_DEVICE_MEMORY,VK_SUCCESS};}
  if(scenario==5)submit_result=VK_ERROR_DEVICE_LOST;
  if(scenario==6)wait_result=VK_ERROR_DEVICE_LOST;
  if(scenario==7){wait_result=VK_TIMEOUT;drains={VK_ERROR_OUT_OF_HOST_MEMORY,VK_ERROR_DEVICE_LOST};}
  auto r=SubmitCommandBuffersAndRetire(p,commands,7,true,2,23,&w);
  assert(w.accepted==(scenario!=1&&scenario!=5));
  assert(w.retired==(scenario==0||scenario==2||scenario==3||scenario==4));
  assert(w.device_lost==(scenario>=5));assert(!pending);
  auto c=Gen5JointPublicationClassify(w,r==VK_SUCCESS);
  if(scenario==0||scenario==2)assert(c==Gen5JointPublicationCompletion::Retired);
  if(scenario==1)assert(c==Gen5JointPublicationCompletion::Rejected);
  if(scenario==3||scenario==4)assert(c==Gen5JointPublicationCompletion::RetiredError);
  if(scenario>=5)assert(c==Gen5JointPublicationCompletion::DeviceLost);
  assert(drain_index==drains.size());cleanup();
 }
 reset();Presenter p;Gen5SubmitRetirementWitness w{true,true,true};
 assert(SubmitCommandBuffersAndRetire(p,{},7,true,1,23,&w)==VK_SUCCESS);
 assert(!w.accepted&&!w.retired&&!w.device_lost&&calls.empty());
 p.permanently_failed=true;w={true,true,false};
 assert(SubmitCommandBuffersAndRetire(p,commands,7,true,1,23,&w)==VK_ERROR_DEVICE_LOST);
 assert(!w.accepted&&!w.retired&&w.device_lost&&calls.empty());
}
''')

    def publisher_fixture(self, queued_boundary_stub=True):
        captured = []
        fixture = pending.PendingRetileWiring()
        fixture.execute = captured.append
        fixture.test_actual_publisher_one_submission_fresh_padding_failures_and_resource_retirement()
        cpp = captured[0].rsplit('\nint main(){', 1)[0]
        text = SOURCE.read_text()
        published_types = '\n'.join(support.block(text, name) + ';' for name in (
            'struct Gen5PublishedSampledCreation {', 'struct Gen5PublishedColorSources {'))
        cpp = cpp.replace('struct Gen5PendingColor {', published_types + '\nstruct Gen5PendingColor {', 1)
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (
            ROOT / 'src/executor/ps5_desktop/gen5_joint_publication.h').as_posix() + '"\n#include "' + (
            ROOT / 'src/executor/ps5_desktop/gen5_r8_microtile.h').as_posix() + '"\n#include "' + (
            ROOT / 'src/executor/ps5_desktop/gen5_shared_sampled_cache.h').as_posix() + '"\n#include "' + (
            ROOT / 'src/executor/ps5_desktop/gen5_image_upload_cache.h').as_posix() + '"\n#include "' + (
            ROOT / 'src/executor/ps5_desktop/gen5_cpu_linear_upload_cache.h').as_posix() + '"\n#include "' + (
            ROOT / 'src/executor/ps5_desktop/gen5_cpu_linear_allocation_pool.h').as_posix() + '"\n#include "' + (
            ROOT / 'src/executor/ps5_desktop/gen5_immutable_zero_upload.h').as_posix() + '"\n' + cpp
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_early_draw_submission.h').as_posix() + '"\n' + cpp
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_pending_shader_order.h').as_posix() + '"\n' + cpp
        cpp = '#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_input_read_dependency.h').as_posix() + '"\n' + cpp
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_retired_descriptor_cache.h').as_posix() + '"\n' + cpp
        cpp = '#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_canonical_image_update.h').as_posix() + '"\n' + cpp
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#define VK_NO_PROTOTYPES 1\n#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_mutable_depth_feedback.h').as_posix() + '"\n' + cpp
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#define VK_NO_PROTOTYPES 1\n#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_tile_pass_batch.h').as_posix() + '"\n' + cpp
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_protected_sampled_cache.h').as_posix() + '"\n' + cpp
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_final_owner_allocation_pool.h').as_posix() + '"\n#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_immutable_buffer_cache.h').as_posix() + '"\n' + cpp
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#define VK_NO_PROTOTYPES 1\n#include "' + (ROOT / 'src/executor/ps5_desktop/gen5_published_sampled_image.h').as_posix() + '"\n' + cpp
        cpp = cpp.replace('int g_driver_dispatch{};', r'''
struct TileDispatch {
 operator int()const{return 0;}
 PFN_vkDestroyImageView vkDestroyImageView{};
 PFN_vkDestroyImage vkDestroyImage{};
 PFN_vkFreeMemory vkFreeMemory{};
 static auto vkBeginCommandBuffer(VkCommandBuffer,const VkCommandBufferBeginInfo*) -> VkResult;
 static auto vkEndCommandBuffer(VkCommandBuffer) -> VkResult;
 static auto vkCmdBeginRenderPass(VkCommandBuffer,const VkRenderPassBeginInfo*,VkSubpassContents) -> void;
 static auto vkCmdEndRenderPass(VkCommandBuffer) -> void;
 static auto vkFreeCommandBuffers(VkDevice,VkCommandPool,uint32_t,const VkCommandBuffer*) -> void;
 static auto vkCreateFramebuffer(VkDevice,const VkFramebufferCreateInfo*,const VkAllocationCallbacks*,VkFramebuffer*) -> VkResult;
 static auto vkDestroyFramebuffer(VkDevice,VkFramebuffer,const VkAllocationCallbacks*) -> void;
}g_driver_dispatch;
''')
        cpp = cpp.replace('#include <cassert>', '#include <cassert>\n#include <atomic>\n#include <chrono>\n#include <thread>\n#include <functional>')
        cpp = cpp.replace('bool wide=false){', 'bool wide=false,bool r8=false){')
        cpp = cpp.replace('zero,local,padding,wide);', 'zero,local,padding,wide,r8);')
        extra = r'''
unsigned owners=0,cache_returns=0,buffer_returns=0,allocates=0,maps=0,binds=0;
unsigned fence_creates=0,cb_creates=0,begins=0,ends=0,pools=0,sets=0,waits=0,queue_idles=0;
unsigned expected_owners=2;VkFence active_fence{};uint64_t active_signal{};
bool recorded_compute=false,driver_counter_enabled=false;
std::vector<unsigned> submitted_order;std::vector<VkResult> drain_results;
size_t drain_index=0;
std::array<std::vector<std::function<void()>>,256> ops;
std::vector<uint8_t> linear_stencil,fresh_stencil,published_stencil;
using Gen5RetainedImageKey=std::array<uint64_t,24>;
using Gen5HostBufferKey=std::array<uint64_t,3>;
using Gen5RetiredCommands=Gen5RetiredCommandCache<VkDevice,VkCommandPool,VkCommandBuffer,VkFence,32>;
using Gen5RetiredDescriptors=Gen5RetiredDescriptorCache<VkDevice,VkDescriptorPool>;
// This publisher fixture never creates immutable graphics bundles. Preserve
// the real deferred owner's nullable/resettable pin member from the baseline;
// bundle adoption and destruction are executed by its own adapter suite.
using Gen5GraphicsPipelineBundlePin=std::shared_ptr<void>;
struct Gen5RetainedImage{VkImage image{};VkDeviceMemory memory{};VkImageView view{};VkDeviceSize allocation_bytes{};VkImageLayout retired_layout{VK_IMAGE_LAYOUT_GENERAL};bool published_sampled_seed{};VkImageUsageFlags creation_usage{};};
struct Gen5ReusableHostBuffer{VkBuffer buffer{};VkDeviceMemory memory{};void*map{};size_t capacity{},usage{},prefer_cached{},allocation_bytes{},size{};bool cached_readback{};};
struct Pool{bool sampled=false;template<class...A>bool Return(A&&...){assert(!inflight&&retired);
 if(sampled)++cache_returns;else ++buffer_returns;return false;}};
'''
        extra = extra.replace(support.block(extra, 'struct Gen5RetainedImage{'),
                              support.block(text, 'struct Gen5RetainedImage {'))
        extra = extra.replace(support.block(extra, 'struct Gen5ReusableHostBuffer{'),
                              support.block(text, 'struct Gen5ReusableHostBuffer {'))



        shared_types = support.block(text, 'struct Gen5DirectImageDeleter {') + r''';
using Gen5SharedImageAllocationPool=Gen5FinalOwnerAllocationPool<Gen5ImageAllocationKey,Gen5RetainedImage,Gen5DirectImageDeleter>;
using Gen5SharedSampledDeleter=Gen5SharedImageAllocationPool::CacheDeleter;
using Gen5SharedGraphicsSampledCache=Gen5SharedSampledCache<Gen5RetainedImageKey,Gen5RetainedImage,Gen5SharedSampledDeleter>;
using Gen5SharedGraphicsSampledPin=Gen5SharedGraphicsSampledCache::Pin;
using Gen5ProtectedGraphicsSampledCache=Gen5ProtectedSampledCache<Gen5RetainedImageKey,Gen5RetainedImage,Gen5SharedSampledDeleter>;
using Gen5ProtectedGraphicsSampledPin=Gen5ProtectedGraphicsSampledCache::Pin;
'''
        shared_types += support.block(text, 'struct Gen5CpuLinearUploadDeleter {') + r''';
using Gen5GraphicsReadonlyBuffers=Gen5ImmutableBufferCache<Gen5ReusableHostBuffer,Gen5CpuLinearUploadDeleter>;
using Gen5GraphicsLinearAllocationPool=Gen5CpuLinearAllocationPool<Gen5ReusableHostBuffer,Gen5CpuLinearUploadDeleter>;
using Gen5GraphicsLinearUploadCache=Gen5CpuLinearUploadCache<Gen5ImageUploadKey,Gen5ReusableHostBuffer,Gen5GraphicsLinearAllocationPool::CacheDeleter>;
using Gen5GraphicsLinearUploadPin=Gen5GraphicsLinearUploadCache::Pin;
'''
        resource = shared_types + support.block(text, 'struct Gen5DeferredDrawResources') + ';\n'
        pos = cpp.index('struct Presenter {')
        cpp = cpp[:pos] + extra + resource + cpp[pos:]
        old = support.block(cpp, 'struct Presenter {')
        cpp = cpp.replace(old, old[:-1] + r'''
 VkQueue queue=H<VkQueue>(2);VkSemaphore retirement_timeline=H<VkSemaphore>(3);
 bool timeline_semaphore_supported=true;uint64_t retirement_timeline_value{};
 PFN_vkWaitSemaphores wait_semaphores{};
 std::vector<Gen5DeferredDrawResources> deferred_draws;size_t deferred_draw_bytes{};
 uint64_t deferred_draw_submits{},deferred_draw_drains{};Pool retained_graphics_sampled{true},retired_buffers;
 bool r8_microtile_diagnostic=false,joint_publication_diagnostic=true;
 uint64_t joint_publication_attempts{},joint_publication_accepted{},joint_publication_retired{},
 joint_publication_publications{},joint_publication_draws{},joint_publication_setup_fallbacks{},joint_publication_peak_refusals{};
 bool draw_resource_recycling=false,compatible_descriptor_pools=false;
 bool canonical_image_update=false;
 Gen5PendingShaderOrder pending_shader_order;uint64_t shader_order_prefixes{};
 bool protected_output=false,render_capture=false;
 Gen5ProtectedGraphicsSampledCache protected_sampled_images;
 struct {uint64_t attempts{},outputs{},hits{},fallback{},bytes{};}protected_output_stats;
 Gen5CanonicalImageUpdateCache canonical_image_plans;
 struct {uint64_t attempts{},outputs{},active_bytes{},avoided_copy_bytes{},refusals{};}canonical_image_stats;
 Gen5RetiredCommands retired_graphics_commands;
 Gen5RetiredDescriptors retired_graphics_descriptors;
 Gen5RetiredResourcePool<Gen5HostBufferKey,Gen5ReusableHostBuffer> retired_publication_buffers{64u*1024u*1024u,16};
}''')
        current = support.block(cpp, 'struct Presenter {')
        early_start = text.index('    bool early_deferred_submit_diagnostic')
        early_end = text.index('early_draw_submit_draws{};', early_start) + len('early_draw_submit_draws{};')
        cpp = cpp.replace(current, current[:-1] + '\n' + text[early_start:early_end] + '\n}', 1)
        current = support.block(cpp, 'struct Presenter {')
        tile_start = text.index('    bool tile_pass_batch{};')
        tile_end = text.index('tile_batch_refusals{};', tile_start) + len('tile_batch_refusals{};')
        cpp = cpp.replace(current, current[:-1] + '\n' + text[tile_start:tile_end] + '\n}', 1)
        current = support.block(cpp, 'struct Presenter {')
        shared_start = text.index('    bool graphics_sampled_shared_pins_requested')
        shared_fields = text[shared_start:text.index('    struct GraphicsPipelineBundleStatistics', shared_start)]
        cpp = cpp.replace(current, current[:-1] + '\nuint64_t graphics_pipeline_device_generation=1;\n' +
                          shared_fields + '\n}', 1)
        cpp = cpp.replace('void vkFreeMemory(VkDevice,VkDeviceMemory,const void*)',
                          'void vkFreeMemory(VkDevice,VkDeviceMemory,const VkAllocationCallbacks*)')
        cpp = cpp.replace('void vkDestroyBuffer(VkDevice,VkBuffer,const void*)',
                          'void vkDestroyBuffer(VkDevice,VkBuffer,const VkAllocationCallbacks*)')
        cpp = cpp.replace('VkResult DrainGen5DeferredDraws(Presenter&){return VK_SUCCESS;}',
                          'VkResult DrainGen5DeferredDraws(Presenter&);')

        def replace(start, body):
            nonlocal cpp
            cpp = cpp.replace(support.block(cpp, start), body)

        replace('void vkGetBufferMemoryRequirements(', r'''
void vkGetBufferMemoryRequirements(VkDevice,VkBuffer b,VkMemoryRequirements*out){
 out->size=buffer_sizes[I(b)];out->alignment=64;out->memoryTypeBits=1;
 if(mode==58&&creates==1)out->size=Gen5JointPublicationExtraBytes+1;
 if(mode==65&&creates==2)out->size=Gen5JointPublicationExtraBytes;
}''')
        replace('VkResult AllocateGen5HostMemory(', r'''
VkResult AllocateGen5HostMemory(Presenter&,const VkMemoryRequirements& req,bool,VkDeviceMemory& memory,bool* cached=nullptr){
 ++allocates;if(mode==68&&allocates==2)return VK_ERROR_OUT_OF_HOST_MEMORY;
 memory=H<VkDeviceMemory>(next_id++);allocations[I(memory)].assign(size_t(req.size),0x96);
 if(cached)*cached=true;return VK_SUCCESS;
}''')
        replace('VkResult vkBindBufferMemory(', r'''
VkResult vkBindBufferMemory(VkDevice,VkBuffer b,VkDeviceMemory m,VkDeviceSize){
 ++binds;if((mode==60&&binds==1)||(mode==66&&binds==2))return VK_ERROR_OUT_OF_HOST_MEMORY;
 buffer_memory[I(b)]=m;return VK_SUCCESS;
}''')
        replace('VkResult vkMapMemory(', r'''
VkResult vkMapMemory(VkDevice,VkDeviceMemory m,VkDeviceSize,VkDeviceSize,VkMemoryMapFlags,void**out){
 ++maps;if((mode==59&&maps==1)||(mode==64&&maps==2))return VK_ERROR_OUT_OF_HOST_MEMORY;
 *out=(mode==67&&maps==1)?nullptr:allocations[I(m)].data();return VK_SUCCESS;
}''')
        replace('VkResult vkCreateDescriptorPool(', r'''
VkResult vkCreateDescriptorPool(VkDevice,const VkDescriptorPoolCreateInfo*,const void*,VkDescriptorPool*out){
 ++pools;if(mode==3||(mode==61&&pools==1))return VK_ERROR_OUT_OF_HOST_MEMORY;
 *out=H<VkDescriptorPool>(next_id++);return VK_SUCCESS;
}''')
        replace('VkResult vkAllocateDescriptorSets(', r'''
VkResult vkAllocateDescriptorSets(VkDevice,const VkDescriptorSetAllocateInfo*info,VkDescriptorSet*out){
 ++sets;if(mode==62&&sets==1)return VK_ERROR_OUT_OF_HOST_MEMORY;
 for(unsigned i=0;i<info->descriptorSetCount;++i)out[i]=H<VkDescriptorSet>(next_id++);return VK_SUCCESS;
}''')
        replace('VkResult vkAllocateCommandBuffers(', r'''
VkResult vkAllocateCommandBuffers(VkDevice,const VkCommandBufferAllocateInfo*,VkCommandBuffer*out){
 ++cb_creates;if(mode==63&&cb_creates==1)return VK_ERROR_OUT_OF_HOST_MEMORY;
 *out=H<VkCommandBuffer>(next_id++);return VK_SUCCESS;
}''')
        replace('void vkFreeCommandBuffers(', r'''
void vkFreeCommandBuffers(VkDevice,VkCommandPool,uint32_t count,const VkCommandBuffer*cb){
 assert(!inflight);for(unsigned i=0;i<count;++i){if(I(cb[i])>=200){assert(owners);--owners;}ops[I(cb[i])].clear();}
}''')
        replace('VkResult vkCreateFence(', r'''
VkResult vkCreateFence(VkDevice,const VkFenceCreateInfo*,const void*,VkFence*out){
 ++fence_creates;if(mode==55&&fence_creates==1)return VK_ERROR_OUT_OF_HOST_MEMORY;
 *out=H<VkFence>(next_id++);return VK_SUCCESS;
}''')
        replace('VkResult vkBeginCommandBuffer(', r'''
VkResult vkBeginCommandBuffer(VkCommandBuffer cb,const VkCommandBufferBeginInfo*){
 ++begins;recorded_compute=false;ops[I(cb)].clear();return mode==56&&begins==1?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;
}''')
        replace('VkResult vkEndCommandBuffer(', r'''
VkResult vkEndCommandBuffer(VkCommandBuffer){++ends;return mode==57&&ends==1?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;}
''')
        replace('void vkCmdCopyImageToBuffer(', r'''
void vkCmdCopyImageToBuffer(VkCommandBuffer cb,VkImage image,VkImageLayout,VkBuffer buffer,uint32_t,const VkBufferImageCopy* region){
 const auto copy=*region;ops[I(cb)].push_back([=]{
  assert(inflight);const auto& input=I(image)==100?linear_color:
   copy.imageSubresource.aspectMask==VK_IMAGE_ASPECT_STENCIL_BIT?linear_stencil:linear_depth;
  auto& destination=allocations[I(buffer_memory[I(buffer)])];
  assert(copy.bufferOffset+input.size()<=destination.size());
  std::memcpy(destination.data()+copy.bufferOffset,input.data(),input.size());order.push_back(1);
 });
}''')
        dispatch = support.block(cpp, 'void vkCmdDispatch(')
        inner = dispatch[dispatch.index(' const auto& input='):dispatch.rfind('}')]
        inner = inner.replace('=push;', '=dispatch_push;')
        replace('void vkCmdDispatch(', r'''
void vkCmdDispatch(VkCommandBuffer cb,uint32_t,uint32_t,uint32_t){
 recorded_compute=true;auto binding=descriptors[I(bound)];auto dispatch_push=push;
 ops[I(cb)].push_back([=]{assert(inflight);++dispatches;order.push_back(2);
''' + inner + '\n });\n}')
        cpp = cpp.replace('to==VK_PIPELINE_STAGE_HOST_BIT&&dispatches',
                          'to==VK_PIPELINE_STAGE_HOST_BIT&&recorded_compute')
        replace('bool read(void*', r'''
bool read(void*,uint64_t address,void*out,size_t size){
 assert(retired&&!inflight);++read_count;order.push_back(4);if(mode==5)return false;
 const auto& input=address==1000?fresh_color:address==2000?fresh_depth:fresh_stencil;
 assert(input.size()==size);std::memcpy(out,input.data(),size);return true;
}''')
        replace('bool write(void*', r'''
bool write(void*,uint64_t address,const void*input,size_t size){
 assert(retired&&!inflight);++write_count;order.push_back(5);
 if(mode==69)return false;
 auto*begin=static_cast<const uint8_t*>(input);
 if(address==3000){++htile_count;assert(size==8&&published_color.size()&&published_depth.size()&&published_stencil.size());
  uint32_t word{};std::memcpy(&word,begin,4);assert(word==0x11223344);return true;}
 auto& out=address==1000?published_color:address==2000?published_depth:published_stencil;
 out.assign(begin,begin+size);return true;
}''')
        submit_old = support.block(cpp, 'VkResult SubmitCommandBuffersAndRetire(')
        actual = r'''
bool g_readback_batch_enabled=false;
struct Stats{std::atomic<uint64_t> fallbacks{},retirement_waits{};}g_readback_batch_stats;
enum class Ps5Accounting{SubmitWait};struct Ps5AccountingScope{explicit Ps5AccountingScope(Ps5Accounting){}};
constexpr int ANDROID_LOG_WARN=5;int gettid(){return 1;}
thread_local const char*g_submit_label_kind="test";thread_local std::array<uint64_t,3>g_submit_label{};
thread_local std::chrono::steady_clock::time_point g_wait_started{};
void RecordDriverQueueSubmit(uint64_t logical,size_t buffers,bool){assert(logical>=1&&buffers);}
VkResult vkQueueSubmit(VkQueue,uint32_t n,const VkSubmitInfo*info,VkFence fence){
 assert(n==1&&info->commandBufferCount&&info->commandBufferCount<=17);++submits;
 if(mode==50)return VK_ERROR_OUT_OF_HOST_MEMORY;if(mode==53)return VK_ERROR_DEVICE_LOST;
 active_fence=fence;active_signal=0;
 if(info->pNext){auto*t=static_cast<const VkTimelineSemaphoreSubmitInfo*>(info->pNext);
  assert(!fence&&t->signalSemaphoreValueCount==1);active_signal=*t->pSignalSemaphoreValues;
 }else if(info->commandBufferCount>2)assert(I(fence)<200); // Publication's final fence, not an earlier draw's.
 inflight=true;retired=false;
 for(unsigned i=0;i<info->commandBufferCount;++i){auto id=I(info->pCommandBuffers[i]);submitted_order.push_back(id);
  if(id>=200)assert(owners==expected_owners);for(auto&op:ops[id])op();}
 return VK_SUCCESS;
}
VkResult wait_gpu(){
 assert(inflight);++waits;for(auto&b:fresh_color)b^=0x3b;
 if(mode==51||mode==52)return mode==51?VK_TIMEOUT:VK_ERROR_OUT_OF_HOST_MEMORY;
 inflight=false;retired=true;return mode==54?VK_ERROR_DEVICE_LOST:VK_SUCCESS;
}
VkResult vkWaitForFences(VkDevice,uint32_t,const VkFence*f,VkBool32,uint64_t){assert(*f==active_fence);return wait_gpu();}
VkResult timeline_wait(VkDevice,const VkSemaphoreWaitInfo*i,uint64_t){assert(*i->pValues==active_signal&&active_signal);return wait_gpu();}
VkResult vkQueueWaitIdle(VkQueue){assert(inflight&&drain_index<drain_results.size());++queue_idles;
 auto r=drain_results[drain_index++];if(r==VK_SUCCESS||r==VK_ERROR_DEVICE_LOST){inflight=false;retired=r==VK_SUCCESS;}return r;}
template<class...A>void destroy_deferred(A...){assert(!inflight);}
#define vkDestroyImageView destroy_deferred
#define vkDestroyImage destroy_deferred
#define vkDestroyPipeline destroy_deferred
#define vkDestroyFramebuffer destroy_deferred
#define vkDestroyRenderPass destroy_deferred
#define vkDestroyPipelineLayout destroy_deferred
#define vkDestroyDescriptorSetLayout destroy_deferred
#define vkDestroyShaderModule destroy_deferred
#define vkDestroySampler destroy_deferred
'''


        actual += r'''
#undef vkDestroyImageView
#undef vkDestroyImage
#undef vkDestroyFramebuffer
VKAPI_ATTR void VKAPI_CALL vkDestroyImageView(VkDevice,VkImageView,const VkAllocationCallbacks*){assert(!inflight);}
VKAPI_ATTR void VKAPI_CALL vkDestroyImage(VkDevice,VkImage,const VkAllocationCallbacks*){assert(!inflight);}
VkResult vkCreateFramebuffer(VkDevice,const VkFramebufferCreateInfo*,const VkAllocationCallbacks*,VkFramebuffer* out){*out=H<VkFramebuffer>(next_id++);return VK_SUCCESS;}
void vkDestroyFramebuffer(VkDevice,VkFramebuffer,const VkAllocationCallbacks*){assert(!inflight);}
'''
        actual += '\n'.join(support.block(text, name) for name in (
            'void CaptureGen5SharedSampledCounters(', 'bool Gen5MayReturnLegacySampled(',
            'Gen5SharedSampledDeleter MakeGen5SharedImageDeleter(', 'void StampGen5ImageAllocation(',
            'bool AdoptGen5SharedSampledAfterRetirement(')) + '\n'


        actual += r'''
VkResult vkResetCommandBuffer(VkCommandBuffer cb,VkCommandBufferResetFlags){assert(!inflight);ops[I(cb)].clear();return VK_SUCCESS;}
VkResult vkResetFences(VkDevice,uint32_t n,const VkFence*f){assert(!inflight&&n==1&&*f);return VK_SUCCESS;}
VkResult vkResetDescriptorPool(VkDevice,VkDescriptorPool,VkDescriptorPoolResetFlags){assert(!inflight);return VK_SUCCESS;}
'''
        actual += '\n'.join(support.block(text, name) for name in (
            'void DestroyGen5RetiredCommands(', 'bool TakeGen5RetiredGraphicsCommands(',
            'void ReleaseGen5GraphicsCommands(', 'void DestroyGen5RetiredDescriptors(',
            'void ReleaseGen5GraphicsDescriptors(', 'bool TakeGen5GraphicsDescriptors(',
            'void DestroyGen5PublicationBuffer(', 'bool TakeGen5PublicationBuffer(',
            'void ReleaseGen5PublicationBuffer(')) + '\n'
        actual += support.block(text, 'class SlowSubmitReport') + ';\n'
        actual += r'''
VkResult TileDispatch::vkBeginCommandBuffer(VkCommandBuffer c,const VkCommandBufferBeginInfo* b){return ::vkBeginCommandBuffer(c,b);}
VkResult TileDispatch::vkEndCommandBuffer(VkCommandBuffer c){return ::vkEndCommandBuffer(c);}
void TileDispatch::vkCmdBeginRenderPass(VkCommandBuffer,const VkRenderPassBeginInfo*,VkSubpassContents c){assert(c==VK_SUBPASS_CONTENTS_SECONDARY_COMMAND_BUFFERS);}
void TileDispatch::vkCmdEndRenderPass(VkCommandBuffer){}
void TileDispatch::vkFreeCommandBuffers(VkDevice d,VkCommandPool p,uint32_t n,const VkCommandBuffer* c){::vkFreeCommandBuffers(d,p,n,c);}
VkResult TileDispatch::vkCreateFramebuffer(VkDevice d,const VkFramebufferCreateInfo* i,const VkAllocationCallbacks* a,VkFramebuffer* out){return ::vkCreateFramebuffer(d,i,a,out);}
void TileDispatch::vkDestroyFramebuffer(VkDevice d,VkFramebuffer f,const VkAllocationCallbacks* a){::vkDestroyFramebuffer(d,f,a);}
'''

        actual += 'template<class P>\n' + support.block(text, 'std::size_t Gen5ActiveDrawLimit(') + '\n'
        actual += support.block(text, 'Gen5TilePassExpansion ExpandGen5DrawCommands(') + '\n'
        actual += '\n'.join(support.block(text, name) for name in (
            'VkResult RetireSubmittedQueueAfterWaitFailure(',
            'VkResult WaitForSubmittedFenceAndRetire(',
            'VkResult SubmitCommandBuffersAndRetire(',
            'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {',
            'VkResult DrainGen5DeferredDraws(Presenter& presenter) {'))
        cpp = cpp.replace(submit_old, actual)
        publisher = support.block(cpp, 'bool PublishGen5PendingColorsLocked(')
        canonical = r'''
using VulkanGen5UpdateCanonicalImage=bool(*)(void*,uint64_t,const Gen5CanonicalImageUpdate&,
 std::span<const uint8_t>,std::span<uint8_t>,Gen5CanonicalImageUpdate::Split);
VulkanGen5UpdateCanonicalImage canonical_hook=nullptr;
VulkanGen5UpdateCanonicalImage ResolveVulkanGen5UpdateCanonicalImage(VulkanGen5ReadBytes r,VulkanGen5WriteBytes w){
 return r==read&&w==write?canonical_hook:nullptr;
}
void Gen5CanonicalUpdateSplit(unsigned count,unsigned,void*ctx,void(*body)(void*,unsigned,unsigned)){
 body(ctx,0,count);
}
'''
        canonical += support.block(text, 'bool TryGen5CanonicalImageUpdate(') + '\n'
        canonical += r'''
constexpr int ANDROID_LOG_INFO=4;
using VulkanGen5DeferRetiredOutput=Gen5DeferOutputResult(*)(void*,uint64_t,
 std::shared_ptr<const Gen5CanonicalImageUpdate>,std::span<const uint8_t>,Gen5ProtectedOutputTicket&);
using VulkanGen5CheckProtectedOutput=bool(*)(void*,const Gen5ProtectedOutputTicket&);
VulkanGen5DeferRetiredOutput defer_hook{};VulkanGen5CheckProtectedOutput validate_hook{};
VulkanGen5DeferRetiredOutput ResolveVulkanGen5DeferRetiredOutput(VulkanGen5ReadBytes r,VulkanGen5WriteBytes w){
 return r==read&&w==write?defer_hook:nullptr;
}
VulkanGen5CheckProtectedOutput ResolveVulkanGen5CheckProtectedOutput(VulkanGen5ReadBytes r){
 return r==read?validate_hook:nullptr;
}
'''
        canonical += support.block(text, 'Gen5DeferOutputResult TryDeferGen5RetiredColor(') + '\n'



        canonical += r'''
struct Gen5PreparedLazyColor { bool selected{};explicit operator bool()const{return selected;} };
std::array<Gen5PreparedLazyColor,8> PrepareGen5LazyColors(Presenter&,VulkanGen5ReadBytes,VulkanGen5WriteBytes,void*,Gen5PublishedColorSources*,size_t){return {};}
Gen5DeferOutputResult CompleteGen5LazyColor(Presenter&,VulkanGen5ReadBytes,VulkanGen5WriteBytes,void*,unsigned,bool,
 Gen5PreparedLazyColor&,void*,Gen5PublishedColorSources*){assert(false);return Gen5DeferOutputResult::Fatal;}
'''
        cpp = cpp.replace(publisher, canonical + publisher)



        cpp=cpp.replace('struct Presenter {',
            'struct Presenter;\nbool RetireQueuedGen5BeforeBoundary(Presenter&);\nstruct Presenter {',1)
        if queued_boundary_stub:
            cpp+='\nbool RetireQueuedGen5BeforeBoundary(Presenter&){return true;}\n'
        if queued_boundary_stub:


            cpp=cpp.replace('bool draw_resource_recycling=false,compatible_descriptor_pools=false;',
                            'bool draw_resource_recycling=false,compatible_descriptor_pools=false,wide_draws=false;',1)


        cpp = ('struct Presenter;\nvoid MarkGen5PresenterFailed(Presenter&,unsigned);\n'
               '#define LSX4_MARK_PRESENTER_FAILED(value) MarkGen5PresenterFailed(value,__LINE__)\n') + cpp
        cpp += '\n' + support.block(text,'void MarkGen5PresenterFailed(') + '\n'
        return cpp

    def test_real_publisher_joint_off_setup_faults_wait_errors_depth_htile_and_oracles(self):
        self.execute(self.publisher_fixture() + r'''
int main(){
 const std::array<unsigned,34> cases{0,1,2,3,5,6,15,40,41,42,43,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,73};
 for(bool timeline:{false,true})for(auto scenario:cases){
  mode=scenario;next_id=1;creates=submits=dispatches=color_cpu=read_count=write_count=htile_count=0;
  owners=cache_returns=buffer_returns=allocates=maps=binds=fence_creates=cb_creates=begins=ends=pools=sets=waits=queue_idles=0;
  preserved_count=0;preserved_read_bytes=0;inflight=retired=ensured=recorded_compute=false;
  order.clear();submitted_order.clear();published_color.clear();published_depth.clear();published_stencil.clear();
  for(auto&op:ops)op.clear();for(auto&a:allocations)a.clear();drain_results.clear();drain_index=0;
  if(mode==51||mode==52)drain_results={VK_SUCCESS};
  expected_owners=mode==73?16:2;
  Presenter p;p.wait_semaphores=timeline_wait;g_readback_batch_enabled=timeline;
  p.joint_publication_diagnostic=mode!=40;
  const bool old_oracle=mode==0||mode==1||mode==2||mode==6||mode==55||mode==57;
  p.pending_retile_verification.remaining=old_oracle?16:0;
  if(mode==42)p.color_retile_pipeline.pipeline={};
  if(mode==15||mode==70||mode==71){p.pending_padding_direct_diagnostic=true;p.pending_padding_direct_verification.remaining=mode==71?0:16;}
  auto&lim=p.physical_properties.limits;lim.maxComputeWorkGroupInvocations=128;lim.maxComputeWorkGroupSize[0]=128;
  lim.maxComputeWorkGroupCount[0]=lim.maxComputeWorkGroupCount[1]=65535;
  lim.maxPerStageDescriptorStorageBuffers=lim.maxDescriptorSetStorageBuffers=2;lim.maxPushConstantsSize=32;
  lim.minStorageBufferOffsetAlignment=256;lim.maxStorageBufferRange=128u*1024u*1024u;
  g_pending_colors={};auto&pending=g_pending_colors;pending.active=pending.dirty=true;pending.device=p.device;
  pending.mask=1;pending.width=640;pending.height=360;
  auto&c=pending.slots[0];c.address=1000;c.image=H<VkImage>(100);c.tile=27;c.element_bytes=4;
  c.linear_size=640*360*4;c.guest_size=Gen5GuestImageStorageBytes(640,360,27,4);
  pending.depth=true;pending.depth_image.image=H<VkImage>(101);
  pending.depth_aspect=VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT;
  pending.depth_addresses={2000,2500};pending.depth_tiles={24,24};pending.depth_bytes={4,1};pending.depth_publish={true,true};
  pending.depth_linear_sizes={c.linear_size,640u*360u};
  pending.depth_guest_sizes={Gen5GuestImageStorageBytes(640,360,24,4),Gen5GuestImageStorageBytes(640,360,24,1)};
  pending.htile_address=3000;pending.htile_bytes=8;pending.htile_word=0x11223344;
  linear_color.assign(c.linear_size,0);linear_depth.assign(c.linear_size,0);linear_stencil.assign(640u*360u,0);
  fresh_color.assign(c.guest_size,0xa3);fresh_depth.assign(pending.depth_guest_sizes[0],0x71);
  fresh_stencil.assign(pending.depth_guest_sizes[1],0x39);
  auto produce=[] {for(size_t i=0;i<linear_color.size();++i)linear_color[i]=uint8_t(i*31u^(i>>5));
   for(size_t i=0;i<linear_depth.size();++i)linear_depth[i]=uint8_t(i*17u);
   for(size_t i=0;i<linear_stencil.size();++i)linear_stencil[i]=uint8_t(i*7u);};
  if(mode!=41)for(unsigned id=200;id<200+expected_owners;++id){
   Gen5DeferredDrawResources draw;draw.command_buffer=H<VkCommandBuffer>(id);draw.fence=H<VkFence>(id+20);
   draw.bytes=mode==73?Gen5DeferredDrawBytes/16:64;draw.reuse_buffers=true;
   draw.sampled.push_back({{},std::make_unique<uint8_t[]>(4),4,{H<VkImage>(1),H<VkDeviceMemory>(1),H<VkImageView>(1),4}});
   p.deferred_draw_bytes+=draw.bytes;p.deferred_draws.push_back(std::move(draw));++owners;
   ops[id].push_back([=]{assert(inflight&&owners==expected_owners);if(id==199+expected_owners)produce();});
  }else produce();
  bool witness=true;auto ok=PublishGen5PendingColorsLocked(p,mode==43?nullptr:read,write,nullptr,&witness);
  assert(!inflight&&owners==0&&p.deferred_draws.empty()&&p.deferred_draw_bytes==0);
  const bool setup_retry=mode==1||mode==2||mode==3||(mode>=55&&mode<=68);
  const bool failed=mode==5||mode==43||mode==50||mode==52||mode==53||mode==54||mode==69;
  assert(ok==!failed&&witness==!failed);
  if(mode==40||mode==42||setup_retry)assert(submits==2&&p.joint_publication_attempts==0);
  else assert(submits==1);
  assert(p.joint_publication_setup_fallbacks==unsigned(setup_retry));
  assert(p.joint_publication_peak_refusals==unsigned(mode==58||mode==65));
  if(mode==58)assert(allocates==2); // Refused BEFORE allocating the oversized request.
  if(mode==65)assert(allocates==3); // Retile request refused BEFORE crossing actual-byte cap.
  if(mode==50||mode==52||mode==53||mode==54)assert(cache_returns==0&&read_count==0&&write_count==0);
  if(mode==50||mode==53)assert(waits==0&&p.joint_publication_accepted==0&&p.joint_publication_retired==0);
  if(mode==51||mode==52)assert(queue_idles==1&&p.joint_publication_retired==1);
  if(mode==52)assert(p.joint_publication_accepted==1&&p.joint_publication_publications==0);
  if(mode==54)assert(p.joint_publication_accepted==1&&p.joint_publication_retired==0);
  if(mode==69)assert(write_count==1); // Failed canonical write must NEVER be retried.
  if(mode==53||mode==54)assert(p.permanently_failed);
  if(failed){assert(pending.dirty&&pending.publishes==0&&htile_count==0);continue;}
  auto expected=fresh_color;assert(TransformGen5GuestImage(false,linear_color,expected,27,640,360,4,true));assert(published_color==expected);
  expected=fresh_depth;assert(TransformGen5GuestImage(false,linear_depth,expected,24,640,360,4,true));assert(published_depth==expected);
  expected=fresh_stencil;assert(TransformGen5GuestImage(false,linear_stencil,expected,24,640,360,1,true));assert(published_stencil==expected);
  assert(htile_count==1&&!pending.dirty&&pending.publishes==1);
  const bool joint=mode!=40&&mode!=41&&mode!=42&&!setup_retry;
  assert(p.joint_publication_attempts==unsigned(joint)&&p.joint_publication_accepted==unsigned(joint));
  assert(p.joint_publication_publications==unsigned(joint));
  if(joint){assert(submitted_order.size()==expected_owners+1&&submitted_order.back()<200);
   for(unsigned i=0;i<expected_owners;++i)assert(submitted_order[i]==200+i);
   assert(p.joint_publication_draws==expected_owners&&p.deferred_draw_submits==expected_owners&&p.deferred_draw_drains==1&&cache_returns==expected_owners);}
  if(mode==6)assert(p.pending_retile_verification.disabled&&p.pending_retile_outputs==0);
  else if(mode!=3)assert(!p.pending_retile_verification.disabled);
  if(old_oracle&&mode!=6)assert(p.pending_retile_verification.remaining==15&&color_cpu==1);
  if(mode==57)assert(p.pending_retile_candidates==2&&dispatches==1); // Honest recorded attempts, no rollback.
  if(mode==15)assert(p.pending_padding_direct_verification.disabled&&!p.pending_retile_verification.disabled&&p.pending_retile_outputs==0);
  if(mode==70)assert(p.pending_padding_direct_verification.remaining==15&&p.pending_padding_direct_outputs==1&&preserved_count==1);
  if(mode==71)assert(color_cpu==0&&p.pending_padding_direct_outputs==1&&preserved_read_bytes==61440);
  if(setup_retry&&mode!=3)assert(p.pending_retile_verification.remaining==unsigned(old_oracle?15:0)&&p.pending_retile_outputs==1);
 }
}
''')


if __name__ == '__main__':
    unittest.main()

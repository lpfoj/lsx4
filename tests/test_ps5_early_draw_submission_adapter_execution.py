"""Execute production early-submit/drain/publication control flow on the host.

The Vulkan doubles retain individual accepted command buffers until a real
same-queue fence/timeline/idle retirement.  They reject duplicate submissions;
reference counts and a successful empty submit are not retirement witnesses.
No device helper is imported or invoked.
"""
from pathlib import Path
import hashlib
import re
import subprocess
import tempfile
import unittest

from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_joint_publication_wiring_execution as joint
from tests import test_ps5_shared_sampled_pins_adapter_execution as shared
from tests import test_ps5_published_sampled_adapter_execution as published


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
BASELINE = Path('F:/lsx4-astro-diagnostics-20261010/sons-published-sampled-built-source-20261017/vulkan_presenter-final-braces.cpp')
BASELINE_SHA = '0683af211218c456d8d6a707115bf050206be07cb838a7f459834c5c3b6efd84'
CHECKPOINT = 'd99659590358a9880591b74c743dcbb0e2de623ceec9963201fafb109c46814f'


def replace_function(source, prefix, replacement):
    original = support.block(source, prefix)
    assert source.count(original) == 1, prefix
    return source.replace(original, replacement, 1)


class EarlyDrawSubmissionAdapter(unittest.TestCase):
    execute = shared.SharedSampledPinsAdapter.execute

    def source(self):
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(), CHECKPOINT)
        return SOURCE.read_text()

    def add_early_fields(self, text, cpp):
        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#define VK_NO_PROTOTYPES 1\n#include "gen5_early_draw_submission.h"\n#include "gen5_mutable_depth_feedback.h"\n#include "gen5_input_read_dependency.h"\n#include <set>\n' + cpp
        if 'struct Presenter {' not in cpp:
            return cpp
        presenter = support.block(cpp, 'struct Presenter {')
        if 'early_draw_submission' in presenter:
            return cpp
        start = text.index('    bool early_deferred_submit_diagnostic')
        end = text.index('early_draw_submit_draws{};', start) + len('early_draw_submit_draws{};')
        fields = text[start:end]
        return cpp.replace(presenter, presenter[:-1] + '\n' + fields + '}', 1)

    def fixture(self, text, final_release=False):
        """Reuse only existing fixture types, never replace production policy."""
        cpp = (published.PublishedSampledAdapter().publisher(text) if final_release else
               joint.JointPublicationWiring().publisher_fixture())
        cpp = self.add_early_fields(text, cpp)
        presenter = support.block(cpp, 'struct Presenter {')
        if 'resident_attachment_flow' not in presenter:
            cpp = cpp.replace(presenter, presenter[:-1] + '\n    bool resident_attachment_flow{};\n}', 1)
        presenter = support.block(cpp, 'struct Presenter {')
        cpp = cpp.replace(presenter, presenter[:-1] + '\n    bool reference_combat_flow{};\n'
            '    struct { void Close() {} } readonly_buffer_allocations; // This fixture owns no pooled buffers.\n}', 1)
        cpp += '\nvoid* g_gen5_native_batch{};\n'



        extra = r'''
std::set<unsigned> accepted_ids,busy_ids,freed_ids;
std::vector<std::vector<unsigned>> submit_batches;
std::vector<unsigned> fence_coverage;
unsigned submit_attempts{},fail_submit_at{},idle_calls{},expected_live_owners{};
VkResult injected_submit_result=VK_ERROR_OUT_OF_HOST_MEMORY;
VkResult injected_wait_result=VK_SUCCESS;
bool targets_committed{},saw_busy_private_release{};
std::function<void()> acceptance_observer;
void finish_queue(VkResult result){
 if(result==VK_SUCCESS||result==VK_ERROR_DEVICE_LOST){
  busy_ids.clear();inflight=false;retired=result==VK_SUCCESS;
 }
}
'''
        at = cpp.index('struct Presenter {')
        cpp = cpp[:at] + extra + cpp[at:]
        cpp = replace_function(cpp, 'VkResult vkQueueSubmit(', r'''
VkResult vkQueueSubmit(VkQueue queue,uint32_t n,const VkSubmitInfo*info,VkFence fence){
 assert(queue==H<VkQueue>(2)&&n==1&&info->commandBufferCount&&info->commandBufferCount<=17);
 ++submit_attempts;
 if(submit_attempts==fail_submit_at){
  if(injected_submit_result==VK_ERROR_DEVICE_LOST)finish_queue(VK_ERROR_DEVICE_LOST);
  return injected_submit_result;
 }
 ++submits;active_fence=fence;active_signal=0;
 if(info->pNext){const auto*t=static_cast<const VkTimelineSemaphoreSubmitInfo*>(info->pNext);
  assert(!fence&&t->signalSemaphoreValueCount==1);active_signal=*t->pSignalSemaphoreValues;}
 std::vector<unsigned> batch;
 for(unsigned i=0;i<info->commandBufferCount;++i){
  auto id=I(info->pCommandBuffers[i]);assert(id&&accepted_ids.insert(id).second);
  assert(!freed_ids.contains(id));batch.push_back(id);busy_ids.insert(id);submitted_order.push_back(id);
  if(id>=200){assert(targets_committed);assert(owners>=1);if(!fence&&!info->pNext&&acceptance_observer)acceptance_observer();}
 }
 submit_batches.push_back(batch);inflight=true;retired=false;
 // Executing immediately is legal: early GPU commands may run before the CPU
 // prepares another draw.  Owners must remain alive even after execution.
 for(auto id:batch)for(auto&op:ops[id])op();
 return VK_SUCCESS;
}''')
        cpp = replace_function(cpp, 'VkResult wait_gpu()', r'''
VkResult wait_gpu(){
 assert(inflight&&!busy_ids.empty());++waits;
 if(std::any_of(busy_ids.begin(),busy_ids.end(),[](unsigned id){return id>=200;}))
  assert(!expected_live_owners||owners==expected_live_owners);
 fence_coverage.assign(busy_ids.begin(),busy_ids.end());
 for(auto&b:fresh_color)b^=0x3b;
 finish_queue(injected_wait_result);return injected_wait_result;
}''')
        cpp = replace_function(cpp, 'VkResult vkWaitForFences(', r'''
VkResult vkWaitForFences(VkDevice,uint32_t n,const VkFence*f,VkBool32,uint64_t){
 assert(n==1&&*f&&*f==active_fence);return wait_gpu();
}''')
        cpp = replace_function(cpp, 'VkResult vkQueueWaitIdle(', r'''
VkResult vkQueueWaitIdle(VkQueue){
 assert(inflight&&!busy_ids.empty()&&drain_index<drain_results.size());++idle_calls;++queue_idles;
 if(std::any_of(busy_ids.begin(),busy_ids.end(),[](unsigned id){return id>=200;}))
  assert(!expected_live_owners||owners==expected_live_owners);
 const auto result=drain_results[drain_index++];finish_queue(result);return result;
}''')
        cpp = replace_function(cpp, 'void vkFreeCommandBuffers(', r'''
void vkFreeCommandBuffers(VkDevice,VkCommandPool,uint32_t n,const VkCommandBuffer*commands){
 for(unsigned i=0;i<n;++i){auto id=I(commands[i]);assert(!busy_ids.contains(id));
  assert(freed_ids.insert(id).second);if(id>=200){assert(owners);--owners;}ops[id].clear();}
}''')


        cpp = replace_function(cpp, 'void vkUnmapMemory(', r'''
void vkUnmapMemory(VkDevice,VkDeviceMemory){if(inflight)saw_busy_private_release=true;}
''')
        cpp = replace_function(cpp, 'void vkDestroyBuffer(', r'''
void vkDestroyBuffer(VkDevice,VkBuffer,const VkAllocationCallbacks*){if(inflight)saw_busy_private_release=true;}
''')
        cpp = replace_function(cpp, 'void vkFreeMemory(', r'''
void vkFreeMemory(VkDevice,VkDeviceMemory,const VkAllocationCallbacks*){if(inflight)saw_busy_private_release=true;}
''')
        cpp = replace_function(cpp, 'void vkDestroyFence(', r'''
void vkDestroyFence(VkDevice,VkFence fence,const void*){
 assert(!inflight||fence!=active_fence);if(inflight)saw_busy_private_release=true;
}''')
        cpp = replace_function(cpp, 'void vkDestroyDescriptorPool(', r'''
void vkDestroyDescriptorPool(VkDevice,VkDescriptorPool,const void*){if(inflight)saw_busy_private_release=true;}
''')


        cpp = cpp.replace('template<class...A>void destroy_deferred(A...){assert(!inflight);}',
                          'template<class...A>void destroy_deferred(A...){assert(busy_ids.empty());}')
        cpp += '\n' + '\n'.join(support.block(text, name) for name in (
            'VkResult SubmitGen5DeferredDraw(', 'VkResult SubmitGen5DeferredDrawPrefix(')) + '\n'
        return cpp

    def setup(self):
        return r'''
void setup(Presenter&p){
 mode=0;next_id=1;creates=submits=dispatches=color_cpu=read_count=write_count=htile_count=0;
 owners=cache_returns=buffer_returns=allocates=maps=binds=fence_creates=cb_creates=begins=ends=pools=sets=waits=queue_idles=0;
 accepted_ids.clear();busy_ids.clear();freed_ids.clear();submit_batches.clear();fence_coverage.clear();
 submit_attempts=fail_submit_at=idle_calls=expected_live_owners=0;
 injected_submit_result=VK_ERROR_OUT_OF_HOST_MEMORY;injected_wait_result=VK_SUCCESS;
 targets_committed=saw_busy_private_release=inflight=retired=ensured=recorded_compute=false;
 acceptance_observer={};
 preserved_count=0;preserved_read_bytes=0;order.clear();submitted_order.clear();
 published_color.clear();published_depth.clear();published_stencil.clear();
 for(auto&op:ops)op.clear();for(auto&a:allocations)a.clear();drain_results.clear();drain_index=0;
 p.wait_semaphores=timeline_wait;p.joint_publication_diagnostic=true;p.pending_retile_verification.remaining=0;
 auto&l=p.physical_properties.limits;l.maxComputeWorkGroupInvocations=l.maxComputeWorkGroupSize[0]=128;
 l.maxComputeWorkGroupCount[0]=l.maxComputeWorkGroupCount[1]=65535;l.maxPerStageDescriptorStorageBuffers=l.maxDescriptorSetStorageBuffers=2;
 l.maxPushConstantsSize=32;l.minStorageBufferOffsetAlignment=256;l.maxStorageBufferRange=128u*1024u*1024u;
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
}
void produce(unsigned id){
 assert(inflight&&owners&&targets_committed);
 for(size_t i=0;i<linear_color.size();++i)linear_color[i]=uint8_t(i*31u^(i>>5)^id);
 for(size_t i=0;i<linear_depth.size();++i)linear_depth[i]=uint8_t(i*17u^id);
 for(size_t i=0;i<linear_stencil.size();++i)linear_stencil[i]=uint8_t(i*7u^id);
}
void enqueue(Presenter&p,unsigned id,size_t bytes=64){
 assert(id>=200&&id<216&&Gen5DeferredDrawFits(p.deferred_draws.size(),p.deferred_draw_bytes,bytes));
 Gen5DeferredDrawResources draw;draw.command_buffer=H<VkCommandBuffer>(id);draw.fence=H<VkFence>(id+20);
 draw.bytes=bytes;draw.reuse_buffers=true;
 draw.sampled.push_back({{},std::make_unique<uint8_t[]>(4),4,
  {H<VkImage>(1),H<VkDeviceMemory>(1),H<VkImageView>(1),4}});
 draw.sampled.back().shared_candidate=true;
 ops[id].push_back([=]{produce(id);});++owners;
 assert(SubmitGen5DeferredDraw(p,std::move(draw))==VK_SUCCESS);
}
void kick(Presenter&p){
 const auto before=waits+idle_calls;
 assert(SubmitGen5DeferredDrawPrefix(p,targets_committed)==VK_SUCCESS);
 assert(waits+idle_calls==before); // Accepting early work is NEVER a CPU wait.
}
void check_published(){
 assert(!inflight&&busy_ids.empty()&&retired);
 auto expected=fresh_color;assert(TransformGen5GuestImage(false,linear_color,expected,27,640,360,4,true));assert(published_color==expected);
 expected=fresh_depth;assert(TransformGen5GuestImage(false,linear_depth,expected,24,640,360,4,true));assert(published_depth==expected);
 expected=fresh_stencil;assert(TransformGen5GuestImage(false,linear_stencil,expected,24,640,360,1,true));assert(published_stencil==expected);
 assert(htile_count==1&&!g_pending_colors.dirty&&g_pending_colors.publishes==1);
}
'''

    def test_actual_early_prefix_suffix_and_publication_only_retire_every_owner_once(self):
        text = self.source()
        self.execute(self.fixture(text) + self.setup() + r'''
int main(){
 for(bool timeline:{false,true})for(unsigned total:{1u,2u,3u,4u,16u})for(unsigned prefix:{1u,16u}){
  if(prefix>total)continue;
  Presenter p;setup(p);g_readback_batch_enabled=timeline;p.early_deferred_submit_diagnostic=true;
  for(unsigned i=0;i<prefix;++i)enqueue(p,200+i,Gen5DeferredDrawBytes/16);
  // This call cannot submit before the actual target owner was committed.
  kick(p);assert(submit_attempts==0&&!p.early_draw_submission.AcceptedPrefix()&&owners==prefix);
  targets_committed=true;kick(p);
  assert(submits==1&&waits==0&&busy_ids.size()==prefix&&owners==prefix);
  assert(p.early_draw_submission.AcceptedPrefix()==prefix);
  for(unsigned i=prefix;i<total;++i){enqueue(p,200+i,Gen5DeferredDrawBytes/16);kick(p);}
  const auto early_batches=1+(total-prefix)/2;
  const auto accepted=prefix+2*((total-prefix)/2);
  assert(submits==early_batches&&owners==total&&p.deferred_draws.size()==total);
  assert(p.early_draw_submission.AcceptedPrefix()==accepted);
  assert(p.early_draw_submit_draws==accepted&&p.deferred_draw_submits==accepted);
  assert(p.deferred_draw_bytes==total*(Gen5DeferredDrawBytes/16));
  for(unsigned i=0;i<total;++i){assert(p.deferred_draws[i].submitted==(i<accepted));
   assert(!p.deferred_draws[i].shared_retired_success);}
  expected_live_owners=total;bool witness=false;
  assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness)&&witness);
  check_published();assert(owners==0&&p.deferred_draws.empty()&&!p.deferred_draw_bytes);
  assert(submit_batches.size()==early_batches+1&&submit_batches[0].size()==prefix);
  assert(submit_batches.back().size()==total-accepted+1&&submit_batches.back().back()<200);
  for(unsigned i=0;i<prefix;++i)assert(submit_batches[0][i]==200+i);
  for(unsigned b=1;b<early_batches;++b){assert(submit_batches[b].size()==2);
   for(unsigned j=0;j<2;++j)assert(submit_batches[b][j]==200+prefix+2*(b-1)+j);}
  for(unsigned i=accepted;i<total;++i)assert(submit_batches.back()[i-accepted]==200+i);
  assert(accepted_ids.size()==total+1&&freed_ids.size()==total+1&&cache_returns==total);
  assert(waits==1&&idle_calls==0&&fence_coverage.size()==total+1);
  assert(!p.early_draw_submission.AcceptedPrefix()&&!p.early_draw_submission.PrefixAttempted());
 }
}
''', preamble='')

    def test_actual_drain_empty_suffix_and_rejected_tail_preserve_accepted_prefix(self):
        text = self.source()
        self.execute(self.fixture(text) + self.setup() + r'''
int main(){
 for(unsigned total:{1u,2u,16u})for(unsigned scenario=0;scenario<7;++scenario){
  Presenter p;setup(p);p.early_deferred_submit_diagnostic=true;targets_committed=true;
  enqueue(p,200);kick(p);assert(inflight&&owners==1&&submits==1);
  for(unsigned i=1;i<total;++i)enqueue(p,200+i);
  expected_live_owners=total;
  if(scenario==1){injected_wait_result=VK_TIMEOUT;drain_results={VK_SUCCESS};}
  if(scenario==2){injected_wait_result=VK_ERROR_OUT_OF_HOST_MEMORY;drain_results={VK_SUCCESS};}
  if(scenario==3){fail_submit_at=2;drain_results={VK_SUCCESS};}
  if(scenario==4){fail_submit_at=2;injected_submit_result=VK_ERROR_DEVICE_LOST;}
  if(scenario==5){injected_wait_result=VK_ERROR_DEVICE_LOST;}
  if(scenario==6){injected_wait_result=VK_TIMEOUT;drain_results={VK_ERROR_OUT_OF_HOST_MEMORY,VK_SUCCESS};}
  if(total==1&&scenario==0)drain_results={VK_SUCCESS};
  if(total==1&&scenario==3)drain_results={VK_SUCCESS};
  if(total==1&&scenario==4)drain_results={VK_ERROR_DEVICE_LOST};
  if(total==1&&scenario==5)drain_results={VK_ERROR_DEVICE_LOST};
  // With no suffix the real implementation must wait for the accepted prefix,
  // not call the old empty-submit shortcut. The queue-idle result is injected.
  if(total==1&&scenario==1)drain_results={VK_SUCCESS};
  if(total==1&&scenario==2)drain_results={VK_ERROR_OUT_OF_HOST_MEMORY,VK_SUCCESS};
  if(total==1&&scenario==6)drain_results={VK_ERROR_OUT_OF_HOST_MEMORY,VK_SUCCESS};
  auto result=DrainGen5DeferredDraws(p);
  assert(!inflight&&busy_ids.empty()&&!owners&&p.deferred_draws.empty()&&!p.deferred_draw_bytes);
  assert(accepted_ids.contains(200)&&freed_ids.contains(200));
  assert(!p.early_draw_submission.AcceptedPrefix());
  if(total==1){assert(submits==1&&waits==0&&idle_calls>=1);}
  else if(scenario==3||scenario==4){assert(submits==1&&submit_attempts==2);}
  else {assert(submits==2&&accepted_ids.size()==total&&submit_batches[1].size()==total-1);}
  if(scenario==4||scenario==5)assert(p.permanently_failed&&result==VK_ERROR_DEVICE_LOST&&cache_returns==0);
  else if(scenario==2||(scenario==3&&total>1)||scenario==6)assert(result!=VK_SUCCESS&&cache_returns==0);
  else assert(result==VK_SUCCESS&&cache_returns==total);
 }
}
''', preamble='')

    def test_actual_setup_fallback_and_final_failures_never_resubmit_or_publish_busy_bytes(self):
        text = self.source()
        self.execute(self.fixture(text) + self.setup() + r'''
int main(){
 for(bool timeline:{false,true})for(unsigned total:{1u,2u})for(unsigned scenario=0;scenario<12;++scenario){
  Presenter p;setup(p);g_readback_batch_enabled=timeline;p.early_deferred_submit_diagnostic=true;
  targets_committed=true;enqueue(p,200);kick(p);if(total==2)enqueue(p,201);
  expected_live_owners=total;
  if(scenario==1)mode=1; // Private readback allocation refused before a final submit.
  if(scenario==2)mode=2; // Already-created private readback is released while prefix is busy.
  if(scenario==3)mode=56; // Begin command buffer failure.
  if(scenario==4)mode=57; // End command buffer failure after recording.
  if(scenario==5)mode=62; // Mutable descriptor allocation failure.
  if(scenario==6){fail_submit_at=2;drain_results={VK_SUCCESS};}
  if(scenario==7){injected_wait_result=VK_TIMEOUT;drain_results={VK_SUCCESS};}
  if(scenario==8){injected_wait_result=VK_ERROR_OUT_OF_HOST_MEMORY;drain_results={VK_SUCCESS};}
  if(scenario==9){fail_submit_at=2;injected_submit_result=VK_ERROR_DEVICE_LOST;}
  if(scenario==10)injected_wait_result=VK_ERROR_DEVICE_LOST;
  if(scenario==11)mode=69; // Canonical write failure is not retried.
  if(total==1&&scenario>=1&&scenario<=5)drain_results={VK_SUCCESS};
  bool witness=true;const bool ok=PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness);
  assert(!inflight&&busy_ids.empty()&&!owners&&p.deferred_draws.empty()&&!p.deferred_draw_bytes);
  assert(accepted_ids.contains(200)&&freed_ids.contains(200));
  assert(!p.early_draw_submission.AcceptedPrefix());
  const bool failed=scenario==6||scenario==8||scenario==9||scenario==10||scenario==11;
  assert(ok==!failed&&witness==!failed);
  if(!failed)check_published();
  else {assert(g_pending_colors.dirty&&!g_pending_colors.publishes&&!htile_count);
   if(scenario!=11)assert(!read_count&&!write_count);else assert(write_count==1);}
  if(scenario==6||scenario==9){assert(submits==1&&submit_attempts==2&&accepted_ids.size()==1);}
  if(scenario==6)assert(idle_calls==1); // Rejected final submit did not retire prefix.
  if(scenario==8)assert(idle_calls==1&&cache_returns==0);
  if(scenario==9||scenario==10)assert(p.permanently_failed&&cache_returns==0);
  if(scenario>=1&&scenario<=5){assert(p.joint_publication_setup_fallbacks==1);
   assert(submits==(total==1?2u:3u));if(scenario>=2)assert(saw_busy_private_release);}
 }
}
''', preamble='')

    def test_actual_final_release_seeds_only_fully_published_retired_output_and_fresh_padding(self):
        text = self.source()
        setup = self.setup().replace('c.address=1000;', 'c.address=0x10000;')
        self.execute(self.fixture(text, final_release=True) + setup + r'''
void configure_seed(Presenter&p){
 p.graphics_cpu_linear_upload_diagnostic=p.graphics_sampled_shared_pins_diagnostic=true;
 auto&c=g_pending_colors.slots[0];c.memory=H<VkDeviceMemory>(101);c.view=H<VkImageView>(102);
 c.allocation_bytes=c.guest_size;c.allocation_pool_eligible=true;g_pending_colors.depth_image.image=H<VkImage>(103);
 constexpr auto usage=VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
 c.sampled_creation.image={VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,nullptr,0,VK_IMAGE_TYPE_2D,VK_FORMAT_R8G8B8A8_UNORM,
  {640,360,1},1,1,VK_SAMPLE_COUNT_1_BIT,VK_IMAGE_TILING_OPTIMAL,usage,VK_SHARING_MODE_EXCLUSIVE,0,nullptr,VK_IMAGE_LAYOUT_UNDEFINED};
 c.sampled_creation.view={VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,nullptr,0,c.image,VK_IMAGE_VIEW_TYPE_2D,VK_FORMAT_R8G8B8A8_UNORM,
  {VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY},
  {VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1}};c.sampled_creation.generation=1;c.sampled_creation.admitted=true;
}
int main(){
 for(bool early:{false,true})for(bool timeline:{false,true})for(unsigned total:{1u,2u})for(unsigned scenario=0;scenario<6;++scenario){
  Presenter p;setup(p);configure_seed(p);g_readback_batch_enabled=timeline;p.early_deferred_submit_diagnostic=early;
  color_layout=VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;general_recorded=general_executed=0;
  dropped_images.clear();returned_images.clear();write_seen=fail_write_at=0;
  capture_oom=adopt_oom=arm_adopt_oom=pool_accept=false;targets_committed=true;
  enqueue(p,200);kick(p);if(total==2)enqueue(p,201);expected_live_owners=total;
  if(scenario==1)fail_write_at=1;if(scenario==2)fail_write_at=2;if(scenario==3)fail_write_at=4;
  if(scenario==4){injected_wait_result=VK_ERROR_OUT_OF_HOST_MEMORY;drain_results={VK_SUCCESS};}
  if(scenario==5){injected_wait_result=VK_TIMEOUT;drain_results={VK_SUCCESS};}
  const auto guest_size=g_pending_colors.slots[0].guest_size;
  ReleaseGen5PendingColorsLocked(p,read,write,nullptr);
  assert(!inflight&&busy_ids.empty()&&!owners&&p.deferred_draws.empty()&&!g_pending_colors.active);
  const bool seed=scenario==0||scenario==5;
  assert(p.graphics_published_sampled_seeds==unsigned(seed));
  assert(p.graphics_sampled_shared_images.LiveOwners()==unsigned(seed));
  assert(accepted_ids.size()==total+1&&submits==unsigned(early?2:1));
  if(seed){
   assert(general_executed==1&&color_layout==VK_IMAGE_LAYOUT_GENERAL&&g_pending_colors.publishes==1);
   Gen5PublishedSampledImage shape{0x10000,640,360,27,4,VK_FORMAT_R8G8B8A8_UNORM,guest_size,linear_color.size()};
   Gen5PublishedSampledKey key{};assert(TryMakeGen5PublishedSampledKey(shape,published_color,key));
   auto pin=p.graphics_sampled_shared_images.FindReady(key,published_color,1);assert(pin&&pin->ResourceValue().published_sampled_seed);
   auto expected=fresh_color;assert(TransformGen5GuestImage(false,linear_color,expected,27,640,360,4,true));
   assert(published_color==expected&&std::equal(pin->Source().begin(),pin->Source().end(),expected.begin()));
   expected=fresh_depth;assert(TransformGen5GuestImage(false,linear_depth,expected,24,640,360,4,true));assert(published_depth==expected);
   expected=fresh_stencil;assert(TransformGen5GuestImage(false,linear_stencil,expected,24,640,360,1,true));assert(published_stencil==expected&&htile_count==1);
   auto changed=published_color;changed.back()^=1;assert(!p.graphics_sampled_shared_images.FindReady(key,changed,1));
   assert(std::count(dropped_images.begin(),dropped_images.end(),100)==0);
   p.graphics_sampled_shared_images.ClearLookup();assert(std::count(dropped_images.begin(),dropped_images.end(),100)==0);
   pin.reset();assert(std::count(dropped_images.begin(),dropped_images.end(),100)==1);
  }else {assert(!p.graphics_sampled_shared_images.CachedEntries()&&!g_pending_colors.publishes);
   assert(std::count(dropped_images.begin(),dropped_images.end(),100)==1);}
  if(scenario>=1&&scenario<=3)assert(write_seen==fail_write_at);
  if(scenario==4)assert(!read_count&&!write_count&&idle_calls==1);
 }
}
''', preamble='')

    def test_actual_rejected_early_off_after_accept_and_direct_clear_do_not_drop_owners(self):
        text = self.source()
        self.execute(self.fixture(text) + self.setup() + r'''
int main(){
 for(unsigned scenario=0;scenario<6;++scenario){
  Presenter p;setup(p);p.early_deferred_submit_diagnostic=scenario!=0;targets_committed=true;
  enqueue(p,200);if(scenario==1){fail_submit_at=1;}
  if(scenario==5){fail_submit_at=1;injected_submit_result=VK_ERROR_DEVICE_LOST;}
  const auto kick_result=SubmitGen5DeferredDrawPrefix(p,true);
  assert(owners==1&&p.deferred_draws.size()==1&&waits==0&&idle_calls==0);
  if(scenario==0)assert(!submit_attempts&&!p.early_draw_submission.PrefixAttempted());
  else if(scenario==1){assert(kick_result==VK_SUCCESS&&submit_attempts==1&&submits==0);
   assert(p.early_draw_submission.PrefixAttempted()&&!p.early_draw_submission.AcceptedPrefix());
   kick(p);assert(submit_attempts==1);}
  else if(scenario==5){assert(kick_result==VK_ERROR_DEVICE_LOST&&p.permanently_failed&&!inflight);}
  else {assert(inflight&&submits==1&&p.early_draw_submission.AcceptedPrefix()==1);}
  if(scenario==2)p.early_deferred_submit_diagnostic=false; // OFF cannot revoke an accepted owner.
  expected_live_owners=1;
  if(scenario==3||scenario==4){
   if(scenario==3)drain_results={VK_SUCCESS};else drain_results={VK_ERROR_OUT_OF_HOST_MEMORY,VK_SUCCESS};
   ClearGen5DeferredDrawsAfterRetirement(p);assert(idle_calls>=1&&submits==1&&!owners&&!inflight);
  }else if(scenario==5){ClearGen5DeferredDrawsAfterRetirement(p);assert(!owners&&!inflight&&!cache_returns);}
  else {bool witness=false;assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness)&&witness);
   check_published();assert(owners==0&&accepted_ids.size()==2&&submits==unsigned(scenario==2?2:1));}
  assert(!p.early_draw_submission.AcceptedPrefix()&&!p.early_draw_submission.PrefixAttempted());
 }
}
''', preamble='')

    def test_actual_post_target_commit_callsite_and_original_total_bound(self):
        text = self.source()
        start = text.index('bool ExecuteVulkanGen5Graphics(')
        gfx = text[start:text.index('std::uint64_t GetVulkanPresentCount()', start)]
        commit = support.block(gfx, '    if (defer_colors) {\n        if (pending_colors.stale)')
        bound = support.block(gfx, '        if (deferred_submission && !Gen5DeferredDrawFits(')
        cpp = self.fixture(text, final_release=True)
        setup = self.setup().replace('c.address=1000;', 'c.address=0x10000;')
        self.execute(cpp + setup + r'''
bool MakeRoom(Presenter&presenter,size_t deferred_bytes){
 bool deferred_submission=true;VkResult result=VK_SUCCESS;
 const auto fail=[](const char*,VkResult){return false;};
 // This test isolates queue retirement. The actual allocation measurement and
 // post-drain recharge execute separately in test_ps5_shared_batch_budget_execution.
 const auto measure_deferred_bytes=[]{};
''' + bound + r'''
 return true;
}
bool Commit(Presenter&presenter,bool copied,bool stale,bool deferred_submission,bool defer_colors=true){
 auto&pending_colors=g_pending_colors;pending_colors={};pending_colors.stale=stale;
 g_pending_colors_active.store(false);
 uint64_t defer_signature=0x12345678;unsigned render_width=640,render_height=360,color_count=1,color_mask=1;
 struct Native{VkImage image{};VkDeviceMemory memory{};VkImageView view{};VkDeviceSize allocation_bytes{};
  unsigned element_bytes=4;size_t linear_size=640*360*4,guest_size=Gen5GuestImageStorageBytes(640,360,27,4);
  Gen5ImageAllocationKey allocation_key{};bool allocation_pool_eligible{},pending_adopted{};
  VkImageAspectFlags aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT;
  Gen5PublishedSampledCreation published_sampled_creation;} ;
 std::array<Native,1>color_images;auto&c=color_images[0];c.image=H<VkImage>(100);c.memory=H<VkDeviceMemory>(101);c.view=H<VkImageView>(102);
 c.allocation_bytes=c.guest_size;c.allocation_key[0]=0x99;
 Native depth_target;depth_target.image=H<VkImage>(103);depth_target.memory=H<VkDeviceMemory>(104);depth_target.view=H<VkImageView>(105);
 depth_target.allocation_bytes=1000;depth_target.allocation_key[0]=0xaa;
 struct Color{uint64_t address=0x10000;unsigned tile=27;};
 struct{struct{std::array<Color,1>slots;}color_targets;}draw;
 struct Face{unsigned write_mask=0x5a;};
 struct{uint64_t depth_address=2000,htile_address=3000;bool depth_write=true,stencil_test=true;Face front,back;}depth_attachment;
 std::array<uint64_t,2>depth_addresses{2000,2500};std::array<unsigned,2>depth_tiles{24,24},depth_bytes{4,1};
 std::array<size_t,2>depth_linear_sizes{640u*360u*4u,640u*360u};
 std::array<std::vector<uint8_t>,2>depth_guest_snapshots{
  std::vector<uint8_t>(Gen5GuestImageStorageBytes(640,360,24,4)),std::vector<uint8_t>(Gen5GuestImageStorageBytes(640,360,24,1))};
 std::vector<uint8_t>depth_htile_snapshot(8);
 struct{uint32_t expanded_word=0x11223344;bool clear_depth=true,clear_stencil=true;}depth_htile;
 bool defer_depth=true,adopt_depth=false,adopt_colors=false;VkResult result=VK_SUCCESS;
 auto submitted_read_bytes=read;auto submitted_write_bytes=write;void*submitted_memory_context=nullptr;
 const auto fail=[](const char*,VkResult){return false;};
''' + commit + r'''
 return true;
}
int main(){
 for(unsigned scenario=0;scenario<5;++scenario){
  Presenter p;setup(p);p.early_deferred_submit_diagnostic=true;targets_committed=true;enqueue(p,200);
  acceptance_observer=[&]{auto&q=g_pending_colors;
   assert(q.active&&q.dirty&&!q.stale&&q.signature==0x12345678&&q.device==p.device);
   assert(q.width==640&&q.height==360&&q.mask==1&&q.slots[0].image==H<VkImage>(100));
   assert(q.slots[0].address==0x10000&&q.slots[0].allocation_key[0]==0x99);
   assert(q.depth&&q.depth_image.image==H<VkImage>(103)&&q.depth_image.allocation_key[0]==0xaa);
   assert((q.depth_addresses==std::array<uint64_t,2>({2000,2500})&&q.depth_publish[0]&&q.depth_publish[1]));
   assert(q.htile_address==3000&&q.htile_bytes==8&&q.htile_word==0x11223344);
   assert(g_pending_colors_active.load());};
  const bool copied=scenario!=1,stale=scenario==2,deferred=scenario!=3,defer_colors=scenario!=4;
  assert(Commit(p,copied,stale,deferred,defer_colors));
  assert(p.early_draw_submit_attempts==unsigned(scenario==0));
  if(scenario==0){assert(inflight&&owners==1);drain_results={VK_SUCCESS};ClearGen5DeferredDrawsAfterRetirement(p);}
  else if(owners){assert(!inflight);ClearGen5DeferredDrawsAfterRetirement(p);}
  assert(!owners&&!inflight);acceptance_observer={};
 }
 // The actual unchanged bound considers ALL retained owners, including the
 // accepted prefix. Early submission creates no seventeenth ownership slot.
 for(unsigned shape=0;shape<3;++shape){
  Presenter p;setup(p);p.early_deferred_submit_diagnostic=true;targets_committed=true;
  unsigned count=shape==0?16:1;size_t bytes=shape==0?Gen5DeferredDrawBytes/16:shape==1?Gen5DeferredDrawBytes:64;
  for(unsigned i=0;i<count;++i)enqueue(p,200+i,bytes);
  kick(p);assert(p.early_draw_submission.AcceptedPrefix()==count);expected_live_owners=count;
  if(shape<2)drain_results={VK_SUCCESS};assert(MakeRoom(p,1));
  if(shape<2){assert(p.deferred_draws.empty()&&!owners&&!inflight&&idle_calls==1);}
  else {assert(p.deferred_draws.size()==1&&owners==1&&inflight);drain_results={VK_SUCCESS};ClearGen5DeferredDrawsAfterRetirement(p);}
 }
}
''', preamble='')

    def test_whole_ps4_preprocessed_tokens_preserve_measured_baseline(self):
        self.source()
        self.assertEqual(hashlib.sha256(BASELINE.read_bytes()).hexdigest(), BASELINE_SHA)
        compiler, env, msvc = support.compiler_command(); tokens = []
        with tempfile.TemporaryDirectory(prefix='lsx4-early-submit-ps4-') as directory:
            cpp = Path(directory) / 'compare.cpp'
            for path in (BASELINE, SOURCE):
                body = re.sub(r'^\s*#include[^\n]*', '', path.read_text(), flags=re.M)
                cpp.write_text('#define __ANDROID__ 1\n' + body.replace('__LINE__', 'TEST_SOURCE_LINE'))
                args = ['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]
                result = subprocess.run(compiler + args, cwd=directory, env=env,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]', result.stdout))
        self.assertEqual(tokens[0], tokens[1])

    def test_actual_strict_title_selector_and_off_default(self):
        text = self.source(); captured = []
        fixture = joint.retile_publication.PendingRetilePublication()
        fixture.execute = captured.append
        fixture.test_exact_title_marker_and_same_submission_publication_wiring()
        self.execute(captured[0].replace('diag-ps5-pending-gpu-retile-scoped',
                                       'diag-ps5-early-deferred-submit-scoped'), preamble='')
        refresh = support.block(text, 'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        self.assertIn('std::chrono::seconds(2)', refresh)
        self.assertIn('presenter.early_deferred_submit_diagnostic=\n'
                      '        Ps5TitleScopedDiagnosticEnabled("diag-ps5-early-deferred-submit-scoped")', refresh)
        self.assertNotIn('early_draw_submission.Reset', refresh)
        cpp = self.fixture(text)
        self.execute(cpp + self.setup() + r'''
int main(){
 Presenter p;assert(!p.early_deferred_submit_diagnostic&&!p.early_draw_submission.PrefixAttempted());
 setup(p);targets_committed=true;enqueue(p,200);kick(p);
 assert(!submits&&!submit_attempts&&!p.early_draw_submission.PrefixAttempted());
 bool witness=false;assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness)&&witness);
 check_published();assert(submits==1&&waits==1&&owners==0);
}
''', preamble='')


if __name__ == '__main__':
    unittest.main()

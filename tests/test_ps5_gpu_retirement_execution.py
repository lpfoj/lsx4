"""Execute production PS5 submission/retirement functions with Vulkan doubles.

Timeout and host-wait errors are not evidence that submitted resources can be
destroyed. These tests verify actual call ordering, not just source markers.
"""
from pathlib import Path
import re
import unittest

from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
PRESENTER = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'

PREAMBLE = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <span>
#include <thread>
#include <vector>
using VkResult=int; using VkDevice=int; using VkQueue=int;
using VkFence=int; using VkSemaphore=int; using VkCommandBuffer=int;
constexpr int VK_SUCCESS=0, VK_TIMEOUT=2, VK_ERROR_DEVICE_LOST=-4;
constexpr int VK_ERROR_OUT_OF_HOST_MEMORY=-1, VK_ERROR_OUT_OF_DEVICE_MEMORY=-2;
constexpr int VK_ERROR_UNKNOWN=-13, VK_NULL_HANDLE=0, VK_TRUE=1;
constexpr int VK_STRUCTURE_TYPE_TIMELINE_SEMAPHORE_SUBMIT_INFO=1;
constexpr int VK_STRUCTURE_TYPE_SUBMIT_INFO=2, VK_STRUCTURE_TYPE_SEMAPHORE_WAIT_INFO=3;
struct VkTimelineSemaphoreSubmitInfo {
 int sType; const void* pNext{}; unsigned waitSemaphoreValueCount{};
 const uint64_t* pWaitSemaphoreValues{}; unsigned signalSemaphoreValueCount{};
 const uint64_t* pSignalSemaphoreValues{};
};
struct VkSubmitInfo {
 int sType; const void* pNext{}; unsigned waitSemaphoreCount{};
 const VkSemaphore* pWaitSemaphores{}; const unsigned* pWaitDstStageMask{};
 unsigned commandBufferCount{}; const VkCommandBuffer* pCommandBuffers{};
 unsigned signalSemaphoreCount{}; const VkSemaphore* pSignalSemaphores{};
};
struct VkSemaphoreWaitInfo {
 int sType; const void* pNext; unsigned flags, semaphoreCount;
 const VkSemaphore* pSemaphores; const uint64_t* pValues;
};
struct Presenter {
 VkDevice device=1; VkQueue queue=2;
 bool timeline_semaphore_supported=true; VkSemaphore retirement_timeline=3;
 bool permanently_failed=false;
 uint64_t retirement_timeline_value=0;
 VkResult (*wait_semaphores)(VkDevice,const VkSemaphoreWaitInfo*,uint64_t)=nullptr;
};
bool g_readback_batch_enabled=false;
struct Stats {std::atomic<uint64_t> fallbacks{0}, retirement_waits{0};};
Stats g_readback_batch_stats;
// Accounting is observational; keep the real retirement functions intact.
enum class Ps5Accounting {SubmitWait};
struct Ps5AccountingScope {explicit Ps5AccountingScope(Ps5Accounting){}};
constexpr int ANDROID_LOG_WARN=5;
int gettid(){return 1;}
template<class... Args> int __android_log_print(Args...){return 0;}
thread_local const char* g_submit_label_kind="test";
thread_local std::array<uint64_t,3> g_submit_label{};
thread_local std::chrono::steady_clock::time_point g_wait_started{};
std::vector<int> calls; std::vector<VkResult> drains;
VkResult submit_result=VK_SUCCESS, wait_result=VK_SUCCESS;
bool pending=false, lost=false; unsigned drain_index=0, logs=0, records=0;
uint64_t expected_timeout=23, expected_signal=1;
void LogFailure(const char*,VkResult){++logs;}
void RecordDriverQueueSubmit(uint64_t logical,size_t count,bool){
 assert(logical>=1 && count>0); ++records;
}
void reset(){
 calls.clear(); drains.clear(); drain_index=logs=records=0;
 pending=lost=false; submit_result=wait_result=VK_SUCCESS;
 g_readback_batch_stats.fallbacks.store(0);
 g_readback_batch_stats.retirement_waits.store(0);
 expected_timeout=23; expected_signal=1;
}
void complete(VkResult result){
 if(result==VK_SUCCESS || result==VK_ERROR_DEVICE_LOST) pending=false;
 if(result==VK_ERROR_DEVICE_LOST) lost=true;
}
VkResult vkQueueSubmit(VkQueue queue,unsigned count,const VkSubmitInfo* info,VkFence fence){
 calls.push_back(1); assert(queue==2 && count==1 && info->commandBufferCount==2);
 assert(info->pCommandBuffers[0]==11 && info->pCommandBuffers[1]==12);
 if(info->pNext){
  const auto* timeline=static_cast<const VkTimelineSemaphoreSubmitInfo*>(info->pNext);
  assert(fence==0 && timeline->signalSemaphoreValueCount==1);
  assert(*timeline->pSignalSemaphoreValues==expected_signal);
  assert(info->signalSemaphoreCount==1 && *info->pSignalSemaphores==3);
 }else{assert(fence==7 && info->signalSemaphoreCount==0);}
 if(submit_result==VK_SUCCESS) pending=true;
 return submit_result;
}
VkResult vkWaitForFences(VkDevice device,unsigned count,const VkFence* fence,int all,uint64_t timeout){
 calls.push_back(2); assert(device==1 && count==1 && *fence==7 && all==VK_TRUE);
 assert(timeout==expected_timeout && pending); complete(wait_result); return wait_result;
}
VkResult timeline_wait(VkDevice device,const VkSemaphoreWaitInfo* info,uint64_t timeout){
 calls.push_back(3); assert(device==1 && info->semaphoreCount==1);
 assert(*info->pSemaphores==3 && *info->pValues==expected_signal);
 assert(timeout==expected_timeout && pending); complete(wait_result); return wait_result;
}
VkResult vkQueueWaitIdle(VkQueue queue){
 calls.push_back(4); assert(queue==2 && pending);
 assert(drain_index<drains.size()); const auto result=drains[drain_index++];
 complete(result); return result;
}
void cleanup(){assert(!pending); calls.push_back(5);}
'''


class Ps5GpuRetirement(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def helpers(self):
        text = PRESENTER.read_text()
        return PREAMBLE + support.block(text, 'class SlowSubmitReport') + ';\n' + '\n'.join(support.block(text, name) for name in (
            'VkResult RetireSubmittedQueueAfterWaitFailure(',
            'VkResult WaitForSubmittedFenceAndRetire(',
            'VkResult SubmitCommandBuffersAndRetire(')
        ) + r'''
const VkCommandBuffer commands[]{11,12};
VkResult submit(Presenter& p,bool readback=true){
 return SubmitCommandBuffersAndRetire(p,commands,7,readback,0,expected_timeout);
}
'''

    def test_success_empty_failed_submit_and_timeline_admission(self):
        self.execute(self.helpers() + r'''
int main(){
 for(int mode=0;mode<6;++mode){
  reset(); Presenter p; p.wait_semaphores=timeline_wait;
  g_readback_batch_enabled=mode!=0;
  if(mode==2)p.timeline_semaphore_supported=false;
  if(mode==3)p.retirement_timeline=0;
  if(mode==4)p.wait_semaphores=nullptr;
  const bool readback=mode!=5, timeline=mode==1;
  assert(submit(p,readback)==VK_SUCCESS); cleanup();
  assert(calls==std::vector<int>({1,timeline?3:2,5}));
  assert(records==1 && logs==0 && drains.empty());
  assert(g_readback_batch_stats.retirement_waits==unsigned(timeline));
  assert(g_readback_batch_stats.fallbacks==unsigned(mode>=2 && mode<=4));
  assert(p.retirement_timeline_value==unsigned(timeline));
 }
 reset(); Presenter p; p.wait_semaphores=timeline_wait;
 assert(SubmitCommandBuffersAndRetire(p,{},7,true,1,23)==VK_SUCCESS);
 assert(calls.empty() && records==0); cleanup();
 for(bool timeline:{false,true}){
  reset(); g_readback_batch_enabled=timeline;
  submit_result=VK_ERROR_OUT_OF_HOST_MEMORY;
  assert(submit(p)==submit_result); cleanup();
  assert(calls==std::vector<int>({1,5}) && records==0 && logs==0);
 }
}
''')

    def test_timeout_drain_memory_errors_and_device_loss_before_cleanup(self):
        self.execute(self.helpers() + r'''
int main(){
 for(bool timeline:{false,true}){
  for(int scenario=0;scenario<7;++scenario){
   reset(); Presenter p; p.wait_semaphores=timeline_wait;
   g_readback_batch_enabled=timeline;
   wait_result=scenario==2?VK_ERROR_OUT_OF_HOST_MEMORY:
               scenario==3?VK_ERROR_DEVICE_LOST:VK_TIMEOUT;
   if(scenario==0 || scenario==2)drains={VK_SUCCESS};
   if(scenario==1)drains={VK_ERROR_OUT_OF_HOST_MEMORY,VK_SUCCESS};
   if(scenario==4)drains={VK_ERROR_OUT_OF_DEVICE_MEMORY,VK_ERROR_UNKNOWN,VK_SUCCESS};
   if(scenario==5)drains={VK_ERROR_DEVICE_LOST};
   if(scenario==6)drains={VK_ERROR_OUT_OF_HOST_MEMORY,VK_ERROR_DEVICE_LOST};
   const auto result=submit(p); cleanup();
   const auto expected=scenario==0?VK_SUCCESS:
       scenario==4?VK_ERROR_OUT_OF_DEVICE_MEMORY:
       (scenario==3 || scenario>=5)?VK_ERROR_DEVICE_LOST:VK_ERROR_OUT_OF_HOST_MEMORY;
   assert(result==expected && !pending && records==1);
   assert(lost==(expected==VK_ERROR_DEVICE_LOST));
   assert(p.permanently_failed==lost);
   assert(calls.front()==1 && calls[1]==(timeline?3:2) && calls.back()==5);
   assert(drain_index==drains.size());
   assert(logs==(scenario==3?0u:(scenario==1 || scenario==4 || scenario==6)?2u:1u));
   assert(g_readback_batch_stats.retirement_waits==0);
   // A reported host allocation error is not turned into a successful readback.
  }
 }
}
''')

    def test_submit_device_loss_is_terminal_without_wait_or_resubmit(self):
        self.execute(self.helpers() + r'''
int main(){
 for(bool timeline:{false,true}){
  reset(); Presenter p; p.wait_semaphores=timeline_wait;
  g_readback_batch_enabled=timeline; submit_result=VK_ERROR_DEVICE_LOST;
  assert(submit(p)==VK_ERROR_DEVICE_LOST && p.permanently_failed);
  assert(calls==std::vector<int>({1}) && !pending && records==0);
  const auto value=p.retirement_timeline_value;
  submit_result=VK_SUCCESS;
  assert(submit(p)==VK_ERROR_DEVICE_LOST);
  assert(SubmitCommandBuffersAndRetire(p,{},7,true,1,23)==VK_ERROR_DEVICE_LOST);
  assert(calls==std::vector<int>({1}) && p.retirement_timeline_value==value);
  cleanup(); assert(calls==std::vector<int>({1,5}));
 }
}
''')

    def test_repeated_submissions_and_image_stages_use_retirement(self):
        self.execute(self.helpers() + r'''
int main(){
 Presenter p; p.wait_semaphores=timeline_wait; g_readback_batch_enabled=true;
 for(unsigned i=1;i<=5;++i){
  reset(); expected_signal=i; wait_result=i%2?VK_TIMEOUT:VK_SUCCESS;
  if(wait_result==VK_TIMEOUT)drains={VK_SUCCESS};
  assert(submit(p)==VK_SUCCESS); cleanup(); assert(p.retirement_timeline_value==i);
 }
}
''')
        text = PRESENTER.read_text()
        self.assertEqual(text.count('vkWaitForFences('), 1)



        self.assertEqual(text.count('WaitForSubmittedFenceAndRetire('), 9)
        scanout = support.block(text, 'bool SubmitFrame(')
        self.assertEqual(scanout.count('WaitForSubmittedFenceAndRetire('), 2)
        resident_oracle = scanout[scanout.index('if(scanout->resident) {'):]
        self.assertLess(resident_oracle.index('WaitForSubmittedFenceAndRetire('),
                        resident_oracle.index('ConvertAgcVideoOut32Texel('))
        self.assertLess(scanout.index('WaitForSubmittedFenceAndRetire('),
                        scanout.index('std::memcmp(oracle.data()'))
        self.assertLess(scanout.index('if(!exact)return false;'),scanout.index('vkQueuePresentKHR('))
        for marker in ('gen5 image upload wait', 'gen5 image dispatch wait',
                       'gen5 image output wait'):
            preceding = text[:text.index(marker)]
            self.assertIn('WaitForSubmittedFenceAndRetire(', preceding[-350:])

    def test_presenter_teardown_waits_for_device_retirement(self):
        text = PRESENTER.read_text()
        source = r'''
#include <cassert>
#include <chrono>
#include <thread>
#include <vector>
using VkResult=int;
constexpr int VK_SUCCESS=0, VK_ERROR_DEVICE_LOST=-4, VK_NULL_HANDLE=0;
constexpr int VK_ERROR_OUT_OF_HOST_MEMORY=-1, VK_ERROR_OUT_OF_DEVICE_MEMORY=-2;
void safe_destroy();
extern bool pending;
struct HelperPipeline {
 int handle{};
 void Destroy(int,int){assert(!pending);if(handle)safe_destroy();handle=0;}
};
struct EmptyRetiredPool {
 template<class F>void Clear(F){assert(!pending);}
};
struct Gen5RetiredCommands {
 struct Resource {int device{},pool{},command_buffer{},fence{};};
};
struct RetiredCommandPool {
 bool populated{};
 template<class F>void Clear(F destroy){
  assert(!pending);
  if(populated){Gen5RetiredCommands::Resource resource{1,6,29,30};destroy(resource);
   assert(!resource.command_buffer&&!resource.fence);populated=false;}
 }
};
struct Gen5ReusableHostBuffer {int map{},memory{},buffer{};};
struct Gen5RetainedImage {int view{},image{},memory{};};
struct RetiredImagePool {
 bool populated{};
 template<class F>void Clear(F destroy){
  assert(!pending);
  if(populated){Gen5RetainedImage image{21,22,23};destroy(image);
   assert(!image.view&&!image.image&&!image.memory);populated=false;}
 }
};
int g_driver_dispatch{};
struct Presenter {
 int device{}, fence{}, retirement_timeline{}, acquired{};
 int command_pool{}, swapchain{}, surface{}, instance{};
 std::vector<int> rendered;
 bool permanently_failed{};
 int gen5_graphics_artifacts{};
 HelperPipeline gpu_detile_pipeline,gpu_detile_rows_pipeline,gpu_retile_pipeline,color_retile_pipeline,gpu_scanout_pipeline;
 Gen5ReusableHostBuffer gpu_scanout_input,gpu_scanout_output;
 int gpu_scanout_descriptor_pool{},gpu_scanout_descriptor{};
 EmptyRetiredPool retired_buffers,retired_compute_buffers,retired_compute_images;
 RetiredImagePool retired_graphics_images;
 RetiredImagePool retained_graphics_sampled;
 EmptyRetiredPool retained_images,retained_colors,retained_results;
 RetiredCommandPool retired_graphics_commands;
};
std::vector<int> events, responses; unsigned cursor{}, logs{};
bool pending=false;
void ClearGen5DeferredDrawsAfterRetirement(Presenter&){assert(!pending);}
void LogFailure(const char*,VkResult){assert(pending); ++logs;}
VkResult vkDeviceWaitIdle(int device){
 assert(device==1 && pending); events.push_back(2);
 assert(cursor<responses.size()); const auto result=responses[cursor++];
 if(result==VK_SUCCESS || result==VK_ERROR_DEVICE_LOST)pending=false;
 return result;
}
void StopAsyncPipelineState(Presenter&){events.push_back(1);}
void safe_destroy(){assert(!pending);events.push_back(3);}
void DestroyGen5ComputePipelineCache(Presenter&){safe_destroy();}
void DestroySource(Presenter&){safe_destroy();}
void DestroyStaging(Presenter&){safe_destroy();}
void DestroyGuestResources(Presenter&){safe_destroy();}
template<class... A>void vkDestroyFence(A...){safe_destroy();}
template<class... A>void vkFreeCommandBuffers(A...){safe_destroy();}
template<class... A>void vkDestroySemaphore(A...){safe_destroy();}
template<class... A>void vkDestroyCommandPool(A...){safe_destroy();}
template<class... A>void vkDestroySwapchainKHR(A...){safe_destroy();}
template<class... A>void vkDestroyPipelineCache(A...){safe_destroy();}
template<class... A>void vkUnmapMemory(A...){safe_destroy();}
template<class... A>void vkDestroyBuffer(A...){safe_destroy();}
template<class... A>void vkFreeMemory(A...){safe_destroy();}
template<class... A>void vkDestroyImageView(A...){safe_destroy();}
template<class... A>void vkDestroyImage(A...){safe_destroy();}
template<class... A>void vkDestroyDescriptorPool(A...){safe_destroy();}
template<class... A>void vkDestroyDevice(A...){safe_destroy();}
template<class... A>void vkDestroySurfaceKHR(A...){safe_destroy();}
template<class... A>void vkDestroyInstance(A...){safe_destroy();}
''' + '\n'.join(support.block(text, name) for name in (
            'VkResult WaitForPresenterDeviceRetirement(', 'void DestroyGpuScanoutBuffers(',
            'void DestroyGen5RetiredCommands(', 'void DestroyPresenter(')
        ) + r'''
int main(){
 for(const auto& sequence : std::vector<std::vector<int>>{
     {VK_SUCCESS}, {VK_ERROR_DEVICE_LOST},
     {VK_ERROR_OUT_OF_HOST_MEMORY,VK_SUCCESS},
     {VK_ERROR_OUT_OF_DEVICE_MEMORY,VK_ERROR_OUT_OF_HOST_MEMORY,VK_ERROR_DEVICE_LOST}}){
  events.clear(); responses=sequence; cursor=logs=0;pending=true;
  Presenter p{1,2,4,5,6,7,8,9,{3,10,0,11}};
  p.gen5_graphics_artifacts=12;
  p.gpu_detile_pipeline.handle=13;p.gpu_retile_pipeline.handle=14;p.color_retile_pipeline.handle=15;
  p.gpu_detile_rows_pipeline.handle=16;
  p.gpu_scanout_pipeline.handle=17;
  p.gpu_scanout_input={18,19,20};p.gpu_scanout_output={24,25,26};
  p.gpu_scanout_descriptor_pool=27;p.gpu_scanout_descriptor=28;
  p.retired_graphics_images.populated=true;
  p.retained_graphics_sampled.populated=true;
  p.retired_graphics_commands.populated=true;
  DestroyPresenter(p);
  assert(!pending && cursor==sequence.size());
  assert(events.size()==1+sequence.size()+36 && events.front()==1);
  for(unsigned i=0;i<sequence.size();++i)assert(events[i+1]==2);
  for(unsigned i=sequence.size()+1;i<events.size();++i)assert(events[i]==3);
  assert(logs==unsigned(sequence.size()>1));
  assert(p.device==0 && p.instance==0 && p.fence==0);
  assert(p.gen5_graphics_artifacts==0);
  assert(!p.retired_graphics_images.populated);
  assert(!p.retained_graphics_sampled.populated);
  assert(!p.retired_graphics_commands.populated);
  assert(!p.gpu_scanout_descriptor_pool&&!p.gpu_scanout_descriptor);
  assert(!p.gpu_scanout_input.buffer&&!p.gpu_scanout_output.buffer);
  assert(p.permanently_failed==(sequence.back()==VK_ERROR_DEVICE_LOST));
 }
 events.clear(); responses.clear(); cursor=logs=0;pending=false;
 Presenter empty; DestroyPresenter(empty);
 assert(cursor==0 && logs==0 && empty.device==0);
 Presenter alreadyLost; alreadyLost.permanently_failed=true;
 DestroyPresenter(alreadyLost); assert(alreadyLost.permanently_failed);
}
'''
        self.execute(source)
        reset = support.block(text, 'void ResetVulkanPresenter(')
        self.assertLess(reset.index('DestroyPresenter('),
                        reset.index('g_presenter.permanently_failed = false;'))

    def test_resource_reconfiguration_is_transactional_after_failed_wait(self):
        text = PRESENTER.read_text()
        source = r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <mutex>
#include <thread>
#include <vector>
using VkResult=int;
constexpr int VK_SUCCESS=0, VK_ERROR_DEVICE_LOST=-4, VK_NULL_HANDLE=0;
constexpr int VK_ERROR_OUT_OF_HOST_MEMORY=-1;
struct Extent {unsigned width{},height{};};
struct Presenter {
 int device=1,swapchain=2; bool permanently_failed=false;
 Extent swapchain_extent{40,20}; std::vector<int> swapchain_images{1,2};
 std::vector<int> rendered{3,4};
 unsigned mobile_scale_percent=100,mobile_pending_scale_percent=100;
 unsigned mobile_pressure_frames=0,mobile_relaxed_frames=0;
 bool mobile_new_frame_backlog_observed=false;
 bool fragment_shading_rate_2x2_supported=true,fragment_shading_rate_2x2=false;
 bool sampler_anisotropy_supported=true; float effective_anisotropy=1;
 struct {struct {float maxSamplerAnisotropy=2;} limits;}physical_properties;
};
Presenter g_presenter; std::mutex g_mutex;
bool g_mobile_gpu_enabled=false,g_coarse_fragment_shading_enabled=false;
unsigned g_requested_max_anisotropy=1;
struct {std::atomic<unsigned> effective_scale_percent{100},physical_drs_available{1};}g_mobile_gpu_stats;
std::vector<int> responses; unsigned cursor=0,logs=0,destroyed=0,created=0;
bool pending=true;
void LogFailure(const char*,VkResult){assert(pending);++logs;}
VkResult vkDeviceWaitIdle(int device){
 assert(device==1 && pending && cursor<responses.size());
 const auto r=responses[cursor++];
 if(r==VK_SUCCESS || r==VK_ERROR_DEVICE_LOST)pending=false;
 return r;
}
void DestroyGuestResources(Presenter&){assert(!pending);++destroyed;}
void DestroyGuestSwapchainResources(Presenter&){assert(!pending);++destroyed;}
template<class... A>void vkDestroySwapchainKHR(A...){assert(!pending);++destroyed;}
template<class... A>void vkDestroySemaphore(A...){assert(!pending);++destroyed;}
bool CreateSwapchain(Presenter&){assert(!pending);++created;return true;}
void reset(int mode){
 g_presenter=Presenter{};g_mobile_gpu_enabled=g_coarse_fragment_shading_enabled=false;
 g_requested_max_anisotropy=1;cursor=logs=destroyed=created=0;pending=true;
 responses=mode==0?std::vector<int>{VK_SUCCESS}:mode==1?
   std::vector<int>{VK_ERROR_OUT_OF_HOST_MEMORY,VK_SUCCESS}:std::vector<int>{VK_ERROR_DEVICE_LOST};
}
''' + '\n'.join(support.block(text, name) for name in (
            'VkResult WaitForPresenterDeviceRetirement(',
            'void SetVulkanMobileGpuEnabled(',
            'void SetVulkanCoarseFragmentShadingEnabled(',
            'void SetVulkanMaxAnisotropy(',
            'bool EnsureSwapchain(')
        ) + r'''
int main(){
 for(int mode=0;mode<3;++mode){
  const bool accepted=mode==0;
  reset(mode);SetVulkanMobileGpuEnabled(true);
  assert(g_mobile_gpu_enabled==accepted && destroyed==unsigned(accepted));
  assert(g_presenter.permanently_failed==(mode==2));
  assert(!pending && cursor==responses.size());
  reset(mode);SetVulkanCoarseFragmentShadingEnabled(true);
  assert(g_coarse_fragment_shading_enabled==accepted);
  assert(g_presenter.fragment_shading_rate_2x2==accepted && destroyed==unsigned(accepted));
  assert(g_presenter.permanently_failed==(mode==2));
  reset(mode);SetVulkanMaxAnisotropy(2);
  assert(g_requested_max_anisotropy==(accepted?2u:1u));
  assert(g_presenter.effective_anisotropy==(accepted?2.0f:1.0f));
  assert(destroyed==unsigned(accepted) && g_presenter.permanently_failed==(mode==2));
  reset(mode);assert(EnsureSwapchain(g_presenter,80,40)==accepted);
  assert(destroyed==(accepted?4u:0u) && created==unsigned(accepted));
  if(!accepted){assert(g_presenter.swapchain==2 && g_presenter.swapchain_images.size()==2 && g_presenter.rendered.size()==2);}
  else {assert(g_presenter.rendered.empty());}
 }
 // Existing no-op settings and unchanged swapchain remain wait-free.
 reset(0);responses.clear();SetVulkanMobileGpuEnabled(false);
 SetVulkanCoarseFragmentShadingEnabled(false);SetVulkanMaxAnisotropy(1);
 assert(EnsureSwapchain(g_presenter,40,20));
 assert(pending && cursor==0 && destroyed==0);
}
'''
        self.execute(source)
        for name, cleanup in (('bool EnsureStaging(', 'DestroyStaging('),
                              ('bool EnsureSourceImage(', 'DestroySource('),
                              ('bool EnsureSwapchain(', 'DestroyGuestSwapchainResources(')):
            function = support.block(text, name)
            wait = function.index('WaitForPresenterDeviceRetirement(')
            self.assertLess(wait, function.index('return false;', wait))
            self.assertLess(function.index('return false;', wait), function.index(cleanup))




        calls = re.sub(r'^[ \t]*#[^\n]*', '', text, flags=re.M)
        self.assertEqual(calls.count('vkDeviceWaitIdle('), 1)
        self.assertEqual(support.block(text, 'VkResult WaitForPresenterDeviceRetirement(')
                         .count('vkDeviceWaitIdle('), 1)


if __name__ == '__main__':
    unittest.main()

"""Attachment-only draw queue: full transient ownership until actual retirement."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
HEADER = ROOT / 'src/executor/ps5_desktop/gen5_deferred_draw_admission.h'


class DeferredDrawRetirement(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_output_admission_and_overflow_safe_bounds(self):
        gate = support.block(SOURCE.read_text(), 'bool DeferredGen5DrawRetirementEnabled(')
        self.execute('#include "' + HEADER.as_posix() + '"\n' + r'''
#include <cassert>
#include <vector>
#include <string>
#include <cstdint>
using namespace Lsx4::Ps5Desktop;
struct Binding { bool written=false,atomic=false; };
struct Program {std::vector<Binding> buffers,images,addresses;};
bool scoped=false;
bool Ps5TitleScopedDiagnosticEnabled(const char* name){
 assert(std::string(name)=="diag-ps5-deferred-draw-retirement-scoped");return scoped;
}
''' + gate + r'''
int main(){
 assert(!DeferredGen5DrawRetirementEnabled());scoped=true;assert(DeferredGen5DrawRetirementEnabled());
 Program v,p;v.buffers.resize(2);p.images.resize(3);p.addresses.resize(1);
 assert(Gen5CanDeferDrawRetirement(true,true,false,v,p));
 assert(!Gen5CanDeferDrawRetirement(false,true,false,v,p));
 assert(!Gen5CanDeferDrawRetirement(true,false,false,v,p));
 assert(!Gen5CanDeferDrawRetirement(true,true,true,v,p));
 for(auto* program:{&v,&p})for(auto* list:{&program->buffers,&program->images,&program->addresses}){
  list->push_back({});
  list->back().written=true;assert(!Gen5CanDeferDrawRetirement(true,true,false,v,p));
  list->back()={false,true};assert(!Gen5CanDeferDrawRetirement(true,true,false,v,p));
  list->pop_back();assert(Gen5CanDeferDrawRetirement(true,true,false,v,p));
 }
 assert(Gen5DeferredDrawFits(15,Gen5DeferredDrawBytes-1,1));
 assert(!Gen5DeferredDrawFits(16,0,1));
 assert(!Gen5DeferredDrawFits(0,Gen5DeferredDrawBytes+1,0));
 assert(!Gen5DeferredDrawFits(0,1,SIZE_MAX));
 assert(!Gen5DeferredDrawFits(0,SIZE_MAX,1));
 assert(!Gen5DeferredDrawFits(1,Gen5DeferredDrawBytes,1));
}
''')

    def test_real_queue_ownership_retirement_failure_and_teardown(self):
        text = SOURCE.read_text()
        resource = support.block(text, 'struct Gen5DeferredDrawResources') + ';\n'
        helpers = '\n'.join(support.block(text, name) for name in (
            'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {',
            'VkResult DrainGen5DeferredDraws(Presenter& presenter) {',
            'VkResult SubmitGen5DeferredDraw('))
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstddef>
#include <memory>
#include <vector>
#include <utility>
using VkResult=int;using VkDevice=int;using VkCommandBuffer=int;using VkFence=int;
using VkImageView=int;using VkSampler=int;using VkDescriptorPool=int;using VkShaderModule=int;
using VkPipeline=int;using VkFramebuffer=int;using VkRenderPass=int;using VkPipelineLayout=int;
using VkDescriptorSetLayout=int;
constexpr int VK_SUCCESS=0,VK_ERROR_DEVICE_LOST=-4,VK_ERROR_OUT_OF_HOST_MEMORY=-1;
constexpr int VK_STRUCTURE_TYPE_SUBMIT_INFO=1;
constexpr size_t Gen5DeferredDrawLimit=16;
struct Gen5ReusableHostBuffer{int buffer{},memory{},map{};size_t capacity{},usage{},prefer_cached{},allocation_bytes{};};
struct Gen5RetainedImage{int image{},memory{},view{};size_t allocation_bytes{};};
using Gen5RetainedImageKey=std::array<uint64_t,24>;
using Gen5HostBufferKey=std::array<uint64_t,3>;
bool pending=false;unsigned destroyed=0,waits=0,submits=0,pool_returns=0,cache_returns=0;
int last_fence=0,submit_result=0,wait_result=0;
struct Pool{bool sampled=false;template<class...A>bool Return(A&&...){assert(!pending);++pool_returns;
 if(sampled)++cache_returns;return false;}};
''' + resource + r'''
struct Presenter{
 int device=1,queue=2,command_pool=3;bool permanently_failed=false;
 std::vector<Gen5DeferredDrawResources> deferred_draws;
 size_t deferred_draw_bytes=0;uint64_t deferred_draw_submits=0,deferred_draw_drains=0;
 Pool retained_graphics_sampled{true},retired_buffers;
};
struct VkSubmitInfo{int type;const void*next;unsigned waits;const void*a,*b;
 unsigned count;const int*commands;unsigned signals;const void*c;};
template<class...A>void destroyed_resource(A...){assert(!pending);++destroyed;}
#define vkDestroyImageView destroyed_resource
#define vkDestroyImage destroyed_resource
#define vkFreeMemory destroyed_resource
#define vkUnmapMemory destroyed_resource
#define vkDestroyBuffer destroyed_resource
#define vkFreeCommandBuffers destroyed_resource
#define vkDestroyFence destroyed_resource
#define vkDestroyDescriptorPool destroyed_resource
#define vkDestroyPipeline destroyed_resource
#define vkDestroyFramebuffer destroyed_resource
#define vkDestroyRenderPass destroyed_resource
#define vkDestroyPipelineLayout destroyed_resource
#define vkDestroyDescriptorSetLayout destroyed_resource
#define vkDestroyShaderModule destroyed_resource
#define vkDestroySampler destroyed_resource
VkResult vkQueueSubmit(int queue,unsigned count,const VkSubmitInfo* info,int fence){
 assert(queue==2&&count==1&&info->count>0&&info->count<=16);
 for(unsigned i=0;i<info->count;++i)assert(info->commands[i]==fence+101-int(info->count)+int(i));
 ++submits;if(submit_result==VK_SUCCESS){pending=true;last_fence=fence;}
 return submit_result;
}
VkResult WaitForSubmittedFenceAndRetire(Presenter&,int fence,uint64_t timeout){
 assert(pending&&fence==last_fence&&timeout==10000000000ULL);++waits;
 // Actual timeout/error draining is independently exercised by the existing
 // production retirement tests. This double exposes their established contract.
 pending=false;return wait_result;
}
void RecordDriverQueueSubmit(uint64_t count,size_t commands,bool forced){
 assert(count==commands&&commands>0&&forced);
}
''' + helpers + r'''
Gen5DeferredDrawResources make(int id){
 Gen5DeferredDrawResources r;r.fence=id;r.command_buffer=id+100;r.bytes=50;r.reuse_buffers=true;
 r.buffers.push_back({1,2,3,4,5,6,7});r.images.push_back({8,9,10,11});
 r.sampled.push_back({{},std::make_unique<uint8_t[]>(4),4,{12,13,14,15}});
 r.views={16};r.samplers={17};r.descriptor_pools={18,19,0};r.set_layouts={20,21};
 r.modules={22,23,24};r.pipeline_layout=25;r.render_pass=26;r.framebuffer=27;r.pipeline=28;
 return r;
}
int main(){
 Presenter p;p.deferred_draws.reserve(16);
 for(int id=1;id<=5;++id){assert(SubmitGen5DeferredDraw(p,make(id))==0);
  assert(!pending&&submits==0&&destroyed==0&&waits==0&&p.deferred_draws.size()==unsigned(id));}
 assert(p.deferred_draw_bytes==250&&p.deferred_draw_submits==0);
 assert(DrainGen5DeferredDraws(p)==0&&!pending&&waits==1&&destroyed>0);
 assert(submits==1&&p.deferred_draw_submits==5);
 assert(p.deferred_draws.empty()&&p.deferred_draw_bytes==0&&pool_returns==10&&cache_returns==5);
 auto d=destroyed;assert(DrainGen5DeferredDraws(p)==0&&destroyed==d&&waits==1);
 // Failed batch: no upload was submitted, so no sampled content cache promotion.
 assert(SubmitGen5DeferredDraw(p,make(6))==0);d=destroyed;
 assert(SubmitGen5DeferredDraw(p,make(7))==0);
 submit_result=VK_ERROR_OUT_OF_HOST_MEMORY;
 assert(DrainGen5DeferredDraws(p)==submit_result);
 assert(!pending&&waits==1&&destroyed>d&&p.deferred_draws.empty());
 assert(cache_returns==5); // Never cache an upload which was NOT submitted.
 submit_result=0;wait_result=VK_ERROR_OUT_OF_HOST_MEMORY;
 assert(SubmitGen5DeferredDraw(p,make(8))==0);
 assert(DrainGen5DeferredDraws(p)==wait_result&&p.deferred_draws.empty());
 // Terminal device loss allows destruction, never successful publication/cache return.
 submit_result=0;wait_result=0;assert(SubmitGen5DeferredDraw(p,make(9))==0);
 assert(SubmitGen5DeferredDraw(p,make(10))==0);
 submit_result=VK_ERROR_DEVICE_LOST;auto returns=pool_returns;
 assert(DrainGen5DeferredDraws(p)==VK_ERROR_DEVICE_LOST);
 assert(p.permanently_failed&&p.deferred_draws.empty()&&pool_returns==returns);
}
''')
        body = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        queued = support.block(body, 'if (deferred_submission) {\n        presenter.deferred_draws.reserve')
        for name in ('vertex_buffers', 'pixel_buffers', 'fetch_buffers', 'pixel_addresses',
                     'staging', 'vertex_flattened', 'vertex_user_data', 'pixel_flattened',
                     'pixel_user_data', 'index_buffer', 'gpu_detile_jobs', 'sampled_views',
                     'samplers', 'descriptor_pool', 'gpu_detile_pool', 'color_retile_pool',
                     'set_layouts', 'vertex_module', 'pixel_module', 'geometry_module',
                     'pipeline_layout', 'render_pass', 'framebuffer', 'pipeline', 'command_buffer', 'fence'):
            self.assertIn(name, queued)
        self.assertLess(queued.index('owned.buffers.reserve('), queued.index('SubmitGen5DeferredDraw('))
        self.assertIn('needs_detile_oracle', body)
        self.assertIn('presenter.stage_timing_diagnostic', body)
        synchronous = body[body.index('gen5 deferred draw ordered boundary'):]
        self.assertLess(body.index('result = DrainGen5DeferredDraws(presenter);', body.index('result = SubmitGen5DeferredDraw(')),
                        body.index('result = SubmitCommandBuffersAndRetire(', body.index('result = SubmitGen5DeferredDraw(')))
        self.assertIn('result = SubmitCommandBuffersAndRetire(', synchronous)
        publish = support.block(text, 'bool PublishGen5PendingColorsLocked(')
        self.assertLess(publish.index('DrainGen5DeferredDraws('), publish.index('vkCmdCopyImageToBuffer('))
        teardown = support.block(text, 'void DestroyPresenter(')
        self.assertLess(teardown.index('WaitForPresenterDeviceRetirement('), teardown.index('ClearGen5DeferredDrawsAfterRetirement('))
        self.assertLess(teardown.index('ClearGen5DeferredDrawsAfterRetirement('), teardown.index('retained_graphics_sampled.Clear('))


if __name__ == '__main__': unittest.main()

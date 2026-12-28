"""Execute real tile-pass compatibility, command expansion and recording failures."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as vk

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'
PREAMBLE = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_tile_pass_batch.h"
#include <cassert>
#include <vector>
#include <set>
#include <map>
#include <algorithm>
#include <utility>
using namespace Lsx4::Ps5Desktop;
template<class T>T h(uint64_t n){return (T)(uintptr_t)n;}
struct Fixture {
 std::array<VkAttachmentDescription,2> a{{
  {0,VK_FORMAT_R8G8B8A8_UNORM,VK_SAMPLE_COUNT_1_BIT,VK_ATTACHMENT_LOAD_OP_LOAD,VK_ATTACHMENT_STORE_OP_STORE,
   VK_ATTACHMENT_LOAD_OP_DONT_CARE,VK_ATTACHMENT_STORE_OP_DONT_CARE,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL},
  {0,VK_FORMAT_D24_UNORM_S8_UINT,VK_SAMPLE_COUNT_1_BIT,VK_ATTACHMENT_LOAD_OP_LOAD,VK_ATTACHMENT_STORE_OP_STORE,
   VK_ATTACHMENT_LOAD_OP_LOAD,VK_ATTACHMENT_STORE_OP_STORE,VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL,VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL}}};
 std::array<VkImageView,2> views{h<VkImageView>(10),h<VkImageView>(11)};
 VkAttachmentReference color{0,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL},depth{1,VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL};
 VkSubpassDescription sub{0,VK_PIPELINE_BIND_POINT_GRAPHICS,0,nullptr,1,&color,nullptr,&depth,0,nullptr};
 VkRenderPassCreateInfo pass{VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO,nullptr,0,2,a.data(),1,&sub,0,nullptr};
 Gen5TilePassKey Key(){Gen5TilePassKey k;assert(MakeGen5TilePassKey(pass,views,960,540,9,k));return k;}
 bool Valid(){Gen5TilePassKey k;return MakeGen5TilePassKey(pass,views,960,540,9,k);}
};
struct Driver {
 static inline unsigned next=100,allocs{},begins{},ends{},fail_alloc{},fail_begin{},fail_end{};
 static inline unsigned frame_creates{},frame_destroys{},fail_frame{};
 static inline std::set<VkFramebuffer> framebuffers;
 static inline std::set<VkCommandBuffer> live,busy;
 static inline std::map<VkCommandBuffer,VkCommandBufferLevel> levels;
 static inline std::map<VkCommandBuffer,std::vector<VkCommandBuffer>> children;
 static inline std::vector<unsigned> events;
 static VkResult vkAllocateCommandBuffers(VkDevice,const VkCommandBufferAllocateInfo* a,VkCommandBuffer* out){
  if(++allocs==fail_alloc)return VK_ERROR_OUT_OF_HOST_MEMORY;
  assert(a->commandBufferCount==1);*out=h<VkCommandBuffer>(next++);assert(live.insert(*out).second);levels[*out]=a->level;return VK_SUCCESS;}
 static void vkFreeCommandBuffers(VkDevice,VkCommandPool,unsigned n,const VkCommandBuffer* p){
  for(unsigned i=0;i<n;++i){assert(!busy.contains(p[i])&&live.erase(p[i])==1);children.erase(p[i]);}}
 static VkResult vkBeginCommandBuffer(VkCommandBuffer c,const VkCommandBufferBeginInfo* b){
  if(++begins==fail_begin)return VK_ERROR_OUT_OF_HOST_MEMORY;
  assert(live.contains(c));
  if(levels[c]==VK_COMMAND_BUFFER_LEVEL_SECONDARY){assert(b->pInheritanceInfo&&b->pInheritanceInfo->renderPass&&
   !b->pInheritanceInfo->framebuffer&&!b->pInheritanceInfo->subpass&&!b->pInheritanceInfo->occlusionQueryEnable);
   assert(b->flags==(VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT|VK_COMMAND_BUFFER_USAGE_RENDER_PASS_CONTINUE_BIT|VK_COMMAND_BUFFER_USAGE_SIMULTANEOUS_USE_BIT));}
  else assert(!b->pInheritanceInfo&&b->flags==VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT);
  events.push_back(1);return VK_SUCCESS;}
 static VkResult vkEndCommandBuffer(VkCommandBuffer){events.push_back(5);return ++ends==fail_end?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;}
 static VkResult vkCreateFramebuffer(VkDevice,const VkFramebufferCreateInfo* p,const VkAllocationCallbacks*,VkFramebuffer* out){
  if(++frame_creates==fail_frame)return VK_ERROR_OUT_OF_HOST_MEMORY;
  assert(p->renderPass&&p->attachmentCount==2&&p->pAttachments&&p->width==960&&p->height==540&&p->layers==1);
  *out=h<VkFramebuffer>(next++);assert(framebuffers.insert(*out).second);return VK_SUCCESS;}
 static void vkDestroyFramebuffer(VkDevice,VkFramebuffer fb,const VkAllocationCallbacks*){
  assert(busy.empty()&&framebuffers.erase(fb)==1);++frame_destroys;}
 static void vkCmdBeginRenderPass(VkCommandBuffer,const VkRenderPassBeginInfo* p,VkSubpassContents contents){
  assert(contents==VK_SUBPASS_CONTENTS_SECONDARY_COMMAND_BUFFERS&&p->renderPass&&p->framebuffer&&
   p->renderArea.extent.width==960&&p->renderArea.extent.height==540&&!p->clearValueCount);events.push_back(2);}
 static void vkCmdEndRenderPass(VkCommandBuffer){events.push_back(4);}
 static VKAPI_ATTR void VKAPI_CALL Execute(VkCommandBuffer c,unsigned n,const VkCommandBuffer* p){
  assert(n&&n<=16);children[c]={p,p+n};events.push_back(3);}
};
Driver g_driver_dispatch;
VkResult vkAllocateCommandBuffers(VkDevice d,const VkCommandBufferAllocateInfo* a,VkCommandBuffer* p){return Driver::vkAllocateCommandBuffers(d,a,p);}
void vkFreeCommandBuffers(VkDevice d,VkCommandPool pool,unsigned n,const VkCommandBuffer* p){Driver::vkFreeCommandBuffers(d,pool,n,p);}
struct Owner{VkCommandBuffer command_buffer{};Gen5TilePassDraw tile_pass;};
struct Presenter {
 VkDevice device=h<VkDevice>(1);VkCommandPool command_pool=h<VkCommandPool>(2);
 bool tile_pass_batch=true,permanently_failed=false;PFN_vkCmdExecuteCommands tile_execute=Driver::Execute;
 std::vector<Owner> deferred_draws;
 std::array<VkCommandBuffer,16> tile_wrappers{};size_t tile_wrapper_count{};
 uint64_t tile_batch_groups{},tile_batch_draws{},tile_batch_refusals{};
};
Gen5TilePassDraw Draw(unsigned id){Fixture f;Gen5TilePassDraw d;d.key=f.Key();d.pass=h<VkRenderPass>(20+id);
 d.framebuffer=h<VkFramebuffer>(50+id);d.width=960;d.height=540;
 assert(BeginGen5TilePassDraw(g_driver_dispatch,h<VkDevice>(1),h<VkCommandPool>(2),d));
 assert(Driver::vkEndCommandBuffer(d.secondary)==VK_SUCCESS);
 const std::array secondary{d.secondary};assert(RecordGen5TilePass(g_driver_dispatch,Driver::Execute,d.standalone,d,secondary));return d;}
'''


class TilePassBatch(unittest.TestCase):
    execute = vk.GraphicsPipelineBundleCache.execute

    def test_depth_only_and_feedback_require_explicit_selection_and_separate_read_write_groups(self):
        self.execute(r'''
int main(){Fixture f;Gen5TilePassKey old{},write{},read{};
 f.sub.colorAttachmentCount=0;f.sub.pColorAttachments=nullptr;
 f.sub.pDepthStencilAttachment=&f.depth;f.depth.attachment=0;
 f.pass.attachmentCount=1;f.pass.pAttachments=&f.a[1];
 const std::array views{f.views[1]};
 assert(!MakeGen5TilePassKey(f.pass,views,960,540,9,old));
 assert(MakeGen5TilePassKey(f.pass,views,960,540,9,old,false,true));
 f.a[1].initialLayout=f.a[1].finalLayout=f.depth.layout=VK_IMAGE_LAYOUT_ATTACHMENT_FEEDBACK_LOOP_OPTIMAL_EXT;
 assert(!MakeGen5TilePassKey(f.pass,views,960,540,9,write,false,true));
 assert(MakeGen5TilePassKey(f.pass,views,960,540,9,write,false,true,true));
 assert(MakeGen5TilePassKey(f.pass,views,960,540,9,read,false,true,true,VK_IMAGE_ASPECT_STENCIL_BIT));
 assert(read!=write&&write!=old); // Actual writer->reader dependency cannot be hoisted out of a merged pass.
 f.a[1].storeOp=VK_ATTACHMENT_STORE_OP_DONT_CARE;
 assert(!MakeGen5TilePassKey(f.pass,views,960,540,9,write,false,true,true));
}
''', PREAMBLE)

    def test_actual_borrow_admission_is_opt_in_in_both_recording_routes(self):
        text = support.block(SOURCE.read_text(), 'bool ExecuteVulkanGen5Graphics(')
        needle = '(!depth_attachment.active || adopt_depth ||'
        self.assertEqual(text.count(needle), 2)
        predicates = []
        cursor = 0
        for _ in range(2):
            start = text.index(needle, cursor)
            depth = 0
            for end in range(start, len(text)):
                depth += (text[end] == '(') - (text[end] == ')')
                if depth == 0:
                    predicates.append(text[start:end+1])
                    cursor = end+1
                    break
        for predicate in predicates:
            self.execute(r'''
int main(){for(unsigned mask=0;mask<16;++mask){
 struct{bool active;}depth_attachment{bool(mask&1)};
 bool adopt_depth=mask&2,readonly_depth_borrow=mask&4;
 struct{bool readonly_depth_tile_pass;}presenter{bool(mask&8)};
 const bool admitted='''+predicate+r''';
 assert(admitted==(!depth_attachment.active||adopt_depth||((mask&4)&&(mask&8))));
}}
''', PREAMBLE)

    def test_immutable_general_depth_is_opt_in_and_requires_no_stores(self):
        self.execute(r'''
int main(){Fixture f;const auto original=f.Key();auto&d=f.a[1];
 d.initialLayout=d.finalLayout=f.depth.layout=VK_IMAGE_LAYOUT_GENERAL;
 d.storeOp=d.stencilStoreOp=VK_ATTACHMENT_STORE_OP_NONE;
 Gen5TilePassKey key,untouched;untouched.fill(71);key=untouched;
 assert(!MakeGen5TilePassKey(f.pass,f.views,960,540,9,key)&&key==untouched);
 auto selected=[&]{return MakeGen5TilePassKey(f.pass,f.views,960,540,9,key,true);};
 assert(selected()&&key!=original);auto readonly_key=key;
 for(auto store:{VK_ATTACHMENT_STORE_OP_STORE,VK_ATTACHMENT_STORE_OP_DONT_CARE}){
  d.storeOp=store;assert(!selected());d.storeOp=VK_ATTACHMENT_STORE_OP_NONE;
  d.stencilStoreOp=store;assert(!selected());d.stencilStoreOp=VK_ATTACHMENT_STORE_OP_NONE;
 }
 d.loadOp=VK_ATTACHMENT_LOAD_OP_CLEAR;assert(!selected());d.loadOp=VK_ATTACHMENT_LOAD_OP_LOAD;
 d.stencilLoadOp=VK_ATTACHMENT_LOAD_OP_DONT_CARE;assert(!selected());d.stencilLoadOp=VK_ATTACHMENT_LOAD_OP_LOAD;
 f.depth.layout=VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL;assert(!selected());
 f.depth.layout=VK_IMAGE_LAYOUT_GENERAL;
 f.sub.pDepthStencilAttachment=nullptr;assert(!selected());f.sub.pDepthStencilAttachment=&f.depth;
 f.a[0].initialLayout=f.a[0].finalLayout=VK_IMAGE_LAYOUT_GENERAL;assert(!selected());
 f.a[0].initialLayout=f.a[0].finalLayout=VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;
 f.views[1]=h<VkImageView>(12);assert(selected()&&key!=readonly_key);
 f.views[1]=h<VkImageView>(11);assert(selected()&&key==readonly_key);
}
''', PREAMBLE)

    def test_actual_adapter_merges_immutable_depth_but_not_new_versions_or_writes(self):
        adapter = support.block(SOURCE.read_text(), 'Gen5TilePassExpansion ExpandGen5DrawCommands(')
        self.execute(adapter+r'''
int main(){Presenter p;Fixture f;
 f.a[1].initialLayout=f.a[1].finalLayout=f.depth.layout=VK_IMAGE_LAYOUT_GENERAL;
 f.a[1].storeOp=f.a[1].stencilStoreOp=VK_ATTACHMENT_STORE_OP_NONE;
 Gen5TilePassKey read;assert(MakeGen5TilePassKey(f.pass,f.views,960,540,9,read,true));
 for(unsigned i=0;i<6;++i){auto d=Draw(i);d.key=read;d.immutable_depth=true;
  p.deferred_draws.push_back({h<VkCommandBuffer>(10+i),d});}
 // New physical depth version and a writable pass must each split the group.
 f.views[1]=h<VkImageView>(12);
 assert(MakeGen5TilePassKey(f.pass,f.views,960,540,9,p.deferred_draws[3].tile_pass.key,true));
 p.deferred_draws[4].tile_pass.key=Fixture{}.Key();
 p.deferred_draws[4].tile_pass.immutable_depth=false;
 std::array<VkCommandBuffer,6>logical;for(unsigned i=0;i<6;++i)logical[i]=p.deferred_draws[i].command_buffer;
 auto out=ExpandGen5DrawCommands(p,logical);assert(out.valid&&out.count==10);
 assert(p.tile_batch_groups==1&&p.tile_batch_draws==3);
 for(unsigned i=0;i<3;++i)assert(out.commands[i]==logical[i]);
 assert(Driver::children[out.commands[3]].size()==3);
 for(unsigned i=3;i<6;++i){auto offset=4+(i-3)*2;
  assert(out.commands[offset]==logical[i]&&out.commands[offset+1]==p.deferred_draws[i].tile_pass.standalone);}
 // Keep every original owner until real retirement, including the source pins
 // retained by the production deferred-draw cohort (tested by DepthAttachment).
 Driver::busy.insert(out.commands[3]);for(auto&d:p.deferred_draws)Driver::busy.insert(d.tile_pass.secondary);
 assert(Driver::live.size()==13);Driver::busy.clear();
 for(size_t i=0;i<p.tile_wrapper_count;++i)vkFreeCommandBuffers(p.device,p.command_pool,1,&p.tile_wrappers[i]);
 for(auto&d:p.deferred_draws)FreeGen5TilePassDraw(g_driver_dispatch,p.device,p.command_pool,d.tile_pass);
 assert(Driver::live.empty());
}
''', PREAMBLE)

    def test_exact_key_and_unsafe_shape_refusals(self):
        self.execute(r'''
int main(){Fixture f;auto key=f.Key();assert(f.Key()==key);
 for(unsigned i=0;i<key.size();++i){auto changed=key;changed[i]^=1;assert(changed!=key);}
 auto rejected=[&]{Gen5TilePassKey out;out.fill(99);auto previous=out;
  assert(!MakeGen5TilePassKey(f.pass,f.views,960,540,9,out)&&out==previous);};
 f.pass.pNext=&f;rejected();f.pass.pNext=nullptr;
 f.pass.dependencyCount=1;rejected();f.pass.dependencyCount=0;
 f.pass.subpassCount=2;rejected();f.pass.subpassCount=1;
 f.sub.pResolveAttachments=&f.color;rejected();f.sub.pResolveAttachments=nullptr;
 f.sub.pInputAttachments=&f.color;rejected();f.sub.pInputAttachments=nullptr;
 for(auto& a:f.a){auto original=a;
  a.loadOp=VK_ATTACHMENT_LOAD_OP_CLEAR;rejected();a=original;
  a.storeOp=VK_ATTACHMENT_STORE_OP_DONT_CARE;rejected();a=original;
  a.samples=VK_SAMPLE_COUNT_4_BIT;rejected();a=original;
  a.format=VK_FORMAT_UNDEFINED;rejected();a=original;
  a.initialLayout=VK_IMAGE_LAYOUT_GENERAL;rejected();a=original;
  a.flags=VK_ATTACHMENT_DESCRIPTION_MAY_ALIAS_BIT;rejected();a=original;}
 f.a[1].stencilLoadOp=VK_ATTACHMENT_LOAD_OP_DONT_CARE;rejected();f.a[1].stencilLoadOp=VK_ATTACHMENT_LOAD_OP_LOAD;
 f.a[1].stencilStoreOp=VK_ATTACHMENT_STORE_OP_DONT_CARE;rejected();f.a[1].stencilStoreOp=VK_ATTACHMENT_STORE_OP_STORE;
 f.views[1]=f.views[0];rejected();f.views[1]=h<VkImageView>(11);
 f.color.attachment=1;rejected();f.color.attachment=0;
 f.depth.attachment=0;rejected();f.depth.attachment=1;
 f.sub.pDepthStencilAttachment=nullptr;rejected();f.sub.pDepthStencilAttachment=&f.depth;
 assert(f.Key()==key);f.views[0]=h<VkImageView>(12);assert(f.Key()!=key);f.views[0]=h<VkImageView>(10);
 f.a[0].format=VK_FORMAT_B8G8R8A8_UNORM;assert(f.Key()!=key);
 Gen5TilePassKey out;assert(!MakeGen5TilePassKey(f.pass,f.views,0,540,9,out));
 assert(!MakeGen5TilePassKey(f.pass,f.views,960,540,0,out));
}
''', PREAMBLE)

    def test_secondary_recording_and_all_private_allocation_failures(self):
        self.execute(r'''
int main(){auto device=h<VkDevice>(1);auto pool=h<VkCommandPool>(2);
 for(unsigned mode=0;mode<4;++mode){Gen5TilePassDraw d;d.pass=h<VkRenderPass>(3);d.framebuffer=h<VkFramebuffer>(4);d.width=960;d.height=540;
  Driver::fail_alloc=mode==1?Driver::allocs+1:mode==2?Driver::allocs+2:0;
  Driver::fail_begin=mode==3?Driver::begins+1:0;
  assert(BeginGen5TilePassDraw(g_driver_dispatch,device,pool,d)==(mode==0));
  if(!mode){assert(d.Ready());assert(Driver::vkEndCommandBuffer(d.secondary)==VK_SUCCESS);
   const std::array commands{d.secondary};Driver::events.clear();
   assert(RecordGen5TilePass(g_driver_dispatch,Driver::Execute,d.standalone,d,commands));
   assert((Driver::events==std::vector<unsigned>{1,2,3,4,5}));
   assert(!RecordGen5TilePass(g_driver_dispatch,nullptr,d.standalone,d,commands));
   Driver::fail_end=Driver::ends+1;assert(!RecordGen5TilePass(g_driver_dispatch,Driver::Execute,d.standalone,d,commands));Driver::fail_end=0;
   FreeGen5TilePassDraw(g_driver_dispatch,device,pool,d);}
  assert(!d.secondary&&!d.standalone&&Driver::live.empty());}
}
''', PREAMBLE)

    def test_actual_adapter_groups_and_falls_back_in_exact_original_order(self):
        adapter = support.block(SOURCE.read_text(), 'Gen5TilePassExpansion ExpandGen5DrawCommands(')
        self.execute(adapter+r'''
int main(){
 for(unsigned mode=0;mode<6;++mode){Presenter p;
  for(unsigned i=0;i<4;++i)p.deferred_draws.push_back({h<VkCommandBuffer>(10+i),Draw(i)});
  if(mode==1)p.tile_pass_batch=false;
  if(mode==2)Driver::fail_alloc=Driver::allocs+1;
  if(mode==3)Driver::fail_begin=Driver::begins+1;
  if(mode==4)Driver::fail_end=Driver::ends+1;
  if(mode==5)p.permanently_failed=true;
  const std::array logical{h<VkCommandBuffer>(10),h<VkCommandBuffer>(11),h<VkCommandBuffer>(12),h<VkCommandBuffer>(13)};
  auto out=ExpandGen5DrawCommands(p,logical);assert(out.valid);
  if(mode==0){assert(out.count==5&&p.tile_batch_groups==1&&p.tile_batch_draws==4);
   for(unsigned i=0;i<4;++i)assert(out.commands[i]==logical[i]);
   assert(out.commands[4]==p.tile_wrappers[0]&&Driver::children[out.commands[4]].size()==4);
   // Neither accepted nor rejected submission releases any retained command.
   Driver::busy.insert(out.commands[4]);for(auto& d:p.deferred_draws)Driver::busy.insert(d.tile_pass.secondary);
   assert(Driver::live.size()==9);Driver::busy.clear();
  }else{assert(out.count==8&&!p.tile_wrapper_count);
   for(unsigned i=0;i<4;++i){assert(out.commands[i*2]==logical[i]);assert(out.commands[i*2+1]==p.deferred_draws[i].tile_pass.standalone);}}
  for(size_t i=0;i<p.tile_wrapper_count;++i)vkFreeCommandBuffers(p.device,p.command_pool,1,&p.tile_wrappers[i]);
  for(auto& d:p.deferred_draws)FreeGen5TilePassDraw(g_driver_dispatch,p.device,p.command_pool,d.tile_pass);
  assert(Driver::live.empty());Driver::fail_alloc=Driver::fail_begin=Driver::fail_end=0;
 }
 Presenter p;for(unsigned i=0;i<16;++i)p.deferred_draws.push_back({h<VkCommandBuffer>(i+1),Draw(i)});
 std::array<VkCommandBuffer,17> logical{};for(unsigned i=0;i<16;++i)logical[i]=p.deferred_draws[i].command_buffer;logical[16]=h<VkCommandBuffer>(99);
 p.deferred_draws[3].tile_pass.key[0]++;
 auto out=ExpandGen5DrawCommands(p,logical);assert(out.valid&&out.commands[out.count-1]==logical[16]);
 assert(p.tile_batch_groups==2&&p.tile_batch_draws==15);
 // An event/publication command is never moved across the adjacent draws.
 std::array boundary{logical[0],logical[1],logical[16],logical[4],logical[5]};
 out=ExpandGen5DrawCommands(p,boundary);assert(out.valid&&out.count==7&&out.commands[3]==logical[16]);
 assert(!ExpandGen5DrawCommands(p,{}).valid);
 std::array<VkCommandBuffer,18> too_many{};assert(!ExpandGen5DrawCommands(p,too_many).valid);
 for(size_t i=0;i<p.tile_wrapper_count;++i)vkFreeCommandBuffers(p.device,p.command_pool,1,&p.tile_wrappers[i]);
 for(auto& d:p.deferred_draws)FreeGen5TilePassDraw(g_driver_dispatch,p.device,p.command_pool,d.tile_pass);
 assert(Driver::live.empty());
}
''', PREAMBLE)

    def test_actual_wiring_no_host_output_reorder_and_retirement_before_free(self):
        source = SOURCE.read_text()
        graphics = support.block(source, 'bool ExecuteVulkanGen5Graphics(')
        admission = support.block(graphics, 'if (presenter.tile_pass_batch &&')
        for gate in ('adopt_colors', 'adopt_depth', 'Gen5CanDeferDrawRetirement',
                     'gpu_stage_probe.Active()', 'tile_oracle', 'render_capture',
                     'stage_timing_diagnostic', '!color_retile_jobs.empty()', 'MakeGen5TilePassKey'):
            self.assertIn(gate, admission)
        clear = support.block(source, 'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        self.assertLess(clear.index('vkQueueWaitIdle'), clear.index('presenter.tile_wrappers[i]'))
        self.assertLess(clear.index('FreeGen5TilePassDraw'), clear.index('draw.pipeline_bundle.reset()'))
        self.assertIn('owned.tile_pass = std::exchange(tile_pass, {});', graphics)
        self.assertIn('tile_pass.Ready()?2u:1u', graphics)
        self.assertIn('add_bytes(sizeof(Gen5TilePassDraw))', graphics)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-tile-pass-batch-scoped")', source)
        self.assertIn('tile_execute != nullptr', source)

    def test_grouped_actual_early_queue_publication_and_rejected_tail_owners(self):
        from tests.test_ps5_early_draw_submission_adapter_execution import EarlyDrawSubmissionAdapter
        fixture = EarlyDrawSubmissionAdapter()



        cpp = fixture.fixture(SOURCE.read_text()) + fixture.setup() + r'''
VKAPI_ATTR void VKAPI_CALL execute_tiles(VkCommandBuffer primary,uint32_t n,const VkCommandBuffer* child){
 std::vector<VkCommandBuffer> secondary(child,child+n);
 ops[I(primary)].push_back([secondary]{assert(inflight);for(auto cb:secondary)for(auto&op:ops[I(cb)])op();});
}
void enqueue_tile(Presenter&p,unsigned id){
 enqueue(p,id);auto&d=p.deferred_draws.back();auto&t=d.tile_pass;
 t.pass=H<VkRenderPass>(1);t.framebuffer=H<VkFramebuffer>(2);t.width=960;t.height=540;t.key[0]=1;
 const VkCommandBufferAllocateInfo allocate{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,nullptr,p.command_pool,VK_COMMAND_BUFFER_LEVEL_PRIMARY,1};
 assert(vkAllocateCommandBuffers(p.device,&allocate,&t.standalone)==VK_SUCCESS);
 assert(vkAllocateCommandBuffers(p.device,&allocate,&t.secondary)==VK_SUCCESS);
 ops[I(t.secondary)]=std::move(ops[id]); // Read-only prep and original raster output separated.
 const std::array secondary{t.secondary};
 assert(RecordGen5TilePass(g_driver_dispatch,p.tile_execute,t.standalone,t,secondary));
}
int main(){for(unsigned mode_id=0;mode_id<3;++mode_id){
 Presenter p;setup(p);targets_committed=true;p.tile_pass_batch=true;p.tile_execute=execute_tiles;
 p.early_deferred_submit_diagnostic=true;
 for(unsigned i=0;i<8;++i)enqueue_tile(p,200+i);expected_live_owners=8;kick(p);
 assert(p.tile_batch_groups==1&&p.tile_batch_draws==8&&busy_ids.size()==9&&owners==8);
 auto first_wrapper=p.tile_wrappers[0];assert(busy_ids.contains(I(first_wrapper)));
 for(unsigned i=8;i<12;++i)enqueue_tile(p,200+i);expected_live_owners=expected_owners=12;
 assert(!freed_ids.contains(I(first_wrapper))&&p.deferred_draws.size()==12);
 if(mode_id){fail_submit_at=submit_attempts+1;injected_submit_result=mode_id==1?VK_ERROR_OUT_OF_HOST_MEMORY:VK_ERROR_DEVICE_LOST;
  if(mode_id==1)drain_results={VK_SUCCESS};
  assert(DrainGen5DeferredDraws(p)!=VK_SUCCESS);assert(!owners&&busy_ids.empty());
 }else{bool witness=false;assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness));
  assert(witness&&!owners);check_published();}
 assert(p.tile_wrapper_count==0&&p.deferred_draws.empty()&&freed_ids.contains(I(first_wrapper)));
}}
'''
        fixture.execute(cpp, preamble='')


if __name__ == '__main__': unittest.main()

"""Execute immutable draw replay and exact original tile grouping, not source-only claims."""
from pathlib import Path
import unittest
from tests import test_ps5_tile_pass_batch_execution as tile

ROOT=Path(__file__).resolve().parents[1]

FIXTURE=tile.PREAMBLE.replace('#define LSX4_PS5_DESKTOP_PATH 1',
    '#define LSX4_PS5_DESKTOP_PATH 1\n#define LSX4_PS5_INLINE_RASTER_PACKETS 1')+r'''
struct InlineDriver:Driver {
 static inline unsigned rasters{},pipelines{},dynamics{},descriptors{},pushes{},vertices{},indices{};
 static inline std::vector<unsigned> draw_order,push_values;
 static void vkCmdBeginRenderPass(VkCommandBuffer,const VkRenderPassBeginInfo*p,VkSubpassContents c){
  assert(c==VK_SUBPASS_CONTENTS_INLINE&&p->framebuffer&&p->renderArea.extent.width==960);++rasters;}
 static void vkCmdBindPipeline(VkCommandBuffer,VkPipelineBindPoint b,VkPipeline p){assert(b==VK_PIPELINE_BIND_POINT_GRAPHICS&&p);++pipelines;}
 static void vkCmdSetViewport(VkCommandBuffer,unsigned,unsigned n,const VkViewport*p){assert(n==1&&p->width==960);++dynamics;}
 static void vkCmdSetScissor(VkCommandBuffer,unsigned,unsigned n,const VkRect2D*p){assert(n==1&&p->extent.width==960);++dynamics;}
 static void vkCmdSetLineWidth(VkCommandBuffer,float f){assert(f==1);++dynamics;}
 static void vkCmdSetDepthBias(VkCommandBuffer,float a,float b,float c){assert(a==2&&b==3&&c==4);++dynamics;}
 static void vkCmdSetBlendConstants(VkCommandBuffer,const float*p){assert(p[3]==.5f);++dynamics;}
 static void vkCmdSetStencilCompareMask(VkCommandBuffer,VkStencilFaceFlags f,unsigned v){assert(v==(f==VK_STENCIL_FACE_FRONT_BIT?5:6));++dynamics;}
 static void vkCmdSetStencilWriteMask(VkCommandBuffer,VkStencilFaceFlags f,unsigned v){assert(v==(f==VK_STENCIL_FACE_FRONT_BIT?7:8));++dynamics;}
 static void vkCmdSetStencilReference(VkCommandBuffer,VkStencilFaceFlags f,unsigned v){assert(v==(f==VK_STENCIL_FACE_FRONT_BIT?9:10));++dynamics;}
 static void vkCmdBindDescriptorSets(VkCommandBuffer,VkPipelineBindPoint,VkPipelineLayout,unsigned i,unsigned n,const VkDescriptorSet*p,unsigned,const unsigned*){assert(n==1&&*p==h<VkDescriptorSet>(31+i));++descriptors;}
 static void vkCmdPushConstants(VkCommandBuffer,VkPipelineLayout,VkShaderStageFlags,unsigned off,unsigned n,const void*p){assert(off==4&&n==4);++pushes;push_values.push_back(*static_cast<const uint8_t*>(p));}
 static void vkCmdBindVertexBuffers(VkCommandBuffer,unsigned i,unsigned n,const VkBuffer*p,const VkDeviceSize*off){assert(i==0&&n==1&&*p==h<VkBuffer>(40)&&*off==256);++vertices;}
 static void vkCmdBindIndexBuffer(VkCommandBuffer,VkBuffer p,VkDeviceSize off,VkIndexType t){assert(p==h<VkBuffer>(41)&&off==512&&t==VK_INDEX_TYPE_UINT32);++indices;}
 static void vkCmdDrawIndexed(VkCommandBuffer,unsigned n,unsigned instances,unsigned first,int base,unsigned first_instance){assert(instances==2&&first==0&&base==-3&&first_instance==0);draw_order.push_back(n);}
 static void vkCmdDraw(VkCommandBuffer,unsigned n,unsigned instances,unsigned first,unsigned first_instance){assert(instances==2&&first==0&&first_instance==0);draw_order.push_back(n);}
};
Gen5TilePassDraw Inline(unsigned token,unsigned count,bool indexed=false){
 Fixture f;Gen5TilePassDraw d;d.key=f.Key();d.pass=h<VkRenderPass>(20);d.width=960;d.height=540;
 d.lazy=true;d.attachment_count=2;std::copy(f.views.begin(),f.views.end(),d.attachment_views.begin());
 auto p=std::make_shared<Gen5InlineRasterPacket>();p->pipeline=h<VkPipeline>(21);p->layout=h<VkPipelineLayout>(22);
 p->sets={h<VkDescriptorSet>(31),h<VkDescriptorSet>(32)};p->viewport.width=960;p->viewport.height=540;p->scissor.extent={960,540};
 p->line_width=1;p->bias_constant=2;p->bias_clamp=3;p->bias_slope=4;p->blend[3]=.5f;
 p->front.compareMask=5;p->back.compareMask=6;p->front.writeMask=7;p->back.writeMask=8;p->front.reference=9;p->back.reference=10;
 p->pushes[0].size=p->pushes[1].size=4;p->pushes[0].offset=p->pushes[1].offset=4;
 p->pushes[0].bytes[0]=static_cast<uint8_t>(count);p->pushes[1].bytes[0]=static_cast<uint8_t>(count+1);
 p->vertex_bindings=1;p->vertices[0]=h<VkBuffer>(40);p->vertex_offsets[0]=256;
 p->indexed=indexed;p->index=h<VkBuffer>(41);p->index_offset=512;p->index_type=VK_INDEX_TYPE_UINT32;
 p->count=count;p->instances=2;p->base_vertex=-3;
 d.inline_packet=std::move(p);d.inline_token=h<VkCommandBuffer>(token);assert(d.Ready());return d;
}
VkCommandBuffer Primary(){VkCommandBuffer c{};VkCommandBufferAllocateInfo a{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,nullptr,h<VkCommandPool>(2),VK_COMMAND_BUFFER_LEVEL_PRIMARY,1};assert(Driver::vkAllocateCommandBuffers(h<VkDevice>(1),&a,&c)==VK_SUCCESS);return c;}
'''

class InlineRaster(unittest.TestCase):
    execute=tile.TilePassBatch.execute

    def test_complete_state_exact_order_no_secondary_and_owned_snapshot(self):
        self.execute(r'''
int main(){auto a=Inline(10,7),b=Inline(11,9,true);const std::array<const Gen5TilePassDraw*,2> draws{&a,&b};
 auto c=Primary();auto pin=a.inline_packet;auto observations=0;
 assert(RecordGen5InlineTilePass(InlineDriver{},c,a,draws,h<VkDevice>(1),[&](auto,bool){++observations;}));
 assert(Driver::allocs==1&&Driver::begins==1&&Driver::ends==1&&InlineDriver::rasters==1&&observations==2);
 assert(InlineDriver::pipelines==2&&InlineDriver::dynamics==22&&InlineDriver::descriptors==4&&InlineDriver::pushes==4);
 assert(InlineDriver::vertices==2&&InlineDriver::indices==1);
 assert((InlineDriver::draw_order==std::vector<unsigned>{7,9}));
 assert((InlineDriver::push_values==std::vector<unsigned>{7,8,9,10}));
 assert(Driver::levels[c]==VK_COMMAND_BUFFER_LEVEL_PRIMARY&&Driver::children.empty());
 // A draw copy owns immutable CPU recording values after its producer dies.
 a.inline_packet.reset();assert(pin->pushes[0].bytes[0]==7);a.inline_packet=pin;
 Driver::vkFreeCommandBuffers(h<VkDevice>(1),h<VkCommandPool>(2),1,&c);
 FreeGen5TilePassDraw(InlineDriver{},h<VkDevice>(1),h<VkCommandPool>(2),a);
 assert(pin.use_count()==1);pin.reset();
}
''',FIXTURE)

    def test_full_group_rejected_before_recording_and_original_singleton_fallback(self):
        self.execute(r'''
int main(){auto a=Inline(10,7),b=Inline(11,9);auto c=Primary();
 const std::array<const Gen5TilePassDraw*,2> both{&a,&b};
 b.shader_order_prefix=true;assert(!RecordGen5InlineTilePass(InlineDriver{},c,a,both,h<VkDevice>(1),Gen5TileNoObservation{}));
 assert(!Driver::begins&&!InlineDriver::rasters);b.shader_order_prefix=false;
 b.key[1]++;assert(!RecordGen5InlineTilePass(InlineDriver{},c,a,both,h<VkDevice>(1),Gen5TileNoObservation{}));assert(!Driver::begins);b.key=a.key;
 b.inline_packet={};assert(!RecordGen5InlineTilePass(InlineDriver{},c,a,both,h<VkDevice>(1),Gen5TileNoObservation{}));assert(!Driver::begins);
 Driver::vkFreeCommandBuffers(h<VkDevice>(1),h<VkCommandPool>(2),1,&c);
 assert(EnsureGen5TilePassStandalone(InlineDriver{},h<VkDevice>(1),h<VkCommandPool>(2),Driver::Execute,a));
 assert(a.standalone&&InlineDriver::rasters==1&&!a.secondary);
 FreeGen5TilePassDraw(InlineDriver{},h<VkDevice>(1),h<VkCommandPool>(2),a);
}
''',FIXTURE)

    def test_real_expansion_tokens_boundaries_and_failure_do_not_omit_draws(self):
        self.execute(r'''
int main(){auto a=Inline(10,7),b=Inline(11,9);const std::array logical{a.inline_token,b.inline_token};
 auto resolve=[&](VkCommandBuffer c)->const Gen5TilePassDraw*{return c==a.inline_token?&a:c==b.inline_token?&b:nullptr;};
 unsigned groups{};auto merge=[&](const auto& first,std::span<const VkCommandBuffer> tokens){
  ++groups;assert(tokens[0]==first.inline_token);return h<VkCommandBuffer>(100+groups);};
 auto combined=ExpandGen5TilePassCommands(logical,resolve,merge);
 assert(combined.valid&&combined.count==3&&combined.commands[0]==logical[0]&&combined.commands[1]==logical[1]&&groups==1);
 b.shader_order_prefix=true;groups=0;auto split=ExpandGen5TilePassCommands(logical,resolve,merge);assert(split.valid&&split.count==4&&groups==2);
 assert(split.commands[0]==logical[0]&&split.commands[2]==logical[1]);
 auto refused=ExpandGen5TilePassCommands(logical,resolve,[](const auto&,auto){return VkCommandBuffer{};});assert(!refused.valid);
 auto p=*a.inline_packet;p.pushes[0].size=1025;assert(!p.Valid());p=*a.inline_packet;p.vertex_bindings=33;assert(!p.Valid());
 p=*a.inline_packet;p.pushes[0].offset=UINT32_MAX;assert(!p.Valid());p=*a.inline_packet;p.indexed=true;p.index={};assert(!p.Valid());
}
''',FIXTURE)

    def test_production_retains_original_guards_and_value_copies(self):
        s=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        for text in ('tile_pass.lazy && bundle_dynamic_state', 'packet->pushes[i].bytes.data()',
                     'packet->vertex_offsets[i]=fetch_buffers[source].descriptor_offset',
                     'Gen5CanDeferDrawRetirement(commands_may_defer,defer_colors',
                     'tile_pass.inline_token=command_buffer', 'draw.command_buffer==secondary[i]',
                     'owned.tile_pass = std::exchange(tile_pass, {})'):
            self.assertIn(text,s)

if __name__=='__main__':unittest.main()

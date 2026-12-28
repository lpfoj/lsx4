"""Execute full-state and delta replay against the same Vulkan state oracle."""
import unittest
from tests import test_ps5_inline_raster_packet_execution as inline

FIXTURE=inline.FIXTURE.replace('#define LSX4_PS5_INLINE_RASTER_PACKETS 1',
    '#define LSX4_PS5_INLINE_RASTER_PACKETS 1\n#define LSX4_PS5_INLINE_RASTER_STATE_CACHE 1')+r'''
struct StateDriver:Driver {
 static inline Gen5InlineRasterPacket state;
 static inline std::array<VkPipelineLayout,2> set_layouts{},push_layouts{};
 static inline std::array<std::array<uint8_t,2048>,2> push_bytes{};
 static inline std::vector<std::vector<uint64_t>> traces;
 static inline unsigned pipelines{},dynamics{},descriptors{},pushes{},vertices{},indices{};
 static uint64_t f(float x){return std::bit_cast<uint32_t>(x);}
 static void Reset(){state={};set_layouts={};push_layouts={};push_bytes={};traces.clear();
  pipelines=dynamics=descriptors=pushes=vertices=indices=0;}
 static void vkCmdBeginRenderPass(VkCommandBuffer,const VkRenderPassBeginInfo*,VkSubpassContents c){assert(c==VK_SUBPASS_CONTENTS_INLINE);}
 static void vkCmdBindPipeline(VkCommandBuffer,VkPipelineBindPoint,VkPipeline p){state.pipeline=p;++pipelines;}
 static void vkCmdSetViewport(VkCommandBuffer,unsigned i,unsigned n,const VkViewport*p){assert(!i&&n==1);state.viewport=*p;++dynamics;}
 static void vkCmdSetScissor(VkCommandBuffer,unsigned i,unsigned n,const VkRect2D*p){assert(!i&&n==1);state.scissor=*p;++dynamics;}
 static void vkCmdSetLineWidth(VkCommandBuffer,float x){state.line_width=x;++dynamics;}
 static void vkCmdSetDepthBias(VkCommandBuffer,float a,float b,float c){state.bias_constant=a;state.bias_clamp=b;state.bias_slope=c;++dynamics;}
 static void vkCmdSetBlendConstants(VkCommandBuffer,const float*p){std::copy_n(p,4,state.blend.begin());++dynamics;}
 static void vkCmdSetStencilCompareMask(VkCommandBuffer,VkStencilFaceFlags f,unsigned x){(f==VK_STENCIL_FACE_FRONT_BIT?state.front:state.back).compareMask=x;++dynamics;}
 static void vkCmdSetStencilWriteMask(VkCommandBuffer,VkStencilFaceFlags f,unsigned x){(f==VK_STENCIL_FACE_FRONT_BIT?state.front:state.back).writeMask=x;++dynamics;}
 static void vkCmdSetStencilReference(VkCommandBuffer,VkStencilFaceFlags f,unsigned x){(f==VK_STENCIL_FACE_FRONT_BIT?state.front:state.back).reference=x;++dynamics;}
 static void vkCmdBindDescriptorSets(VkCommandBuffer,VkPipelineBindPoint,VkPipelineLayout l,unsigned i,unsigned n,const VkDescriptorSet*p,unsigned d,const unsigned*){
  assert(n==1&&i<2&&!d);state.sets[i]=*p;set_layouts[i]=l;++descriptors;}
 static void vkCmdPushConstants(VkCommandBuffer,VkPipelineLayout l,VkShaderStageFlags s,unsigned off,unsigned n,const void*p){
  const unsigned i=s==VK_SHADER_STAGE_VERTEX_BIT?0:1;assert(off+n<=2048);push_layouts[i]=l;
  std::memcpy(push_bytes[i].data()+off,p,n);++pushes;}
 static void vkCmdBindVertexBuffers(VkCommandBuffer,unsigned first,unsigned n,const VkBuffer*p,const VkDeviceSize*off){
  assert(first+n<=32);std::copy_n(p,n,state.vertices.begin()+first);std::copy_n(off,n,state.vertex_offsets.begin()+first);++vertices;}
 static void vkCmdBindIndexBuffer(VkCommandBuffer,VkBuffer b,VkDeviceSize off,VkIndexType t){state.index=b;state.index_offset=off;state.index_type=t;++indices;}
 static void Trace(bool indexed,unsigned n,unsigned inst,int base){
  const auto& v=state.viewport;const auto& s=state.scissor;
  std::vector<uint64_t> row{Gen5TileHandle(state.pipeline),f(v.x),f(v.y),f(v.width),f(v.height),f(v.minDepth),f(v.maxDepth),
   uint32_t(s.offset.x),uint32_t(s.offset.y),s.extent.width,s.extent.height,f(state.line_width),f(state.bias_constant),f(state.bias_clamp),f(state.bias_slope)};
  for(auto x:state.blend)row.push_back(f(x));
  for(auto x:{state.front,state.back})for(auto value:{x.compareMask,x.writeMask,x.reference})row.push_back(value);
  for(unsigned i=0;i<2;++i){row.push_back(Gen5TileHandle(state.sets[i]));row.push_back(Gen5TileHandle(set_layouts[i]));
   row.push_back(Gen5TileHandle(push_layouts[i]));for(auto b:push_bytes[i])row.push_back(b);}
  for(unsigned i=0;i<32;++i){row.push_back(Gen5TileHandle(state.vertices[i]));row.push_back(state.vertex_offsets[i]);}
  if(indexed){row.push_back(Gen5TileHandle(state.index));row.push_back(state.index_offset);row.push_back(state.index_type);}
  row.push_back(indexed);row.push_back(n);row.push_back(inst);row.push_back(uint32_t(base));traces.push_back(std::move(row));
 }
 static void vkCmdDraw(VkCommandBuffer,unsigned n,unsigned inst,unsigned first,unsigned first_inst){assert(!first&&!first_inst);Trace(false,n,inst,0);}
 static void vkCmdDrawIndexed(VkCommandBuffer,unsigned n,unsigned inst,unsigned first,int base,unsigned first_inst){assert(!first&&!first_inst);Trace(true,n,inst,base);}
};
void Compare(const std::vector<Gen5InlineRasterPacket>& packets){
 const auto cmd=h<VkCommandBuffer>(42);StateDriver::Reset();
 for(const auto& p:packets){assert(p.Valid());p.Record(StateDriver{},cmd);}const auto expected=StateDriver::traces;
 StateDriver::Reset();Gen5InlineRasterReplay replay;
 for(const auto& p:packets)replay.Record(StateDriver{},cmd,p);
 assert(StateDriver::traces==expected&&StateDriver::traces.size()==packets.size());
}
'''

class InlineRasterState(unittest.TestCase):
    execute=inline.InlineRaster.execute

    def test_identical_state_reduced_without_omitting_any_draw(self):
        self.execute(r'''
int main(){auto p=*Inline(1,7,true).inline_packet;
 std::vector<Gen5InlineRasterPacket> packets(200,p);Compare(packets);
 assert(StateDriver::pipelines==1&&StateDriver::dynamics==11&&StateDriver::descriptors==2&&StateDriver::pushes==2);
 assert(StateDriver::vertices==1&&StateDriver::indices==1&&StateDriver::traces.size()==200);
}
''',FIXTURE)

    def test_all_dynamic_fields_exact_float_bits_and_vertex_index_state(self):
        self.execute(r'''
int main(){auto p=*Inline(1,7,true).inline_packet;std::vector<Gen5InlineRasterPacket> packets;
 for(unsigned i=0;i<256;++i){auto q=p;switch(i%28){
  case 0:q.viewport.x=float(i);break;case 1:q.viewport.y=float(i);break;
  case 2:q.viewport.width=float(i+1);break;case 3:q.viewport.height=float(i+1);break;
  case 4:q.viewport.minDepth=.25f;break;case 5:q.viewport.maxDepth=.75f;break;
  case 6:q.scissor.offset.x=-int(i);break;case 7:q.scissor.offset.y=int(i);break;
  case 8:q.scissor.extent.width=i+1;break;case 9:q.scissor.extent.height=i+1;break;
  case 10:q.line_width=2;break;case 11:q.bias_constant=-0.f;break;case 12:q.bias_clamp=-0.f;break;
  case 13:q.bias_slope=std::bit_cast<float>(0x7fc00001u+i);break;
  case 14:q.blend[i%4]=std::bit_cast<float>(0x7fc00001u+i);break;
  case 15:q.front.compareMask=i;break;case 16:q.front.writeMask=i;break;case 17:q.front.reference=i;break;
  case 18:q.back.compareMask=i;break;case 19:q.back.writeMask=i;break;case 20:q.back.reference=i;break;
  case 21:q.pipeline=h<VkPipeline>(i+100);break;
  case 22:q.vertex_bindings=2;q.vertices[1]=h<VkBuffer>(62);q.vertex_offsets[1]=i;break;
  case 23:q.vertex_offsets[0]=i;break;case 24:q.index_offset=i*4;break;
  case 25:q.index=h<VkBuffer>(i+300);break;case 26:q.index_type=VK_INDEX_TYPE_UINT16;break;
  case 27:q.indexed=false;break;}
  q.count=i;q.instances=i+1;q.base_vertex=-int(i);packets.push_back(q);packets.push_back(q);}
 // +0 and -0 are different state; equal NaN payloads are identical bits.
 for(auto bits:{0u,0x80000000u,0x7fc00001u,0x7fc00001u,0x7fc00002u}){p.viewport.x=std::bit_cast<float>(bits);packets.push_back(p);}
 Compare(packets);
}
''',FIXTURE)

    def test_layout_set_and_push_transitions_keep_stage_bytes(self):
        self.execute(r'''
int main(){auto p=*Inline(1,7).inline_packet;std::vector<Gen5InlineRasterPacket> packets{p,p};
 auto q=p;q.layout=h<VkPipelineLayout>(75);packets.push_back(q);packets.push_back(q);
 q.pushes[0].size=0;q.sets[1]={};packets.push_back(q);
 q.pushes[0]=p.pushes[0];q.sets=p.sets;packets.push_back(q);
 q.pushes[0].offset=20;packets.push_back(q);q.pushes[0].size=8;packets.push_back(q);
 q.pushes[0].bytes[7]=13;packets.push_back(q);q.pushes[1].bytes[3]=71;packets.push_back(q);
 q.sets[0]=h<VkDescriptorSet>(77);packets.push_back(q);q.layout=p.layout;packets.push_back(q);
 Compare(packets);assert(StateDriver::descriptors>=7&&StateDriver::pushes>=9);
}
''',FIXTURE)

    def test_cache_cannot_cross_primary_passes(self):
        self.execute(r'''
int main(){auto a=Inline(10,7,true),b=Inline(11,7,true);const std::array<const Gen5TilePassDraw*,2> draws{&a,&b};
 StateDriver::Reset();auto c=Primary(),d=Primary();
 assert(RecordGen5InlineTilePass(StateDriver{},c,a,draws,h<VkDevice>(1),Gen5TileNoObservation{}));
 assert(StateDriver::pipelines==1&&StateDriver::dynamics==11&&StateDriver::traces.size()==2);
 assert(RecordGen5InlineTilePass(StateDriver{},d,a,draws,h<VkDevice>(1),Gen5TileNoObservation{}));
 assert(StateDriver::pipelines==2&&StateDriver::dynamics==22&&StateDriver::descriptors==4&&StateDriver::pushes==4);
 assert(StateDriver::traces.size()==4);
}
''',FIXTURE)

    def test_ps4_header_emits_no_ps5_cache(self):
        self.execute('int main(){return 0;}',
            '#define LSX4_PS5_INLINE_RASTER_STATE_CACHE 1\n#include "gen5_inline_raster_packet.h"\n')

if __name__=='__main__':unittest.main()

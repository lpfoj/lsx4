"""PS4-style core dynamic state reuse in the PS5-only opt-in pipeline path."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as bundle

ROOT = Path(__file__).resolve().parents[1]


class DynamicPipelineReuse(unittest.TestCase):
    execute = bundle.GraphicsPipelineBundleCache.execute

    def test_dynamic_values_reuse_static_values_shader_and_shape_still_partition(self):
        self.execute(r'''
int main(){
 const std::array states{VK_DYNAMIC_STATE_VIEWPORT,VK_DYNAMIC_STATE_SCISSOR,VK_DYNAMIC_STATE_LINE_WIDTH,
  VK_DYNAMIC_STATE_DEPTH_BIAS,VK_DYNAMIC_STATE_BLEND_CONSTANTS,VK_DYNAMIC_STATE_STENCIL_COMPARE_MASK,
  VK_DYNAMIC_STATE_STENCIL_WRITE_MASK,VK_DYNAMIC_STATE_STENCIL_REFERENCE};
 // Every subset checks both the ignored dynamic values and retained static ones.
 for(unsigned bits=1;bits<256;++bits){Fixture f;std::vector<VkDynamicState>selected;
  for(unsigned i=0;i<8;++i)if(bits&(1u<<i))selected.push_back(states[i]);
  VkPipelineDynamicStateCreateInfo dynamic{VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO,
   nullptr,0,uint32_t(selected.size()),selected.data()};f.pipeline.pDynamicState=&dynamic;
  const auto key=f.Key();
  auto check=[&](unsigned index,auto change){Fixture other=f;other.Rebind();change(other);
   assert((other.Key()==key)==bool(bits&(1u<<index)));};
  check(0,[](auto&v){v.viewport.x=17;v.viewport.height=321;v.viewport.minDepth=0.3f;});
  check(1,[](auto&v){v.scissor.offset.x=19;v.scissor.extent.height=333;});
  check(2,[](auto&v){v.raster.lineWidth=2;});
  check(3,[](auto&v){v.raster.depthBiasConstantFactor=1;v.raster.depthBiasClamp=2;v.raster.depthBiasSlopeFactor=3;});
  check(4,[](auto&v){v.blend.blendConstants[0]=0.1f;v.blend.blendConstants[3]=0.9f;});
  check(5,[](auto&v){v.ds.front.compareMask=3;v.ds.back.compareMask=5;});
  check(6,[](auto&v){v.ds.front.writeMask=7;v.ds.back.writeMask=9;});
  check(7,[](auto&v){v.ds.front.reference=11;v.ds.back.reference=13;});
  // List order is irrelevant, but counts, code and non-dynamic state are not.
  std::reverse(selected.begin(),selected.end());assert(f.Key()==key);
  f.code[0][3]^=1;assert(!(f.Key()==key));f.code[0][3]^=1;
  f.ds.front.passOp=VK_STENCIL_OP_INVERT;assert(!(f.Key()==key));
 }
 Fixture f;VkDynamicState one=VK_DYNAMIC_STATE_VIEWPORT;
 VkPipelineDynamicStateCreateInfo d{VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO,nullptr,0,1,&one};
 f.pipeline.pDynamicState=&d;const auto key=f.Key();
 f.views.pViewports=nullptr;assert(f.Key()==key); // Valid ignored pointer.
 f.views.viewportCount=2;assert(!(f.Key()==key));f.views.viewportCount=1;
 f.views.pScissors=nullptr;Gen5GraphicsPipelineKey out;assert(!MakeGen5GraphicsPipelineKey(f.Input(),out));
 f.views.pScissors=&f.scissor;
 for(auto unsupported:{VK_DYNAMIC_STATE_DEPTH_BOUNDS,VK_DYNAMIC_STATE_CULL_MODE,VK_DYNAMIC_STATE_VIEWPORT_WITH_COUNT}){
  one=unsupported;assert(!MakeGen5GraphicsPipelineKey(f.Input(),out));}
 one=VK_DYNAMIC_STATE_VIEWPORT;d.flags=1;assert(!MakeGen5GraphicsPipelineKey(f.Input(),out));d.flags=0;
 d.pNext=&f;assert(!MakeGen5GraphicsPipelineKey(f.Input(),out));d.pNext=nullptr;
 std::array duplicate{one,one};d.dynamicStateCount=2;d.pDynamicStates=duplicate.data();
 assert(!MakeGen5GraphicsPipelineKey(f.Input(),out));d.dynamicStateCount=9;
 assert(!MakeGen5GraphicsPipelineKey(f.Input(),out));d.dynamicStateCount=1;d.pDynamicStates=nullptr;
 assert(!MakeGen5GraphicsPipelineKey(f.Input(),out));
}
''')

    def test_actual_command_replay_does_not_inherit_cached_dynamic_values(self):
        text = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body = support.block(text, 'void SetGen5CachedGraphicsDynamicState(')
        self.execute(r'''
struct DriverCommandState{};
struct State{VkViewport viewport{};VkRect2D scissor{};float width{},bias{},clamp{},slope{},blend[4]{};
 uint32_t compare[2]{},write[2]{},reference[2]{};unsigned calls{};};
std::map<VkCommandBuffer,State>recorded;
void DriverSetViewport(DriverCommandState&,VkCommandBuffer c,const VkViewport&v){recorded[c].viewport=v;++recorded[c].calls;}
void DriverSetScissor(DriverCommandState&,VkCommandBuffer c,const VkRect2D&v){recorded[c].scissor=v;++recorded[c].calls;}
void SetWidth(VkCommandBuffer c,float v){recorded[c].width=v;++recorded[c].calls;}
void SetBias(VkCommandBuffer c,float a,float b,float d){auto&s=recorded[c];s.bias=a;s.clamp=b;s.slope=d;++s.calls;}
void SetBlend(VkCommandBuffer c,const float*v){std::memcpy(recorded[c].blend,v,16);++recorded[c].calls;}
unsigned face(VkStencilFaceFlags f){assert(f==VK_STENCIL_FACE_FRONT_BIT||f==VK_STENCIL_FACE_BACK_BIT);return f==VK_STENCIL_FACE_BACK_BIT;}
void SetCompare(VkCommandBuffer c,VkStencilFaceFlags f,uint32_t v){recorded[c].compare[face(f)]=v;++recorded[c].calls;}
void SetWrite(VkCommandBuffer c,VkStencilFaceFlags f,uint32_t v){recorded[c].write[face(f)]=v;++recorded[c].calls;}
void SetReference(VkCommandBuffer c,VkStencilFaceFlags f,uint32_t v){recorded[c].reference[face(f)]=v;++recorded[c].calls;}
#define vkCmdSetLineWidth SetWidth
#define vkCmdSetDepthBias SetBias
#define vkCmdSetBlendConstants SetBlend
#define vkCmdSetStencilCompareMask SetCompare
#define vkCmdSetStencilWriteMask SetWrite
#define vkCmdSetStencilReference SetReference
''' + body + r'''
int main(){Fixture f;
 for(unsigned i=1;i<4;++i){DriverCommandState state;auto command=handle<VkCommandBuffer>(i);
  f.viewport.x=float(i*7);f.scissor.offset.y=i*13;f.raster.depthBiasSlopeFactor=float(i);
  f.ds.front.compareMask=3*i;f.ds.back.compareMask=5*i;f.ds.front.writeMask=7*i;f.ds.back.writeMask=11*i;
  f.ds.front.reference=13*i;f.ds.back.reference=17*i;f.blend.blendConstants[0]=float(i)/4;
  SetGen5CachedGraphicsDynamicState(state,command,f.viewport,f.scissor,f.raster,f.ds,f.blend);
  const auto&r=recorded.at(command);assert(r.calls==11&&r.viewport.x==f.viewport.x&&r.scissor.offset.y==f.scissor.offset.y);
  assert(r.width==f.raster.lineWidth&&r.bias==f.raster.depthBiasConstantFactor&&r.clamp==f.raster.depthBiasClamp&&r.slope==float(i));
  assert(!std::memcmp(r.blend,f.blend.blendConstants,16));
  assert(r.compare[0]==3*i&&r.compare[1]==5*i&&r.write[0]==7*i&&r.write[1]==11*i&&r.reference[0]==13*i&&r.reference[1]==17*i);
 }
 assert(recorded.at(handle<VkCommandBuffer>(1)).viewport.x==7);
}
''')
        gfx = text[text.index('bool ExecuteVulkanGen5Graphics('):]
        replay = gfx.index('SetGen5CachedGraphicsDynamicState(driver_state, command_buffer,')
        self.assertLess(gfx.index('DriverBindPipeline(\n        driver_state, command_buffer, pipeline);'), replay)
        self.assertLess(replay, gfx.index('    if (draw.indexed) {\n        DriverBindIndexBuffer('))
        self.assertIn('const bool bundle_dynamic_state = prepare_pipeline_bundle && !raster_stripes;', gfx)

    def test_bulk_shader_words_exact_bytes_bounds_and_oom(self):
        self.execute(r'''
int main(){using namespace Gen5GraphicsPipelineKeyDetail;
 for(size_t count:{size_t(0),size_t(1),size_t(7934),Gen5GraphicsPipelineMaxKeyBytes/4}){
  std::vector<uint32_t>data(count);for(size_t i=0;i<count;++i)data[i]=uint32_t(i*17);
  Writer bulk,scalar;bulk.Words(data);for(auto word:data)scalar.U(word);
  assert(bulk.valid&&bulk.words==scalar.words&&Hash(bulk.words)==Hash(scalar.words));
  if(count==Gen5GraphicsPipelineMaxKeyBytes/4){bulk.U(7);assert(!bulk.valid&&bulk.words==data);}
 }
 Writer too_big;too_big.U(1);std::vector<uint32_t>data(Gen5GraphicsPipelineMaxKeyBytes/4);
 too_big.Words(data);assert(!too_big.valid&&too_big.words==std::vector<uint32_t>{1});
 Fixture f;auto original=f.Key(),out=original;fail_new=true;
 assert(!MakeGen5GraphicsPipelineKey(f.Input(),out)&&out==original&&!fail_new);
}
''')


if __name__ == '__main__':
    unittest.main()

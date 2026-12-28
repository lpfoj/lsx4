"""Run production interpolation emission against a tiny instruction evaluator."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
GEN5 = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader'


class ManualInterpolationExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_production_raw_delta_alias_and_default_values(self):
        source=(GEN5/'recompiler/spirvEmitter/spirvEmitterValues.cpp').read_text()
        header=(GEN5/'pixelParameterContract.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <bit>
#include <cmath>
#include <map>
#include <vector>
using namespace Libs::Graphics;
enum class ShaderType{Vertex,Pixel};
namespace IR {
 enum class StageInputKind{BaryCoordSmooth,BaryCoordNoPerspective};
 struct Instruction{unsigned dst=0;struct {unsigned attr=0,chan=0,interpolation_parameter=3;} input_info;};
}
enum {OpAccessChain,OpLoad,OpFSub,OpFAdd,OpFMul,OpBitcast,OpCompositeExtract};
struct Builder{
 uint32_t next=100; std::map<uint32_t,uint32_t> values;
 std::map<uint32_t,std::vector<uint32_t>> chains;
 std::array<std::array<uint32_t,4>,3> vertex{};
 std::array<float,3> bary{0.2f,0.3f,0.5f};
 uint32_t AllocateId(){return next++;}
 void AddFunction(std::initializer_list<uint32_t> args){
  std::vector<uint32_t> a(args);auto& dst=values[a[2]];
  if(a[0]==OpAccessChain){
   std::vector<uint32_t> indexes{a[3]};
   for(unsigned i=4;i<a.size();++i)indexes.push_back(values.at(a[i]));
   chains[a[2]]=indexes;
  }else if(a[0]==OpLoad){
   const auto& p=chains.at(a[3]);
   dst=p[0]==10?vertex.at(p[1]).at(p[2]):std::bit_cast<uint32_t>(bary.at(p[1]));
  }else if(a[0]==OpBitcast)dst=values.at(a[3]);
  else {
   const float x=std::bit_cast<float>(values.at(a[3])),y=std::bit_cast<float>(values.at(a[4]));
   dst=std::bit_cast<uint32_t>(a[0]==OpFSub?x-y:a[0]==OpFAdd?x+y:x*y);
  }
 }
};
struct Pixel {unsigned input_num=1;uint32_t interpolator_settings[32]{};bool ps_no_perspective=false;};
struct Binding {uint32_t variable_id=10;bool per_vertex=true;};
struct EmitterState {ShaderType stage=ShaderType::Pixel;Pixel* pixel_input_info;Builder builder;Binding input;
 uint32_t ptr_input_float=1,float_type=2,uint_type=3,vec4_float_type=4;uint32_t stored=0;};
const Binding* InputBindingForParameter(EmitterState& s,uint32_t){return &s.input;}
uint32_t ConstantU32(EmitterState& s,uint32_t v){auto id=s.builder.AllocateId();s.builder.values[id]=v;return id;}
uint32_t InputVariableForKind(EmitterState&,IR::StageInputKind){return 20;}
void EmitStoreU32(EmitterState& s,uint32_t,uint32_t value){s.stored=s.builder.values.at(value);}
uint32_t EmitVertexParameterComponentU32(EmitterState&,const Binding&,uint32_t){std::abort();}
''' + execution.block(source,'void EmitLoadInputF32(') + r'''
int main(){
 Pixel p;p.interpolator_settings[0]=0x420;EmitterState s;s.pixel_input_info=&p;
 IR::Instruction i;
 const std::array<uint32_t,3> packed{0x12345678,0x87654321,0xff7fffff};
 for(unsigned v=0;v<3;++v)s.builder.vertex[v][0]=packed[v];
 for(unsigned mode=0;mode<3;++mode){i.input_info.interpolation_parameter=mode;
  EmitLoadInputF32(s,i);assert(s.stored==packed[(mode+1)%3]);}
 // Ordinary P10/P20 are differences; custom packed values above are NOT.
 p.interpolator_settings[0]=0;
 for(unsigned v=0;v<3;++v)s.builder.vertex[v][0]=std::bit_cast<uint32_t>(float(2+v*3));
 for(unsigned mode=0;mode<3;++mode){i.input_info.interpolation_parameter=mode;
  EmitLoadInputF32(s,i);assert(std::bit_cast<float>(s.stored)==(mode==0?3.f:mode==1?6.f:2.f));}
 i.input_info.interpolation_parameter=3;EmitLoadInputF32(s,i);
 assert(std::fabs(std::bit_cast<float>(s.stored)-5.9f)<0.0001f);
 p.interpolator_settings[0]=0x400;EmitLoadInputF32(s,i);assert(std::bit_cast<float>(s.stored)==2.f);
 for(unsigned def=0;def<4;++def)for(unsigned c=0;c<4;++c)for(unsigned m=0;m<4;++m){
  p.interpolator_settings[0]=0x20|(def<<8);i.input_info.chan=c;i.input_info.interpolation_parameter=m;
  EmitLoadInputF32(s,i);assert(s.stored==((m>=2 && (c==3?(def&1):(def&2)))?0x3f800000u:0u));
 }
 assert(PixelParameterIsCustom(0x427)); assert(!PixelParameterIsFlatSetting(0x427));
 assert(PixelParameterIsFlatSetting(0x407)); assert(!PixelParameterIsCustom(0x1880427));
}
''')

    def test_capability_gate_all_combinations_and_fail_closed_draw(self):
        profile=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        function=execution.block(profile,'constexpr bool FragmentBarycentricAvailable(')
        self.execute('#include <cstdint>\n#include <cassert>\nusing u32=uint32_t;\n'
                     'constexpr u32 VulkanApiVersion11=(1u<<22)|(1u<<12);\n'+function+r'''
int main(){
 // Legacy Mali 1.1/no extension remains unavailable; current Adreno/Turnip
 // requires all queried/enabled facts. No vendor or version-only promotion.
 for(u32 api:{1u<<22,VulkanApiVersion11,(1u<<22)|(4u<<12)})
  for(unsigned bits=0;bits<32;++bits){
   bool p=bits&1,e=bits&2,f=bits&4,s=bits&8,g=bits&16;
   assert(FragmentBarycentricAvailable(api,p,e,f,s,g)==
      ((api>=VulkanApiVersion11||p)&&e&&f&&s&&g));
  }
}
'''.replace('int main(){','#include <initializer_list>\nint main(){'))
        presenter=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        draw=execution.block(presenter,'bool ExecuteVulkanGen5Graphics(')
        self.assertLess(draw.index('fragment-barycentric-unavailable'),draw.index('create_guest_buffers'))
        self.assertIn('unwritten-per-vertex-input',draw)
        self.assertIn('barycentric_features.pNext = supported_features2.pNext',presenter)


if __name__=='__main__':unittest.main()

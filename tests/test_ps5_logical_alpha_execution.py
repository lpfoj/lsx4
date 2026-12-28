"""Run mapped native blend equations and the real synthetic-alpha export emitter."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
GEN5 = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'


class Ps5LogicalAlpha(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_mapped_equations_match_logical_channels_and_write_masks(self):
        header = (ROOT / 'src/executor/ps5_desktop/agc_blend_contract.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <algorithm>
#include <cassert>
#include <cmath>
#include <random>
using namespace Lsx4::Ps5Desktop;
using Vec=std::array<float,4>;
float factor(unsigned f,unsigned c,Vec s,Vec d,Vec secondary,Vec k){
 switch(f){case 0:return 0;case 1:return 1;case 2:return s[c];case 3:return 1-s[c];
 case 4:return s[3];case 5:return 1-s[3];case 6:return d[3];case 7:return 1-d[3];
 case 8:return d[c];case 9:return 1-d[c];case 10:return c==3?1:std::min(s[3],1-d[3]);
 case 13:return k[c];case 14:return 1-k[c];case 15:return secondary[c];case 16:return 1-secondary[c];
 case 17:return secondary[3];case 18:return 1-secondary[3];case 19:return k[3];case 20:return 1-k[3];}
 assert(false);return 0;
}
float apply(unsigned op,float s,float d,float sf,float df){
 switch(op){case 0:return s*sf+d*df;case 1:return s*sf-d*df;case 2:return std::min(s,d);
 case 3:return std::max(s,d);case 4:return d*df-s*sf;}assert(false);return 0;
}
int main(){
 std::array<unsigned,4> permutation{0,1,2,3};std::mt19937 rng(17);unsigned checked=0;
 do{uint8_t map=0;for(unsigned c=0;c<4;++c)map|=permutation[c]<<(c*2);
  for(unsigned mask=0;mask<16;++mask){auto physical=MapAgcColorWriteMask(mask,map);
   for(unsigned c=0;c<4;++c)assert(bool(physical&(1u<<c))==bool(mask&(1u<<permutation[c])));}
  for(unsigned f=0;f<=20;++f)for(unsigned g=0;g<=20;++g)
  for(unsigned op=0;op<5;++op)for(unsigned alpha_case=0;alpha_case<3;++alpha_case){
   AgcBlendContract original;if(!DecodeAgcBlend(0x40000000u|f|(g<<8)|(op<<5),original))continue;
   if(alpha_case){original.source_alpha=alpha_case==1?1:0;original.destination_alpha=5;original.alpha_operation=0;}
   auto b=original;AgcAlphaBlendSource source;if(!ResolveAgcBlendMapping(b,map,source))continue;
   for(unsigned n=0;n<5;++n){Vec s,d,k,second;
    for(unsigned c=0;c<4;++c){s[c]=float(rng()%1000)/1000;d[c]=float(rng()%1000)/1000;k[c]=float(rng()%1000)/1000;second[c]=float(rng()%1000)/1000;}
    Vec ps,pd,secondary;for(unsigned c=0;c<4;++c){ps[c]=s[permutation[c]];pd[c]=d[permutation[c]];secondary[c]=second[permutation[c]];}
    if(source!=AgcAlphaBlendSource::None){secondary.fill(s[3]);
     for(unsigned c=0;c<4;++c)if(permutation[c]==3){
      if(source==AgcAlphaBlendSource::SourceAlphaOne)secondary[c]=1;
      if(source==AgcAlphaBlendSource::SourceAlphaZero)secondary[c]=0;
     }}
    for(unsigned c=0;c<4;++c){auto logical=permutation[c];
     auto sf=logical==3?original.source_alpha:original.source_color;
     auto df=logical==3?original.destination_alpha:original.destination_color;
     auto aop=logical==3?original.alpha_operation:original.color_operation;
     auto expected=apply(aop,s[logical],d[logical],factor(sf,logical,s,d,second,k),factor(df,logical,s,d,second,k));
     sf=c==3?b.source_alpha:b.source_color;df=c==3?b.destination_alpha:b.destination_color;aop=c==3?b.alpha_operation:b.color_operation;
     auto actual=apply(aop,ps[c],pd[c],factor(sf,c,ps,pd,secondary,k),factor(df,c,ps,pd,secondary,k));
     assert(std::fabs(expected-actual)<1e-6f);++checked;
    }
   }
  }
 }while(std::next_permutation(permutation.begin(),permutation.end()));
 assert(checked>100000);
 assert(AgcColorExportMapping(12,7,2)==0x1b&&AgcColorExportMapping(12,7,1)==0xc6&&AgcColorExportMapping(12,6,2)==0xe4);
}
''')

    def test_actual_emitter_preserves_alpha_before_primary_swizzle(self):
        text = (GEN5 / 'spirvEmitter/spirvEmitterExport.cpp').read_text(encoding='utf-8')
        functions = '\n'.join(execution.block(text, s) for s in ('uint32_t ApplyMrtExportMapping(', 'void EmitExport('))
        self.execute(r'''
#include <array>
#include <bit>
#include <cassert>
#include <cstdint>
#include <initializer_list>
enum {OpVectorShuffle,OpCompositeInsert,OpStore,OpAccessChain};
enum class ShaderType{Pixel,Vertex};
enum class ShaderAlphaBlendSource{None,SourceAlpha,SourceAlphaOne,SourceAlphaZero};
namespace IR {enum class ExportTargetKind{Null,Primitive,MrtZ,Mrt,Position};
struct Export{ExportTargetKind kind;unsigned index=0;};struct Instruction {Export export_info;};}
struct Mapping {uint8_t packed=0xe4;bool IsIdentity()const{return packed==0xe4;}unsigned Map(unsigned c)const{return (packed>>(c*2))&3;}};
struct Pixel {ShaderAlphaBlendSource alpha_blend_source=ShaderAlphaBlendSource::None;std::array<Mapping,8> target_export_mapping;};
using Vec=std::array<float,4>;
struct Builder {unsigned next=5;std::array<Vec,64> values{};Vec primary{},secondary{};
 unsigned AllocateId(){assert(next<64);return next++;}
 void AddFunction(std::initializer_list<uint32_t> x){auto p=x.begin();
  if(p[0]==OpStore){if(p[1]==50)primary=values[p[2]];else if(p[1]==51)secondary=values[p[2]];else assert(false);return;}
  if(p[0]==OpVectorShuffle){for(unsigned c=0;c<4;++c)values[p[2]][c]=values[p[3]][p[5+c]];return;}
  if(p[0]==OpCompositeInsert){values[p[2]]=values[p[4]];values[p[2]][p[5]]=values[p[3]][0];return;}
  assert(false);
 }};
struct EmitterState{ShaderType stage=ShaderType::Pixel;Pixel* pixel_input_info;Builder builder;
 unsigned vec4_float_type=1,ptr_output_vec4_float=2;};
unsigned ConstantF32(EmitterState& s,unsigned bits){auto id=s.builder.AllocateId();s.builder.values[id].fill(std::bit_cast<float>(bits));return id;}
unsigned ConstantU32(EmitterState&,unsigned){return 0;}
unsigned OutputVariableForExport(EmitterState&,IR::Export e){return e.kind==IR::ExportTargetKind::Mrt?50+e.index:0;}
bool ExportWritesData(const IR::Instruction&){return true;}
void EmitMrtZExport(EmitterState&,const IR::Instruction&){assert(false);}
unsigned EmitExportVec4F32(EmitterState&,const IR::Instruction&){return 1;}
''' + functions + r'''
int main(){
 for(unsigned mapping:{0x1bu,0xc6u,0xe4u})for(unsigned mode=0;mode<4;++mode){
  Pixel p;p.alpha_blend_source=static_cast<ShaderAlphaBlendSource>(mode);p.target_export_mapping[0].packed=mapping;
  EmitterState s;s.pixel_input_info=&p;s.builder.values[1]={0.1f,0.2f,0.3f,0.7f};
  EmitExport(s,{{IR::ExportTargetKind::Mrt,0}});
  for(unsigned c=0;c<4;++c){auto logical=(mapping>>(2*c))&3;assert(s.builder.primary[c]==s.builder.values[1][logical]);
   if(!mode)assert(s.builder.secondary[c]==0);else{
    float expected=0.7f;if(logical==3&&mode==2)expected=1;if(logical==3&&mode==3)expected=0;
    assert(s.builder.secondary[c]==expected);}}
 }
}
''')


if __name__ == '__main__':
    unittest.main()

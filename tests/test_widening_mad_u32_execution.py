"""Execute actual widening-MAD lowering against modulo64/carry reference."""
from pathlib import Path
import unittest
from test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]


class WideningMad(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_production_arithmetic_boundaries_random_and_alias(self):
        code = (ROOT/'funnel-arm/src/shader_recompiler/frontend/translate/vector_alu.cpp').read_text()
        function = block(code, 'void Translator::V_MAD_U64_U32(')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <random>
#include <limits>
namespace IR {using U32=uint32_t; using U64=uint64_t; using U1=bool;}
enum class CodegenQuirk {LowerWideningU32MadToU32};
struct Profile {bool lower; bool HasCodegenQuirk(CodegenQuirk)const{return lower;}};
struct Emitter {
 bool vcc=false; unsigned native64=0;
 uint32_t IMul(uint32_t a,uint32_t b){return a*b;}
 uint64_t IMul(uint64_t a,uint64_t b){++native64;return a*b;}
 uint32_t IMulHi(uint32_t a,uint32_t b,bool sign){assert(!sign);return (uint64_t(a)*b)>>32;}
 uint64_t UConvert(int bits,uint32_t a){assert(bits==64);return a;}
 uint64_t IAdd(uint64_t a,uint64_t b){++native64;return a+b;}
 std::array<uint32_t,2> IAddCarry(uint32_t a,uint32_t b){uint64_t s=uint64_t(a)+b;return {uint32_t(s),uint32_t(s>>32)};}
 std::array<uint32_t,2> UnpackUint2x32(uint64_t x){return {uint32_t(x),uint32_t(x>>32)};}
 uint64_t PackUint2x32(std::array<uint32_t,2>x){return x[0]|(uint64_t(x[1])<<32);}
 std::array<uint32_t,2> CompositeConstruct(uint32_t a,uint32_t b){return {a,b};}
 uint32_t CompositeExtract(std::array<uint32_t,2>x,unsigned i){return x.at(i);}
 uint32_t Imm32(uint32_t x){return x;}
 bool INotEqual(uint32_t a,uint32_t b){return a!=b;}
 bool ILessThan(uint64_t a,uint64_t b,bool sign){assert(!sign);return a<b;}
 bool LogicalOr(bool a,bool b){return a||b;}
 void SetVcc(bool v){vcc=v;}
};
struct GcnInst {std::array<unsigned,3> src;std::array<unsigned,1> dst;};
struct Translator {
 Profile profile{}; Emitter ir; std::array<uint32_t,8> regs{};
 template<class T>T GetSrc(unsigned r){return regs.at(r);}
 template<class T>T GetSrc64(unsigned r){return uint64_t(regs.at(r))|(uint64_t(regs.at(r+1))<<32);}
 void SetDst64(unsigned r,uint64_t v){regs.at(r)=uint32_t(v);regs.at(r+1)=v>>32;}
 void V_MAD_U64_U32(const GcnInst&);
};
''' + function + r'''
int main(){
 std::mt19937_64 random(0x57357312);
 const uint32_t edges[]={0,1,2,0x7fffffff,0x80000000,0xfffffffe,0xffffffff};
 auto check=[](uint32_t a,uint32_t b,uint64_t c){
  uint64_t product=uint64_t(a)*b, expected=product+c;
  bool carry=expected<product;
  for(bool lower:{false,true}) for(unsigned dst:{0u,1u,2u,4u}) {
   Translator t; t.profile.lower=lower;
   t.regs[0]=a;t.regs[1]=b;t.regs[2]=uint32_t(c);t.regs[3]=c>>32;
   t.V_MAD_U64_U32({{0,1,2},{dst}});
   assert(t.GetSrc64<uint64_t>(dst)==expected && t.ir.vcc==carry);
   assert(t.ir.native64==(lower?0u:2u));
  }
 };
 for(auto a:edges)for(auto b:edges)for(auto lo:edges)for(auto hi:edges)
  check(a,b,lo|(uint64_t(hi)<<32));
 for(unsigned i=0;i<25000;++i)check(uint32_t(random()),uint32_t(random()),random());
}
''')

    def test_quirk_does_not_leak_to_other_driver_profiles(self):
        header = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        types = (ROOT/'funnel-arm/src/common/types.h').as_posix()
        header = header.replace('#include "common/types.h"', f'#include "{types}"')
        self.execute(header + r'''
#include <cassert>
int main(){using namespace Vulkan;
 constexpr auto q=static_cast<u64>(CapabilityQuirk::LowerWideningU32MadToU32);
 assert(ExactProprietaryAdreno840PipelineQuirks(MobileDriverFamily::QualcommProprietary,QualcommVendorId,Adreno840DeviceId)&q);
 assert(!(ExactProprietaryAdreno840PipelineQuirks(MobileDriverFamily::MesaTurnip,QualcommVendorId,Adreno840DeviceId)&q));
 assert(!(ExactProprietaryAdreno840PipelineQuirks(MobileDriverFamily::QualcommProprietary,QualcommVendorId,Adreno750DeviceId)&q));
 assert(!(ExactProprietaryAdreno840PipelineQuirks(MobileDriverFamily::ArmProprietary,0x13b5,0)&q));
 assert(!(ExactProprietaryAdreno840PipelineQuirks(MobileDriverFamily::Unknown,QualcommVendorId,Adreno840DeviceId)&q));
 assert(PipelineStorageDriverQuirks(q)==q);
}
''')
        profile = (ROOT/'funnel-arm/src/shader_recompiler/profile.h').read_text()
        self.assertIn('LowerWideningU32MadToU32 = 1U << 5', profile)
        cache = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp').read_text()
        self.assertIn('Shader::CodegenQuirk::LowerWideningU32MadToU32', cache)
        serial = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_serialization.cpp').read_text()
        self.assertIn('profile.codegen_quirks,', serial)


if __name__ == '__main__':
    unittest.main()

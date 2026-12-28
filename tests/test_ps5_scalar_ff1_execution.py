"""Execute production 64-bit first-set-bit emission, not a copied formula."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
GEN5 = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'

class ScalarFf1(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_emitter_zero_all_bits_aliases_and_random_pairs(self):
        text = (GEN5/'spirvEmitter/spirvEmitterAluOps.cpp').read_text(encoding='utf-8')
        emit = execution.block(text, 'void EmitFindLsbU64(')
        self.execute(r'''
#include <array>
#include <bit>
#include <cassert>
#include <cstdint>
#include <initializer_list>
#include <random>
enum {OpExtInst,OpBitcast,OpIAdd,OpINotEqual,OpSelect};
constexpr unsigned GlslFindILsb=73;
namespace IR {struct Instruction {std::array<unsigned,1> src{0};unsigned dst=0;};}
struct Builder {unsigned next=16;std::array<uint32_t,64> v{};
 unsigned AllocateId(){assert(next<64);return next++;}
 void AddFunction(std::initializer_list<unsigned> ops){auto p=ops.begin();auto id=p[2];
  switch(p[0]){case OpExtInst:assert(p[4]==GlslFindILsb);
   v[id]=v[p[5]]?std::countr_zero(v[p[5]]):UINT32_MAX;break;
   case OpBitcast:v[id]=v[p[3]];break;
   case OpIAdd:v[id]=v[p[3]]+v[p[4]];break;
   case OpINotEqual:v[id]=v[p[3]]!=v[p[4]];break;
   case OpSelect:v[id]=v[p[3]]?v[p[4]]:v[p[5]];break;
   default:assert(false);}}};
struct EmitterState {Builder builder;unsigned uint_type=0,int_type=0,bool_type=0,glsl_std450=0;
 std::array<uint32_t,4> registers{};unsigned loads=0,stores=0;};
unsigned ConstantU32(EmitterState& s,unsigned v){auto id=s.builder.AllocateId();s.builder.v[id]=v;return id;}
unsigned EmitSequentialValueLoad(EmitterState& s,unsigned reg,unsigned offset){
 assert(s.stores==0&&offset<2);++s.loads;return ConstantU32(s,s.registers[reg+offset]);}
void EmitStoreU32(EmitterState& s,unsigned dst,unsigned value){assert(s.loads==2);++s.stores;s.registers[dst]=s.builder.v[value];}
''' + emit + r'''
void Check(uint64_t input){for(unsigned dst:{0u,1u,2u}){EmitterState s;
 s.registers={uint32_t(input),uint32_t(input>>32),0xa5a5a5a5,0x12345678};
 auto before=s.registers;IR::Instruction i;i.dst=dst;EmitFindLsbU64(s,i);
 uint32_t expected=UINT32_MAX;for(unsigned bit=0;bit<64;++bit)if(input&(uint64_t(1)<<bit)){expected=bit;break;}
 assert(s.registers[dst]==expected&&s.stores==1);
 for(unsigned r=0;r<4;++r)if(r!=dst)assert(s.registers[r]==before[r]);}}
int main(){Check(0);Check(UINT64_MAX);Check(0xffffffff00000000ull);
 for(unsigned bit=0;bit<64;++bit){Check(uint64_t(1)<<bit);Check(UINT64_MAX<<bit);}
 std::mt19937_64 random(261010);for(int n=0;n<10000;++n)Check(random());}
''')

    def test_real_pipeline_wiring_and_boolean_mask_guard(self):
        for name, token in (
            ('ScalarAluOps.cpp', '{0x14u, Opcode::SFf1I32B64}'),
            ('shaderIR/ShaderIROpcodes.cpp', '{Decoder::Opcode::SFf1I32B64, Opcode::FindLsbU64}'),
            ('spirvEmitter/spirvEmitterControlFlow.cpp', 'case IR::Opcode::FindLsbU64: EmitFindLsbU64(state, inst);'),
        ):
            self.assertIn(token, (GEN5/name).read_text(encoding='utf-8'))
        source=(GEN5/'SpirvEmitter.cpp').read_text(encoding='utf-8')
        self.assertIn('64-bit first-set-bit requires physical wave masks', source)
        self.assertIn('case IR::Opcode::FindLsbU64:', execution.block(source,'bool ProgramRequiresExactSubgroupSize('))
        collect=(GEN5/'spirvEmitter/spirvEmitterAnalysis.cpp').read_text(encoding='utf-8')
        self.assertIn('inst.op == IR::Opcode::FindLsbU64',collect)

if __name__ == '__main__': unittest.main()

"""Execute Gen5 DS permute emission against an independent RDNA2 lane oracle."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
GEN5 = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'


class Ps5DsPermute(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_production_emitter_wave_halves_collisions_exec_and_inactive_sources(self):
        emitter = (GEN5 / 'spirvEmitter/spirvEmitterMemory.cpp').read_text(encoding='utf-8')
        function = execution.block(emitter, 'void EmitDsPermuteB32(')
        self.execute(r'''
#include <array>
#include <bit>
#include <cassert>
#include <cstdint>
#include <initializer_list>
#include <random>
enum {OpShiftRightLogical,OpGroupNonUniformBallot,OpVectorExtractDynamic,OpNot,
 OpBitwiseAnd,OpExtInst,OpBitcast,OpGroupNonUniformShuffle,OpAdd,OpOr,OpSelect,
 OpLogicalAnd,OpNonZero};
constexpr unsigned ScopeSubgroup=3,GlslFindUMsb=75;
namespace IR {struct Operand{unsigned id;uint32_t imm=0;};struct Instruction{
 std::array<Operand,3> src{{{1},{2},{0}}};unsigned dst=0;};}
using Lanes=std::array<uint32_t,64>;
struct Builder {
 unsigned width=64,next=8;std::array<Lanes,256> values{};
 std::array<std::array<uint32_t,4>,256> ballots{};
 std::array<bool,64> exec{},alive{};
 unsigned AllocateId(){assert(next<256);return next++;}
 void AddFunction(std::initializer_list<uint32_t> list){
  auto p=list.begin();auto op=p[0],id=p[2];
  if(op==OpGroupNonUniformBallot){for(unsigned i=0;i<width;++i)
   if(alive[i]&&values[p[4]][i])ballots[id][i/32]|=1u<<(i%32);return;}
  for(unsigned i=0;i<width;++i){if(!alive[i])continue;auto a=values[p[3]][i],b=list.size()>4?values[p[4]][i]:0;
   switch(op){case OpShiftRightLogical:values[id][i]=a>>(b&31);break;
    case OpVectorExtractDynamic:assert(b<4);values[id][i]=ballots[p[3]][b];break;
    case OpNot:values[id][i]=~a;break;case OpBitwiseAnd:values[id][i]=a&b;break;
    case OpAdd:values[id][i]=a+b;break;case OpOr:values[id][i]=a|b;break;
    case OpSelect:values[id][i]=a?b:values[p[5]][i];break;
    case OpLogicalAnd:values[id][i]=a&&b;break;case OpNonZero:values[id][i]=a!=0;break;
    case OpExtInst:assert(p[4]==GlslFindUMsb);a=values[p[5]][i];values[id][i]=a?31-std::countl_zero(a):UINT32_MAX;break;
    case OpBitcast:values[id][i]=a;break;
    case OpGroupNonUniformShuffle:{auto target=values[p[5]][i];assert(target<width&&alive[target]);
     values[id][i]=values[p[4]][target];break;}
    default:assert(false);
   }
  }
 }
};
struct EmitterState{Builder builder;unsigned uint_type=0,int_type=0,bool_type=0,vec4_uint_type=0,glsl_std450=0;Lanes result{};};
uint32_t ConstantU32(EmitterState& s,uint32_t v){auto id=s.builder.AllocateId();s.builder.values[id].fill(v);return id;}
uint32_t EmitValueLoad(EmitterState&,IR::Operand o){return o.id;}
uint32_t binary(EmitterState& s,unsigned op,unsigned a,unsigned b){auto id=s.builder.AllocateId();s.builder.AddFunction({op,0,id,a,b});return id;}
uint32_t EmitAddU32(EmitterState& s,unsigned a,unsigned b){return binary(s,OpAdd,a,b);}
uint32_t EmitAndConstant(EmitterState& s,unsigned a,uint32_t b){return binary(s,OpBitwiseAnd,a,ConstantU32(s,b));}
uint32_t EmitOrU32(EmitterState& s,unsigned a,unsigned b){return binary(s,OpOr,a,b);}
uint32_t EmitLogicalAndBool(EmitterState& s,unsigned a,unsigned b){return binary(s,OpLogicalAnd,a,b);}
uint32_t EmitSelectU32Value(EmitterState& s,unsigned c,unsigned a,unsigned b){auto id=s.builder.AllocateId();s.builder.AddFunction({OpSelect,0,id,c,a,b});return id;}
uint32_t EmitNotEqualZeroBool(EmitterState& s,unsigned a){auto id=s.builder.AllocateId();s.builder.AddFunction({OpNonZero,0,id,a});return id;}
uint32_t EmitSubgroupLocalInvocationId(EmitterState& s){auto id=s.builder.AllocateId();for(unsigned i=0;i<s.builder.width;++i)s.builder.values[id][i]=i;return id;}
uint32_t EmitExecActiveBool(EmitterState& s){auto id=s.builder.AllocateId();for(unsigned i=0;i<s.builder.width;++i)s.builder.values[id][i]=s.builder.exec[i];return id;}
uint32_t EmitLaneIndexActiveBool(EmitterState& s,unsigned target){auto id=s.builder.AllocateId();for(unsigned i=0;i<s.builder.width;++i){auto t=s.builder.values[target][i];s.builder.values[id][i]=t<s.builder.width&&s.builder.exec[t];}return id;}
uint32_t EmitSubgroupLaneActiveBool(EmitterState& s,unsigned target){auto id=s.builder.AllocateId();for(unsigned i=0;i<s.builder.width;++i){auto t=s.builder.values[target][i];s.builder.values[id][i]=t<s.builder.width&&s.builder.alive[t];}return id;}
void EmitStoreU32(EmitterState& s,unsigned,unsigned v){for(unsigned i=0;i<s.builder.width;++i)if(s.builder.exec[i]&&s.builder.alive[i])s.result[i]=s.builder.values[v][i];}
''' + function + r'''
int main(){std::mt19937 rng(9973);
 for(unsigned width:{32u,64u})for(bool backward:{false,true})for(unsigned trial=0;trial<300;++trial){
  EmitterState s;s.builder.width=width;s.result.fill(0x12345678);
  IR::Instruction inst;inst.src[2].imm=trial%4==0?0xffff:trial%4==1?0:17;
  for(unsigned i=0;i<width;++i){s.builder.exec[i]=trial%5==0?true:bool(rng()&1);
   s.builder.alive[i]=trial%7?true:i<width-3;
   s.builder.values[1][i]=rng();s.builder.values[2][i]=trial%3==0?0:trial%3==1?i*4:rng();}
  // Diverged hardware invocations do not execute emitted instructions. The
  // interpreter computes their unused IDs but enforces shuffle targets only
  // for live lanes by giving dead lanes a harmless local source.
  for(unsigned i=0;i<width;++i)if(!s.builder.alive[i])s.builder.exec[i]=false;
  auto data=s.builder.values[1],addresses=s.builder.values[2];
  EmitDsPermuteB32(s,inst,backward);
  for(unsigned i=0;i<width;++i){uint32_t want=0x12345678;
   if(s.builder.exec[i]&&s.builder.alive[i]){
    want=0;unsigned base=i&~31u;
    if(backward){unsigned target=base|(((addresses[i]+inst.src[2].imm)>>2)&31);
     if(s.builder.exec[target]&&s.builder.alive[target])want=data[target];
    }else for(unsigned source=base;source<base+32;++source)
     if(s.builder.exec[source]&&s.builder.alive[source]&&
       (((addresses[source]+inst.src[2].imm)>>2)&31)==(i&31))want=data[source];
   }
   assert(s.result[i]==want);
  }
 }
}
''')

    def test_decode_lower_dispatch_and_capability_paths_are_complete(self):
        memory = (GEN5 / 'MemoryOps.cpp').read_text(encoding='utf-8')
        enum = execution.block((GEN5 / 'ShaderDecoder.h').read_text(encoding='utf-8'), 'enum class Opcode {') + ';'
        table = execution.block(memory, 'constexpr MemoryOpcodeInfo DS_OPS[] =') + ';'
        counts = execution.block(memory, 'uint32_t DsSourceCount(')
        writes = execution.block(memory, 'bool IsDsWriteOpcode(')
        atomics = execution.block(memory, 'bool IsDsAtomicOpcode(')
        self.execute('#include <cstdint>\n#include <cassert>\n#include <initializer_list>\n' + enum + r'''
struct MemoryOpcodeInfo{uint32_t opcode;Opcode decoded;uint32_t data_dwords,data_bits;bool data_signed=false,typed=false,formatted=false;};
''' + table + writes + atomics + counts + r'''
int main(){unsigned n=0;for(auto row:DS_OPS){if(row.opcode==0xb2){assert(row.decoded==Opcode::DsPermuteB32);++n;}
 if(row.opcode==0xb3){assert(row.decoded==Opcode::DsBpermuteB32);++n;}}
 assert(n==2&&DsSourceCount(Opcode::DsPermuteB32)==2&&DsSourceCount(Opcode::DsBpermuteB32)==2);
 assert(DsSourceCount(Opcode::DsMinF32)==3&&DsSourceCount(Opcode::DsMaxF32)==3);
 for(auto op:{Opcode::DsWrite2B32,Opcode::DsWrite2St64B32,Opcode::DsWrite2B64,Opcode::DsWrite2St64B64})
  assert(DsSourceCount(op)==3);
}
''')
        self.assertIn('inst.opcode == Opcode::DsBpermuteB32', execution.block(memory, 'bool DecodeDs('))
        lower = (GEN5 / 'shaderIR/ShaderIRMemory.cpp').read_text(encoding='utf-8')
        for name in ['DsPermuteB32', 'DsBpermuteB32']:
            for file in ['ShaderDecoder.cpp', 'shaderIR/ShaderIRLog.cpp',
                         'spirvEmitter/spirvEmitterControlFlow.cpp', 'SpirvEmitter.cpp',
                         'spirvEmitter/spirvEmitterAnalysis.cpp']:
                self.assertIn('Opcode::' + name, (GEN5 / file).read_text(encoding='utf-8'))
            self.assertIn('case Decoder::Opcode::' + name + ':', lower)
        lower_fn = execution.block(lower, 'bool LowerDsPermuteB32(')
        self.assertIn('decoded.src1, inst.src[0]', lower_fn)
        self.assertIn('decoded.src0, inst.src[1]', lower_fn)
        self.assertIn('decoded.offset & 0xffffu', lower_fn)


if __name__ == '__main__':
    unittest.main()

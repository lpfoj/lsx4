"""Execute production Gen5 pair-comparison SPIR-V emission on boundary values."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
GEN5 = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'


class Ps5IntegerPairCompare(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_emitted_word_pairs_match_signed_and_unsigned_64_bit_order(self):
        source = (GEN5 / 'spirvEmitter/spirvEmitterAluOps.cpp').read_text(encoding='utf-8')
        function = execution.block(source, 'void EmitComparePair64(')
        self.execute(r'''
#include <array>
#include <bit>
#include <cassert>
#include <cstdint>
#include <initializer_list>
#include <random>
enum {OpIEqual,OpLogicalAnd,OpLogicalOr,OpBitwiseXor,OpULessThan,
 OpULessThanEqual,OpUGreaterThan,OpUGreaterThanEqual};
namespace IR {struct Instruction {std::array<unsigned,2> src{1,3};unsigned dst=0;};}
struct Builder {
 std::array<uint32_t,128> values{};unsigned next=8;
 unsigned AllocateId(){assert(next<128);return next++;}
 void AddFunction(std::initializer_list<uint32_t> list){
  assert(list.size()==5);auto p=list.begin();auto op=p[0],id=p[2],a=values[p[3]],b=values[p[4]];
  switch(op){case OpIEqual:values[id]=a==b;break;
   case OpLogicalAnd:values[id]=a&&b;break;case OpLogicalOr:values[id]=a||b;break;
   case OpBitwiseXor:values[id]=a^b;break;case OpULessThan:values[id]=a<b;break;
   case OpULessThanEqual:values[id]=a<=b;break;case OpUGreaterThan:values[id]=a>b;break;
   case OpUGreaterThanEqual:values[id]=a>=b;break;default:assert(false);}
 }
};
struct EmitterState {Builder builder;unsigned bool_type=0,uint_type=0;bool result=false;};
uint32_t ConstantU32(EmitterState& s,uint32_t value){auto id=s.builder.AllocateId();s.builder.values[id]=value;return id;}
uint32_t EmitSequentialValueLoad(EmitterState&,unsigned source,unsigned offset){return source+offset;}
void EmitCompareResult(EmitterState& s,unsigned,uint32_t id){s.result=s.builder.values[id]!=0;}
''' + function + r'''
int main(){
 auto check=[](uint64_t a,uint64_t b){
  for(bool sign:{false,true})for(unsigned relation=0;relation<5;++relation){
   EmitterState state;IR::Instruction inst;
   state.builder.values[1]=uint32_t(a);state.builder.values[2]=uint32_t(a>>32);
   state.builder.values[3]=uint32_t(b);state.builder.values[4]=uint32_t(b>>32);
   EmitComparePair64(state,inst,sign,relation);
   const auto sa=std::bit_cast<int64_t>(a),sb=std::bit_cast<int64_t>(b);
   bool want=relation==0?a==b:sign?
    (relation==1?sa<sb:relation==2?sa<=sb:relation==3?sa>sb:sa>=sb):
    (relation==1?a<b:relation==2?a<=b:relation==3?a>b:a>=b);
   assert(state.result==want);
  }
 };
 std::array<uint64_t,9> edges{0,1,0xffffffff,0x100000000ULL,0x7fffffff00000000ULL,
  0x7fffffffffffffffULL,0x8000000000000000ULL,0x80000000ffffffffULL,UINT64_MAX};
 for(auto a:edges)for(auto b:edges)check(a,b);
 std::mt19937_64 rng(314159);for(unsigned i=0;i<2000;++i){auto a=rng(),b=rng();check(a,b);check(a,a);}
}
''')
        self.assertNotIn('int64_type', function)

    def test_production_decode_table_and_modifier_rejection(self):
        source = (GEN5 / 'VectorAluOps.cpp').read_text(encoding='utf-8')
        enum = execution.block((GEN5 / 'ShaderDecoder.h').read_text(encoding='utf-8'), 'enum class Opcode {') + ';'
        table = execution.block(source, 'constexpr OpcodeMap VOPC_OPS[] =') + ';'
        supports = execution.block(source, 'bool SupportsVopcSdwa(')
        compare_exec = execution.block(source, 'bool IsVopcCompareExec(Opcode opcode) {')
        ops = [('LtU64', 0xe1), ('EqU64', 0xe2), ('LeU64', 0xe3), ('GtU64', 0xe4),
               ('GeU64', 0xe6), ('LtI64', 0xa1), ('EqI64', 0xa2), ('LeI64', 0xa3), ('NeI64', 0xa5)]
        ops += [('FI64', 0xa0), ('TI64', 0xa7), ('FU64', 0xe0), ('TU64', 0xe7),
                ('xFI64', 0xb0), ('xLtI64', 0xb1), ('xEqI64', 0xb2), ('xLeI64', 0xb3),
                ('xNeI64', 0xb5), ('xTI64', 0xb7), ('xFU64', 0xf0), ('xLtU64', 0xf1),
                ('xEqU64', 0xf2), ('xLeU64', 0xf3), ('xGtU64', 0xf4), ('xNeU64', 0xf5),
                ('xGeU64', 0xf6), ('xTU64', 0xf7)]
        self.execute('#include <cstdint>\n#include <cassert>\n' + enum + '\n'
                     'struct OpcodeMap {uint32_t opcode;Opcode ir;};\n' + table + '\n' + supports + '\n' + compare_exec + '\n'
                     'int main(){\n' + '\n'.join(
                         f'unsigned n{i}=0;for(auto r:VOPC_OPS)if(r.opcode=={value})'
                         f'{{assert(r.ir==Opcode::VCmp{name});++n{i};}}assert(n{i}==1);'
                         f'assert(!SupportsVopcSdwa(Opcode::VCmp{name}));'
                         f'assert(IsVopcCompareExec(Opcode::VCmp{name})=={str(name.startswith("x")).lower()});'
                         for i, (name, value) in enumerate(ops))
                     + '\nassert(SupportsVopcSdwa(Opcode::VCmpLtU32));}\n')
        self.assertIn('!SupportsVopcSdwa(inst.opcode)', execution.block(source, 'bool DecodeVopcDpp('))
        mappings = (GEN5 / 'shaderIR/ShaderIROpcodes.cpp').read_text(encoding='utf-8')
        analysis = (GEN5 / 'spirvEmitter/spirvEmitterAnalysis.cpp').read_text(encoding='utf-8')
        dispatch = (GEN5 / 'spirvEmitter/spirvEmitterControlFlow.cpp').read_text(encoding='utf-8')
        for name, _ in ops:
            plain = name.removeprefix('x')
            ir = ('CompareFalse' if plain.startswith('F') else 'CompareTrue' if plain.startswith('T')
                  else 'CompareEqU64' if plain == 'EqI64' else 'CompareNeU64' if plain in {'NeI64', 'NeU64'}
                  else 'Compare' + plain)
            self.assertIn(f'{{Decoder::Opcode::VCmp{name}, Opcode::{ir}}}', mappings)
            if ir not in {'CompareFalse', 'CompareTrue'}:
                self.assertIn(f'inst.op == IR::Opcode::{ir}', analysis)
            self.assertIn(f'case IR::Opcode::{ir}:', dispatch)

    def test_signed_literals_extend_only_in_signed_pair_comparisons(self):
        source = (GEN5 / 'shaderIR/ShaderIR.cpp').read_text(encoding='utf-8')
        function = execution.block(source, 'void ApplySignedCompareLiteralExtension(')
        enum = execution.block((GEN5 / 'ShaderDecoder.h').read_text(encoding='utf-8'), 'enum class Opcode {') + ';'
        self.execute('#include <array>\n#include <cstdint>\n#include <cassert>\nnamespace Decoder {\n' + enum + r'''
enum class OperandKind{LiteralConstant,IntegerInlineConstant,Register};
struct Operand{OperandKind kind=OperandKind::LiteralConstant;};
struct Instruction{Opcode opcode;std::array<Operand,2> sources;};
}
struct Operand{uint32_t imm=0;bool sext_64=false;};
const Decoder::Operand& DecodedSourceAt(const Decoder::Instruction& inst,unsigned n){return inst.sources[n];}
''' + function + r'''
int main(){
 for(auto op:{Decoder::Opcode::VCmpLtI64,Decoder::Opcode::VCmpEqI64,Decoder::Opcode::VCmpLeI64,
  Decoder::Opcode::VCmpNeI64,Decoder::Opcode::VCmpxLtI64,Decoder::Opcode::VCmpxEqI64,
  Decoder::Opcode::VCmpxLeI64,Decoder::Opcode::VCmpxNeI64}){
  Decoder::Instruction inst{op};Operand out{0xffffffff,false};
  ApplySignedCompareLiteralExtension(inst,0,out);assert(out.sext_64);
  out={0x80000000,false};ApplySignedCompareLiteralExtension(inst,1,out);assert(out.sext_64);
  out={0x7fffffff,true};ApplySignedCompareLiteralExtension(inst,1,out);assert(!out.sext_64);
  inst.sources[0].kind=Decoder::OperandKind::IntegerInlineConstant;
  out={0xffffffff,true};ApplySignedCompareLiteralExtension(inst,0,out);assert(out.sext_64);
 }
 for(auto op:{Decoder::Opcode::VCmpLtU64,Decoder::Opcode::VCmpxEqU64,Decoder::Opcode::VCmpLtI32}){
  Decoder::Instruction inst{op};Operand out{0xffffffff,false};
  ApplySignedCompareLiteralExtension(inst,0,out);assert(!out.sext_64);
 }
}
''')
        self.assertIn('ApplySignedCompareLiteralExtension(decoded, src_index, inst.src[i]);',
                      execution.block(source, 'bool LowerImplemented(const Decoder::Instruction& decoded, BasicBlock& block, std::string* error) {'))
        mask = execution.block((GEN5 / 'spirvEmitter/spirvEmitterAluOps.cpp').read_text(encoding='utf-8'),
                               'void EmitLaneMaskPairFromBool(')
        self.assertIn('value_bool, EmitExecActiveBool(state)', mask)
        self.assertIn('state.wave_size != 32u || part == 0u', mask)


if __name__ == '__main__':
    unittest.main()

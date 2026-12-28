"""Execute production VPERMD admission, semantics and ARM64 table-index emission."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'src/executor/dynamic_translation/retiring_execution_core.cpp'
POLICY = ROOT / 'src/executor/dynamic_translation/vector_lowering_policy.cpp'

PREAMBLE = r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <optional>
#include <random>
enum X86Mnemonic {X86_MNEMONIC_VPERMILPS,X86_MNEMONIC_VPERMILPD,
 X86_MNEMONIC_VPERMPS,X86_MNEMONIC_VPERMD};
enum {X86_OPERAND_TYPE_REGISTER=1,X86_OPERAND_TYPE_MEMORY=2,X86_OPERAND_TYPE_IMMEDIATE=3,
 X86_REGISTER_XMM0=16,X86_REGISTER_XMM15=31,X86_REGISTER_YMM0=32,X86_REGISTER_YMM15=47,
 X86_INSTRUCTION_ENCODING_VEX=1,X86_INSTRUCTION_ENCODING_EVEX=2};
using LsxRegisterCode=uint16_t;
struct LsxOperandRecord {
 unsigned type=1,size=256;struct {LsxRegisterCode value=32;}reg;
 struct {struct {uint64_t u=0;}value;}imm;
};
struct LsxDecodedOp {
 unsigned mnemonic=X86_MNEMONIC_VPERMD,operand_count=3;
 struct {unsigned encoding=X86_INSTRUCTION_ENCODING_VEX;}decoded;
 std::array<LsxOperandRecord,3>operands{};
};
enum class LaneControlSource:uint8_t {Immediate,VectorValue};
struct LanePermutationPlan {
 uint8_t source_operand=0,control_operand=0,immediate=0,element_bytes=0;
 uint32_t vector_bytes=0;LaneControlSource control_source=LaneControlSource::Immediate;
 bool full_vector=false;
};
'''


class Ps5VpermdExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_production_admission_ps5_only_and_malformed_forms(self):
        policy = POLICY.read_text(encoding='utf-8')
        core = CORE.read_text(encoding='utf-8')
        functions = (execution.block(policy, 'bool IsVectorRegister(') +
                     execution.block(policy, 'std::optional<LanePermutationPlan> PlanLanePermutation(') +
                     execution.block(core, 'bool IsPermilMnemonic('))
        for ps5 in (False, True):
            self.execute(('#define LSX4_PS5_DESKTOP_PATH 1\n' if ps5 else '') +
                         PREAMBLE + functions + r'''
int main(){
 LsxDecodedOp ir;
 ir.operands[0].reg.value=35;ir.operands[1].reg.value=33;ir.operands[2].reg.value=35;
#if defined(LSX4_PS5_DESKTOP_PATH)
 assert(IsPermilMnemonic(X86_MNEMONIC_VPERMD));
 for(unsigned destination=32;destination<48;++destination)
 for(unsigned control=32;control<48;++control)
 for(bool memory:{false,true}){
  ir.operands[0].reg.value=destination;ir.operands[1].reg.value=control;
  ir.operands[2].type=memory?2:1;auto plan=PlanLanePermutation(ir);
  assert(plan&&plan->full_vector&&plan->vector_bytes==32&&plan->element_bytes==4);
  assert(plan->source_operand==2&&plan->control_operand==1&&
         plan->control_source==LaneControlSource::VectorValue);
 }
 ir.operands[2].type=1;
 auto reject=[&](LsxDecodedOp bad){assert(!PlanLanePermutation(bad));};
 auto bad=ir;bad.operand_count=2;reject(bad);bad=ir;bad.operand_count=4;reject(bad);
 bad=ir;bad.decoded.encoding=0;reject(bad);
 bad=ir;bad.decoded.encoding=X86_INSTRUCTION_ENCODING_EVEX;reject(bad);
 for(unsigned i=0;i<3;++i){
  bad=ir;bad.operands[i].size=128;reject(bad);
  bad=ir;bad.operands[i].reg.value=16;reject(bad);
  bad=ir;bad.operands[i].reg.value=48;reject(bad);
  bad=ir;bad.operands[i].type=3;reject(bad);
 }
 bad=ir;bad.operands[0].type=2;reject(bad);
 bad=ir;bad.operands[1].type=2;reject(bad);
#else
 assert(!IsPermilMnemonic(X86_MNEMONIC_VPERMD));assert(!PlanLanePermutation(ir));
 ir.operands[2].type=2;assert(!PlanLanePermutation(ir));
#endif
 // Existing VPERMPS and lane-local routes remain admitted in both builds.
 ir.mnemonic=X86_MNEMONIC_VPERMPS;assert(PlanLanePermutation(ir));
 ir.operands[2].type=1;ir.mnemonic=X86_MNEMONIC_VPERMILPS;
 assert(PlanLanePermutation(ir));assert(IsPermilMnemonic(X86_MNEMONIC_VPERMILPS));
 ir.mnemonic=X86_MNEMONIC_VPERMILPD;assert(PlanLanePermutation(ir));
}
''')

    def test_semantic_and_native_byte_permutation_match_with_aliases(self):
        core = CORE.read_text(encoding='utf-8')
        lanes = (ROOT / 'src/executor/dynamic_translation/packed_lane_ops.cpp').read_text(encoding='utf-8')
        semantic = '\n'.join((
            execution.block(core, 'struct LanePermutationRequest {') + ';',
            'constexpr size_t kSemanticVectorBytes=32;',
            execution.block(core, 'template <typename... Pointers>'),
            execution.block(core, 'struct SemanticVectorImage {') + ';',
            execution.block(core, 'void CopyVectorSlice('),
            'namespace VectorSemantic {' + execution.block(lanes, 'std::uint64_t ReadUnsignedLane(') + '}',
            execution.block(core, 'void ApplyLanePermutation(const LanePermutationRequest& request) {')))
        native = execution.block(core, 'const auto emit_full_permute =') + ';'
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n' + PREAMBLE + semantic + r'''
struct Lane {unsigned reg,index;};
struct VReg4S {unsigned reg;Lane operator[](unsigned i)const{return{reg,i};}};
struct VReg16B {unsigned reg;};
struct VectorReg {VReg4S s4;VReg16B b16;};
struct Code {
 uint32_t w10=0,w11=0,w12=0;uint64_t flags=0xabcdef;
 std::array<std::array<uint8_t,16>,8>q{};
 VectorReg v0{{0},{0}},v4{{4},{4}};
 void mov(uint32_t&d,uint32_t v){d=v;}
 void umov(uint32_t&d,Lane l){memcpy(&d,q[l.reg].data()+l.index*4,4);}
 void and_(uint32_t&d,uint32_t a,uint32_t b){d=a&b;}
 void lsl(uint32_t&d,uint32_t a,unsigned shift){d=a<<shift;}
 void mul(uint32_t&d,uint32_t a,uint32_t b){d=a*b;}
 void add(uint32_t&d,uint32_t a,uint32_t b){d=a+b;}
 void ins(Lane l,uint32_t v){memcpy(q[l.reg].data()+l.index*4,&v,4);}
 void tbl(VReg16B d,VReg16B a,unsigned count,VReg16B indices){
  auto result=q[d.reg];auto table=q;auto ix=q[indices.reg];
  for(unsigned i=0;i<16;++i){unsigned j=ix[i];result[i]=j<count*16?table[a.reg+j/16][j%16]:0;}
  q[d.reg]=result;
 }
};
int main(){
 std::mt19937 rng(21564);
 for(unsigned trial=0;trial<1024;++trial){
  std::array<uint32_t,8>payload{},indices{},expected{},result{};
  for(unsigned i=0;i<8;++i){payload[i]=rng();indices[i]=trial<8?(7-i)+(trial<<3):rng();}
  for(unsigned i=0;i<8;++i)expected[i]=payload[indices[i]&7];
  Code instance;auto*code=&instance;
  memcpy(code->q[0].data(),payload.data(),16);memcpy(code->q[1].data(),payload.data()+4,16);
  memcpy(code->q[2].data(),indices.data(),16);memcpy(code->q[3].data(),indices.data()+4,16);
''' + native + r'''
  emit_full_permute(VReg4S{2},VReg16B{6});emit_full_permute(VReg4S{3},VReg16B{7});
  memcpy(result.data(),code->q[6].data(),16);memcpy(result.data()+4,code->q[7].data(),16);
  assert(result==expected&&code->flags==0xabcdef);
  for(unsigned alias=0;alias<3;++alias){
   auto src=payload,selector=indices;result.fill(0);
   void*dst=alias==1?static_cast<void*>(src.data()):alias==2?static_cast<void*>(selector.data()):result.data();
   ApplyLanePermutation({dst,src.data(),selector.data(),32,4,0,false,true});
   memcpy(result.data(),dst,32);assert(result==expected);
  }
 }
}
''')


if __name__ == '__main__':
    unittest.main()

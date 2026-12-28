"""Execute production PS5 admission and ARM64 TBL emission for all imm8 controls."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'src/executor/dynamic_translation/retiring_execution_core.cpp'

class QwordPermuteNative(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_ps5_only_admission_and_invalid_forms(self):
        gate = execution.block(CORE.read_text(), 'const auto is_native_qword_permute =') + ';'
        for ps5 in (False, True):
            self.execute(('#define LSX4_PS5_DESKTOP_PATH 1\n' if ps5 else '') + r'''
#include <array>
#include <cassert>
#include <cstdint>
enum X86Mnemonic {X86_MNEMONIC_VPERMPD, X86_MNEMONIC_VPERMQ, Other};
enum {X86_INSTRUCTION_ENCODING_VEX=1, X86_INSTRUCTION_ENCODING_EVEX=2,
      X86_OPERAND_TYPE_REGISTER=1, X86_OPERAND_TYPE_MEMORY=2, X86_OPERAND_TYPE_IMMEDIATE=3};
struct Operand {unsigned type=1,size=256,reg=0;};
struct LsxDecodedOp {bool can_execute_vector=true;unsigned operand_count=3,mnemonic=0;
 struct {unsigned encoding=1;} decoded;std::array<Operand,3> operands{{{}, {}, {3,8,0}}};};
bool IsXmmOperand(const Operand& v){return v.type==1&&v.reg<16;}
int main(){
''' + gate + r'''
 LsxDecodedOp ir;
 for(unsigned mnemonic:{unsigned(X86_MNEMONIC_VPERMPD),unsigned(X86_MNEMONIC_VPERMQ)})
 for(unsigned dst=0;dst<16;++dst)for(unsigned src=0;src<16;++src)
 for(bool memory:{false,true}) {
  ir.mnemonic=mnemonic;ir.operands[0].reg=dst;ir.operands[1].reg=src;
  ir.operands[1].type=memory?2:1;
#ifdef LSX4_PS5_DESKTOP_PATH
  assert(is_native_qword_permute(ir));
#else
  assert(!is_native_qword_permute(ir));
#endif
 }
 auto reject=[&](LsxDecodedOp bad){assert(!is_native_qword_permute(bad));};
 auto bad=ir;bad.can_execute_vector=false;reject(bad);
 bad=ir;bad.operand_count=2;reject(bad);bad=ir;bad.operand_count=4;reject(bad);
 bad=ir;bad.mnemonic=Other;reject(bad);
 bad=ir;bad.decoded.encoding=X86_INSTRUCTION_ENCODING_EVEX;reject(bad);
 bad=ir;bad.operands[0].size=128;reject(bad);bad=ir;bad.operands[1].size=128;reject(bad);
 bad=ir;bad.operands[0].type=2;reject(bad);bad=ir;bad.operands[0].reg=16;reject(bad);
 bad=ir;bad.operands[1].type=1;bad.operands[1].reg=16;reject(bad);
 bad=ir;bad.operands[1].type=3;reject(bad);bad=ir;bad.operands[2].type=1;reject(bad);
}
''')

    def test_all_256_bit_exact_permutations_and_alias_publication(self):
        emitter = execution.block(CORE.read_text(), 'const auto emit_qword_permute_half =') + ';'
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <random>
struct BReg {unsigned reg;};
struct Lane {unsigned reg,index;};
struct DReg {unsigned reg;Lane operator[](unsigned i)const{return {reg,i};}};
struct VReg {BReg b16;DReg d2;};
struct Code {
 uint64_t x10=0,flags=0xabcdef;
 std::array<std::array<uint8_t,16>,6> q{};
 VReg v0{{0},{0}},v2{{2},{2}},v4{{4},{4}},v5{{5},{5}};
 void mov(uint64_t& dst,uint64_t value){dst=value;}
 void ins(Lane dst,uint64_t value){memcpy(q[dst.reg].data()+dst.index*8,&value,8);}
 void tbl(BReg dst,BReg src,unsigned count,BReg indices){
  const auto before=q;
  for(unsigned byte=0;byte<16;++byte){unsigned index=before[indices.reg][byte];
   q[dst.reg][byte]=index<count*16?before[src.reg+index/16][index%16]:0;}
 }
};
int main(){
 std::mt19937_64 rng(28997);
 for(unsigned trial=0;trial<32;++trial)for(unsigned control=0;control<256;++control){
  std::array<uint64_t,4> source{},expected{},got{};
  for(auto& word:source)word=rng(); // Includes arbitrary NaN/sign/payload bits.
  for(unsigned lane=0;lane<4;++lane)expected[lane]=source[(control>>(lane*2))&3];
  Code instance;auto* code=&instance;
  memcpy(code->q[0].data(),source.data(),16);memcpy(code->q[1].data(),source.data()+2,16);
''' + emitter + r'''
  emit_qword_permute_half(0,code->v4.b16);emit_qword_permute_half(1,code->v5.b16);
  memcpy(got.data(),code->q[4].data(),16);memcpy(got.data()+2,code->q[5].data(),16);
  assert(got==expected&&code->flags==0xabcdef);
  // Register publication may alias the source only after both halves exist.
  memcpy(code->q[0].data(),code->q[4].data(),16);memcpy(code->q[1].data(),code->q[5].data(),16);
  memcpy(got.data(),code->q[0].data(),16);memcpy(got.data()+2,code->q[1].data(),16);
  assert(got==expected);
 }
}
''')

if __name__ == '__main__':
    unittest.main()

"""A128-bit specialized emitter must not steal the existing256-bit AVX route."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class IdctWidth(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_production_specialization_widths(self):
        s=(ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text()
        matcher=execution.block(s,'const auto matches_native_operands =')+';'
        classifier=execution.block(s,'const auto is_native_theora_idct_simd =')+';'
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH1
#include <array>
#include <cassert>
#include <cstdint>
#include <cstddef>
#include <initializer_list>
enum X86Mnemonic{X86_MNEMONIC_VPMOVSXWD,X86_MNEMONIC_VPSRLD,X86_MNEMONIC_VPBLENDW,X86_MNEMONIC_VPACKUSDW,X86_MNEMONIC_VINSERTF128,X86_MNEMONIC_VPMINSD,X86_MNEMONIC_VPMAXSD,Other};
enum{X86_OPERAND_TYPE_MEMORY=2,X86_OPERAND_TYPE_IMMEDIATE=3};
struct Op{unsigned type=1,size=128;};struct LsxDecodedOp{unsigned mnemonic=0,operand_count=0;std::array<Op,4>operands;};
bool IsXmmOperand(const Op&o){return o.type==1;}
enum class NativeOperandForm:std::uint8_t{Vector,VectorOrMemory,Immediate};
int main(){
''' .replace('LSX4_PS5_DESKTOP_PATH1','LSX4_PS5_DESKTOP_PATH 1')+matcher+classifier+r'''
for(auto kind:{X86_MNEMONIC_VPSRLD,X86_MNEMONIC_VPBLENDW,X86_MNEMONIC_VPACKUSDW}){
 LsxDecodedOp ir;ir.mnemonic=kind;ir.operand_count=kind==X86_MNEMONIC_VPBLENDW?4:3;
 if(kind!=X86_MNEMONIC_VPACKUSDW)ir.operands[ir.operand_count-1].type=3;
 assert(is_native_theora_idct_simd(ir));
 ir.operands[0].size=256;ir.operands[1].size=256;
 if(kind!=X86_MNEMONIC_VPSRLD)ir.operands[2].size=256;
 assert(!is_native_theora_idct_simd(ir));
}
LsxDecodedOp insert;insert.mnemonic=X86_MNEMONIC_VINSERTF128;insert.operand_count=4;
insert.operands[0].size=insert.operands[1].size=256;insert.operands[3].type=3;
assert(is_native_theora_idct_simd(insert));insert.operands[2].size=256;assert(!is_native_theora_idct_simd(insert));
LsxDecodedOp empty;empty.mnemonic=X86_MNEMONIC_VPSRLD;assert(!is_native_theora_idct_simd(empty));
}
''')
if __name__=='__main__':unittest.main()

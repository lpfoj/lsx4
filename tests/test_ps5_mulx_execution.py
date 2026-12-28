"""Execute production MULX admission, semantics and ARM64 lowering with register doubles."""
from pathlib import Path
import random
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'src/executor/dynamic_translation/retiring_execution_core.cpp'

PREAMBLE = r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <stdexcept>
enum {X86_OPERAND_TYPE_REGISTER=1,X86_OPERAND_TYPE_MEMORY=2,X86_OPERAND_TYPE_IMMEDIATE=3};
enum class LsxGpr {Rdx=2};
struct LsxOperandRecord {int type=1;unsigned size=64;unsigned reg=0;};
struct LsxDecodedOp {unsigned operand_count=3;int decoded=0;std::array<LsxOperandRecord,3> operands;};
struct LsxMachineImage {std::array<uint64_t,16> gpr{};uint64_t rflags=0xa55a, memory=0;bool fault=false;};
bool IsDwordOrQword(unsigned width){return width==32||width==64;}
bool TryGetRegisterStateOffset(const LsxOperandRecord&o,size_t&out){out=o.reg;return o.type==1&&o.reg<16;}
bool CanUseStateLaneOrMemory(const LsxOperandRecord&o){size_t off;return o.type==2||TryGetRegisterStateOffset(o,off);}
uint64_t ReadGuestGpr64(LsxMachineImage&s,LsxGpr){return s.gpr[2];}
uint64_t LoadOperandValue(LsxMachineImage&s,int,const LsxOperandRecord&o,bool){
 if(s.fault&&o.type==2)throw std::runtime_error("source fault");
 auto v=o.type==2?s.memory:s.gpr[o.reg];return o.size==32?uint32_t(v):v;
}
void StoreOperandValue(LsxMachineImage&s,int,const LsxOperandRecord&o,uint64_t v,bool){s.gpr[o.reg]=o.size==32?uint32_t(v):v;}
struct Product {uint64_t lower_half,upper_half;};
uint64_t highProduct(uint64_t a,uint64_t b){
 uint64_t a0=uint32_t(a),a1=a>>32,b0=uint32_t(b),b1=b>>32;
 auto t=a0*b0;auto w0=uint32_t(t);auto c=t>>32;
 t=a1*b0+c;auto w1=uint32_t(t);auto w2=t>>32;
 t=a0*b1+w1;return a1*b1+w2+(t>>32);
}
Product FormAccumulatorProduct(uint64_t a,uint64_t b,unsigned width,bool sign){
 assert(!sign);if(width==32){auto p=uint64_t(uint32_t(a))*uint32_t(b);return{uint32_t(p),p>>32};}
 return{a*b,highProduct(a,b)};
}
struct Reg {unsigned i;bool word=false;};
struct Code {
 std::array<uint64_t,32> value{};
 Reg x10{10},x11{11},x12{12},x13{13},w10{10,true},w12{12,true};
 uint64_t get(Reg r){return r.word?uint32_t(value[r.i]):value[r.i];}
 void set(Reg r,uint64_t v){value[r.i]=r.word?uint32_t(v):v;}
 void mov(Reg d,Reg s){set(d,get(s));}
 void mul(Reg d,Reg a,Reg b){set(d,get(a)*get(b));}
 void umulh(Reg d,Reg a,Reg b){set(d,highProduct(get(a),get(b)));}
 void lsr(Reg d,Reg a,unsigned shift){set(d,get(a)>>shift);}
};
constexpr unsigned kStateRdxOffset=2;
'''


class Ps5MulxExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_native_and_semantic_widths_aliases_flags_and_source_faults(self):
        core = CORE.read_text(encoding='utf-8')
        admission = execution.block(core, 'bool CanExecuteMulxInstruction(const LsxDecodedOp& ir) {')
        semantic = execution.block(core, 'void ExecuteMulxInstruction(LsxMachineImage& state, const LsxDecodedOp& ir) {')
        native = execution.block(core, 'case X86_MNEMONIC_MULX: {')
        native = native[native.index('{')+1:-1].replace('break;', '')
        rng = random.Random(21564)
        pairs = [(0,0),(1,1),(2**64-1,2**64-1),(2**63,2),(2**64-1,0),
                 (0xaaaaaaaaaaaaaaab,0x1f)]
        pairs += [(rng.getrandbits(64),rng.getrandbits(64)) for _ in range(128)]
        rows = []
        for width in (32,64):
            mask = (1 << width)-1
            for a,b in pairs:
                p = (a&mask)*(b&mask)
                rows.append(f'{{{a}ULL,{b}ULL,{p&mask}ULL,{p>>width}ULL,{width}}}')
        harness = r'''
void nativeMulx(LsxMachineImage&state,const LsxDecodedOp&ir){
 Code instance;auto*code=&instance;bool emitted=false;
 auto emit_read_operand=[&](const LsxDecodedOp&,const LsxOperandRecord&o,Reg d){code->set(d,LoadOperandValue(state,0,o,false));return true;};
 auto load_machine_word=[&](Reg d,unsigned index){code->set(d,state.gpr[index]);};
 auto emit_write_operand=[&](const LsxDecodedOp&,const LsxOperandRecord&o,Reg r){StoreOperandValue(state,0,o,code->get(r),true);return true;};
''' + native + r'''
 assert(emitted);
}
struct Fixture {uint64_t a,b,lo,hi;unsigned width;};
int main(){
 const Fixture fixtures[] = {''' + ','.join(rows) + r'''};
 for(auto f:fixtures)for(unsigned high:{0u,2u,6u})for(unsigned low:{1u,2u,6u})for(bool memory:{false,true}){
  LsxMachineImage a;a.gpr.fill(0xfedcba9876543210ULL);a.gpr[2]=f.a;a.gpr[8]=f.b;a.memory=f.b;
  LsxDecodedOp ir;ir.operands={LsxOperandRecord{1,f.width,high},{1,f.width,low},{memory?2:1,f.width,8}};
  assert(CanExecuteMulxInstruction(ir));auto b=a;
  ExecuteMulxInstruction(a,ir);nativeMulx(b,ir);
  assert(a.gpr==b.gpr&&a.rflags==0xa55a&&b.rflags==0xa55a);
  assert(a.gpr[high]==f.hi);
  if(high!=low)assert(a.gpr[low]==f.lo);
  if(high!=2&&low!=2)assert(a.gpr[2]==f.a);
 }
 // All explicit sources may alias either destination or the implicit RDX.
 for(unsigned src:{0u,1u,2u,6u})for(unsigned width:{32u,64u}){
  LsxMachineImage a;a.gpr.fill(UINT64_MAX);LsxDecodedOp ir;
  ir.operands={LsxOperandRecord{1,width,src},{1,width,2},{1,width,src}};auto b=a;
  ExecuteMulxInstruction(a,ir);nativeMulx(b,ir);
  assert(a.gpr==b.gpr&&a.gpr[src]==(width==32?0xfffffffeULL:0xfffffffffffffffeULL));
 }
 LsxDecodedOp ir;ir.operands={LsxOperandRecord{1,64,6},{1,64,6},{2,64,0}};
 LsxMachineImage a;a.fault=true;a.gpr.fill(123);auto b=a;
 for(bool native:{false,true}){bool threw=false;auto s=a;
  try{if(native)nativeMulx(s,ir);else ExecuteMulxInstruction(s,ir);}catch(...){threw=true;}
  assert(threw&&s.gpr==b.gpr&&s.rflags==b.rflags);
 }
 ir.operand_count=2;assert(!CanExecuteMulxInstruction(ir));ir.operand_count=3;
 ir.operands[0].size=16;assert(!CanExecuteMulxInstruction(ir));ir.operands[0].size=64;
 ir.operands[1].size=32;assert(!CanExecuteMulxInstruction(ir));ir.operands[1].size=64;
 ir.operands[0].type=2;assert(!CanExecuteMulxInstruction(ir));ir.operands[0].type=1;
 ir.operands[2].type=3;assert(!CanExecuteMulxInstruction(ir));
}
'''
        self.execute(PREAMBLE + admission + semantic + harness)

    def test_all_new_routes_are_ps5_only(self):
        core = CORE.read_text(encoding='utf-8')
        for marker in ('case X86_MNEMONIC_MULX:',
                       'bool CanExecuteMulxInstruction(', 'void ExecuteMulxInstruction('):
            offset = 0
            while (offset := core.find(marker, offset)) >= 0:
                self.assertGreater(core.rfind('#if defined(LSX4_PS5_DESKTOP_PATH)',0,offset),
                                   core.rfind('#endif',0,offset))
                offset += len(marker)


if __name__ == '__main__':
    unittest.main()

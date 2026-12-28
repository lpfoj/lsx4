"""Execute actual PS5 per-dword shift admission and NEON-emission sequence."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
CORE=Path(__file__).resolve().parents[1]/'src/executor/dynamic_translation/retiring_execution_core.cpp'
class VariableShiftNative(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_register_only_ps5_vex_gate(self):
        gate=execution.block(CORE.read_text(),'const auto is_native_ps5_variable_shift =')+';'
        for ps5 in (False,True):
            self.execute(('#define LSX4_PS5_DESKTOP_PATH 1\n' if ps5 else '')+r'''
#include <array>
#include <cassert>
#include <cstdint>
enum X86Mnemonic{X86_MNEMONIC_VPSLLVD,X86_MNEMONIC_VPSRLVD,X86_MNEMONIC_VPSRAVD,Other};
enum{X86_INSTRUCTION_ENCODING_VEX=1};
struct Operand{unsigned type=1,size=128,reg=0;};
struct LsxDecodedOp{bool can_execute_vector=true;unsigned operand_count=3,mnemonic=0;
 struct{unsigned encoding=1;}decoded;std::array<Operand,4>operands;};
bool IsXmmOperand(const Operand&o){return o.type==1&&o.reg<16;}
int main(){
'''+('#if defined(LSX4_PS5_DESKTOP_PATH)\n'+gate+'\n#else\nauto is_native_ps5_variable_shift=[](const LsxDecodedOp&){return false;};\n#endif\n')+r'''
 for(unsigned op=0;op<3;++op)for(unsigned width:{128u,256u}){
  LsxDecodedOp ir;ir.mnemonic=op;for(auto&o:ir.operands)o.size=width;
#ifdef LSX4_PS5_DESKTOP_PATH
  assert(is_native_ps5_variable_shift(ir));
#else
  assert(!is_native_ps5_variable_shift(ir));
#endif
  auto reject=[&](LsxDecodedOp bad){assert(!is_native_ps5_variable_shift(bad));};
  for(unsigned i=0;i<3;++i){auto b=ir;b.operands[i].type=2;reject(b);
   b=ir;b.operands[i].size=64;reject(b);b=ir;b.operands[i].reg=16;reject(b);}
  auto b=ir;b.decoded.encoding=2;reject(b);b=ir;b.operand_count=2;reject(b);
  b=ir;b.can_execute_vector=false;reject(b);b=ir;b.mnemonic=Other;reject(b);
 }
}
''')
    def test_independent_unsigned_counts_saturate_without_flags_or_alias_loss(self):
        emitter=execution.block(CORE.read_text(),'const auto emit_variable_register_shift =')+';'
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <random>
struct V{unsigned r;};struct R{V s4;R(unsigned i):s4{i}{}};
struct Code{
 uint64_t x10=0;uint32_t w10=0,nzcv=0xf0000000;
 std::array<std::array<uint32_t,4>,5>q{};R v0{0},v1{1},v2{2},v3{3},v4{4};
 void mov(uint64_t&d,uint64_t v){d=v;w10=uint32_t(v);}
 void dup(V d,uint32_t v){q[d.r].fill(v);}
 void umin(V d,V a,V b){auto before=q;for(unsigned i=0;i<4;++i)q[d.r][i]=std::min(before[a.r][i],before[b.r][i]);}
 void neg(V d,V a){auto before=q;for(unsigned i=0;i<4;++i)q[d.r][i]=-before[a.r][i];}
 void shift(V d,V a,V c,bool sign){auto before=q;for(unsigned i=0;i<4;++i){
  uint32_t v=before[a.r][i];int n=int8_t(before[c.r][i]);
  if(n>=0)v=n>=32?0:v<<n;
  else for(unsigned j=0;j<std::min(unsigned(-n),32u);++j)v=(v>>1)|(sign?(v&0x80000000):0);
  q[d.r][i]=v;
 }}
 void ushl(V d,V a,V c){shift(d,a,c,false);}void sshl(V d,V a,V c){shift(d,a,c,true);}
};
int main(){std::mt19937 rng(28997);const uint32_t counts[]={0,1,15,31,32,33,63,127,128,255,256,0x80000000,0xffffffff};
 for(unsigned source_width:{16u,32u})for(bool left:{false,true})for(bool arithmetic:{false,true}){
  if(left&&arithmetic)continue;
  for(unsigned rotation=0;rotation<13;++rotation)for(unsigned trial=0;trial<32;++trial){
   Code instance;auto*code=&instance;for(auto&v:code->q)for(auto&w:v)w=rng();
   for(unsigned i=0;i<8;++i)code->q[2+i/4][i%4]=counts[(rotation+i)%13];auto before=code->q;
'''+emitter+r'''
   emit_variable_register_shift();assert(code->nzcv==0xf0000000);
   for(unsigned i=0;i<source_width/4;++i){uint32_t expected=before[i/4][i%4];auto count=before[2+i/4][i%4];
    if(left)expected=count>=32?0:expected<<count;
    else for(unsigned j=0;j<std::min(count,32u);++j)expected=(expected>>1)|(arithmetic?(expected&0x80000000):0);
    assert(code->q[i/4][i%4]==expected);
   }
   if(source_width==16)assert(code->q[1]==before[1]);
   auto result=code->q;code->q[2]=result[0];code->q[3]=result[1];assert(code->q[2]==result[0]&&code->q[3]==result[1]);
  }
 }
}
''')
if __name__=='__main__':unittest.main()

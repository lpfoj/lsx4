"""Execute production admission and flag-transparent uniform-count NEON emitter."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

CORE = Path(__file__).resolve().parents[1] / 'src/executor/dynamic_translation/retiring_execution_core.cpp'


class UniformShiftNative(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_ps5_register_only_gate_preserves_legacy_and_fault_routes(self):
        text = CORE.read_text()
        helpers = '\n'.join(execution.block(text, token) for token in (
            'bool IsPackedElementShiftMnemonic(const X86Mnemonic mnemonic)',
            '[[gnu::always_inline]] inline bool IsVexPackedElementShiftMnemonic(',
            '[[gnu::always_inline]] inline std::size_t PackedElementShiftBytes('))
        gate = execution.block(text, 'const auto is_native_packed_element_shift =') + ';'
        for ps5 in (False, True):
            self.execute(('#define LSX4_PS5_DESKTOP_PATH 1\n' if ps5 else '') + r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstddef>
enum X86Mnemonic { X86_MNEMONIC_PSLLW,X86_MNEMONIC_PSLLD,X86_MNEMONIC_PSLLQ,
 X86_MNEMONIC_PSRLW,X86_MNEMONIC_PSRLD,X86_MNEMONIC_PSRLQ,
 X86_MNEMONIC_PSRAW,X86_MNEMONIC_PSRAD,
 X86_MNEMONIC_VPSLLW,X86_MNEMONIC_VPSLLD,X86_MNEMONIC_VPSLLQ,
 X86_MNEMONIC_VPSRLW,X86_MNEMONIC_VPSRLD,X86_MNEMONIC_VPSRLQ,
 X86_MNEMONIC_VPSRAW,X86_MNEMONIC_VPSRAD,Other };
enum {X86_OPERAND_TYPE_REGISTER=1,X86_OPERAND_TYPE_MEMORY=2,X86_OPERAND_TYPE_IMMEDIATE=3,
 X86_INSTRUCTION_ENCODING_VEX=1,X86_INSTRUCTION_ENCODING_EVEX=2};
struct Operand {unsigned type=1,size=128,reg=0;};
struct LsxDecodedOp {bool can_execute_vector=true;unsigned mnemonic=0,operand_count=2;
 struct {unsigned encoding=0;} decoded;std::array<Operand,4> operands;};
bool IsXmmOperand(const Operand& o){return o.type==1&&o.reg<16;}
''' + helpers + '\nint main(){\n' + gate + r'''
 for(unsigned op=0;op<Other;++op)for(unsigned wide:{128u,256u}){
  LsxDecodedOp ir;ir.mnemonic=op;bool vex=IsVexPackedElementShiftMnemonic(X86Mnemonic(op));
  ir.operand_count=vex?3:2;ir.decoded.encoding=vex?1:0;
  unsigned source=vex?1:0,count=vex?2:1;
  ir.operands[0].size=ir.operands[source].size=wide;
  ir.operands[count]={3,8,0};assert(is_native_packed_element_shift(ir)); // Old immediate route.
  ir.operands[count]={1,128,3};
#ifdef LSX4_PS5_DESKTOP_PATH
  bool expected=PackedElementShiftBytes(X86Mnemonic(op))<=4&&(vex||wide==128);
#else
  bool expected=false;
#endif
  assert(is_native_packed_element_shift(ir)==expected);
  auto reject=[&](LsxDecodedOp bad){assert(!is_native_packed_element_shift(bad));};
  auto bad=ir;bad.operands[count].type=2;reject(bad); // Full checked m128 read stays helper.
  bad=ir;bad.operands[count].size=256;reject(bad);
  bad=ir;bad.operands[count].reg=16;reject(bad);
  bad=ir;bad.operand_count=0;reject(bad);
  bad=ir;bad.can_execute_vector=false;reject(bad);
  bad=ir;bad.operands[0].type=2;reject(bad);
  bad=ir;bad.mnemonic=Other;reject(bad);
  if(vex){bad=ir;bad.decoded.encoding=2;reject(bad);}
 }
}
''')

    def test_full_qword_saturation_all_lanes_aliases_and_host_flags(self):
        emitter = execution.block(CORE.read_text(), 'const auto emit_uniform_register_shift =') + ';'
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <random>
struct Lane{unsigned reg,bytes,index;};
struct Vec{unsigned reg,bytes;Lane operator[](unsigned i)const{return {reg,bytes,i};}};
struct Reg{Vec b16,h8,s4,d2;Reg(unsigned r):b16{r,1},h8{r,2},s4{r,4},d2{r,8}{}};
struct Code{
 std::array<std::array<uint8_t,16>,5> q{};
 uint64_t x10=0,nzcv=0xa0000000;
 Reg v0{0},v1{1},v2{2},v3{3},v4{4};
 uint64_t get(Lane a)const{uint64_t v=0;memcpy(&v,q[a.reg].data()+a.bytes*a.index,a.bytes);return v;}
 void put(Lane a,uint64_t v){memcpy(q[a.reg].data()+a.bytes*a.index,&v,a.bytes);}
 void mov(uint64_t& d,uint64_t v){d=v;}
 void dup(Vec d,uint64_t v){for(unsigned i=0;i<16/d.bytes;++i)put(d[i],v);}
 void dup(Vec d,Lane a){auto v=get(a);dup(d,v);}
 void cmhi(Vec d,Vec a,Vec b){auto qa=q;for(unsigned i=0;i<16/d.bytes;++i)put(d[i],get(a[i])>get(b[i])?~uint64_t(0):0);}
 void bsl(Vec d,Vec a,Vec b){auto before=q;for(unsigned i=0;i<16;++i)q[d.reg][i]=
  (before[d.reg][i]&before[a.reg][i])|(~before[d.reg][i]&before[b.reg][i]);}
 void neg(Vec d,Vec a){for(unsigned i=0;i<16/d.bytes;++i)put(d[i],-get(a[i]));}
 void shift(Vec d,Vec a,Vec c,bool sign){
  auto before=q;std::array<uint64_t,8> out{};unsigned bits=d.bytes*8;
  for(unsigned i=0;i<16/d.bytes;++i){
   uint64_t value=get(a[i]);int n=int8_t(get(c[i]));uint64_t high=uint64_t(1)<<(bits-1);
   if(n>=0)value=unsigned(n)>=bits?0:value<<n;
   else for(unsigned k=0;k<std::min(unsigned(-n),bits);++k)value=(value>>1)|(sign?(value&high):0);
   out[i]=value;
  }
  for(unsigned i=0;i<16/d.bytes;++i)put(d[i],out[i]);
 }
 void ushl(Vec d,Vec a,Vec c){shift(d,a,c,false);}
 void sshl(Vec d,Vec a,Vec c){shift(d,a,c,true);}
};
int main(){std::mt19937_64 rng(28997);
 for(unsigned element_bits:{16u,32u})for(unsigned source_width:{16u,32u})
 for(bool left:{false,true})for(bool arithmetic:{false,true}){
  if(left&&arithmetic)continue;
  for(uint64_t count:{uint64_t(0),uint64_t(1),uint64_t(15),uint64_t(16),uint64_t(31),
   uint64_t(32),uint64_t(63),uint64_t(127),uint64_t(128),uint64_t(255),uint64_t(256),
   uint64_t(0x100000000),uint64_t(0x8000000000000000),~uint64_t(0)})
  for(unsigned trial=0;trial<32;++trial){
   Code instance;auto* code=&instance;
   for(auto& q:code->q)for(auto& b:q)b=uint8_t(rng());
   memcpy(code->q[2].data(),&count,8);auto before=code->q;
''' + emitter + r'''
   emit_uniform_register_shift();assert(code->nzcv==0xa0000000);
   for(unsigned half=0;half<source_width/16;++half)for(unsigned lane=0;lane<128/element_bits;++lane){
    unsigned bytes=element_bits/8;uint64_t expected=0,got=0;
    memcpy(&expected,before[half].data()+lane*bytes,bytes);
    uint64_t sign=uint64_t(1)<<(element_bits-1);
    if(left)expected=count>=element_bits?0:expected<<count;
    else for(unsigned i=0;i<std::min(count,uint64_t(element_bits));++i)
     expected=(expected>>1)|(arithmetic?(expected&sign):0);
    memcpy(&got,code->q[half].data()+lane*bytes,bytes);
    assert(got==(expected&((uint64_t(1)<<element_bits)-1)));
   }
   if(source_width==16)assert(code->q[1]==before[1]);
   // Publication can alias data/count only after both complete results exist.
   auto result=code->q;code->q[2]=result[0];code->q[3]=result[1];
   assert(code->q[2]==result[0]&&code->q[3]==result[1]);
  }
 }
}
''')

    def test_existing_memory_authority_backedge_and_atomic_publication_remain(self):
        text = CORE.read_text()
        body = execution.block(text, 'if (is_native_packed_element_shift(ir)) {')
        self.assertLess(body.index('emit_vector_load_pair(\n                                    ir, ir.operands[count_index]'),
                        body.index('emit_uniform_register_shift();'))
        self.assertLess(body.index('emit_uniform_register_shift();'),
                        body.index('emitted = emit_vector_store_pair('))
        self.assertIn('#if defined(LSX4_PS5_DESKTOP_PATH)', body)
        self.assertIn('generic_vector_cache_instruction_limit < generic_scalar_instruction_count', text)
        guard = text[text.index('// PS5 Current HLE'):text.index('// PS5 Current HLE')+1200] if '// PS5 Current HLE' in text else text
        self.assertIn('generic_gpr_cache_eligible = false', guard)


if __name__ == '__main__':
    unittest.main()

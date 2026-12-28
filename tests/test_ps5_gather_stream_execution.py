"""Execute the production AVX2 gather/store helpers, including interrupted gather.

Intel SDM vol.2 VGATHERDPS and MOVNTPS: signed VSIB, sign-bit masks,
per-lane completion on faults, VEX upper clearing, aligned checked stores.
"""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'src/executor/dynamic_translation/ps5_vector_memory.inl'

PREAMBLE = r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <map>
#include <stdexcept>
#include <vector>
enum X86Mnemonic {X86_MNEMONIC_VGATHERDPS=1,X86_MNEMONIC_VMOVNTPS=2,X86_MNEMONIC_VGATHERDPD=3,X86_MNEMONIC_VPGATHERDD=4,X86_MNEMONIC_VZEROUPPER=5};
enum {X86_REGISTER_NONE=0,X86_REGISTER_XMM0=100,X86_REGISTER_XMM15=115,
 X86_REGISTER_YMM0=200,X86_REGISTER_YMM15=215,
 X86_OPERAND_TYPE_REGISTER=1,X86_OPERAND_TYPE_MEMORY=2,X86_INSTRUCTION_ENCODING_VEX=2};
struct LsxOperandRecord {
 unsigned type=1,size=128;struct {unsigned value=100;}reg;
 struct {unsigned base=1,index=201,scale=4,segment=0;
  struct {int64_t value=0;unsigned size=0;}disp;}mem;
};
struct LsxDecodedOp {unsigned mnemonic=1,operand_count=3;
 struct {unsigned encoding=2,address_width=64;}decoded;
 std::array<LsxOperandRecord,3> operands;
};
struct LsxMachineImage {std::array<std::array<uint8_t,32>,16>ymm;
 std::array<uint64_t,16>gpr{};uint64_t flags=0x246,segment=0;};
struct DecodedGpr {unsigned reg=0;};
bool DecodeGprRegister(unsigned r,DecodedGpr&d){d.reg=r;return r>0&&r<16;}
bool TryDecodeXmmRegister(unsigned r,size_t&i){if(r>=100&&r<116){i=r-100;return true;}
 if(r>=200&&r<216){i=r-200;return true;}return false;}
bool IsXmmOperand(const LsxOperandRecord&o){size_t i;return o.type==1&&TryDecodeXmmRegister(o.reg.value,i);}
uint64_t ReadGuestGpr64(const LsxMachineImage&s,unsigned r){return s.gpr.at(r);}
int64_t SignedMemoryDisplacement(const LsxOperandRecord&o){return o.mem.disp.value;}
uint64_t SegmentBase(const LsxMachineImage&s,unsigned r){return r?s.segment:0;}
template<class T>T LoadUnaligned(const void*p){T v;std::memcpy(&v,p,sizeof(v));return v;}
template<class T>void StoreUnaligned(void*p,T v){std::memcpy(p,&v,sizeof(v));}
uint64_t ResolveGuestOperandAddress(const LsxMachineImage&s,const decltype(LsxDecodedOp::decoded)&,
 const LsxOperandRecord&o){return (o.mem.base?s.gpr.at(o.mem.base):0)+
 (o.mem.index?s.gpr.at(o.mem.index)*o.mem.scale:0)+o.mem.disp.value+SegmentBase(s,o.mem.segment);}
std::map<uint64_t,uint8_t> memory;
std::vector<uint64_t> reads,writes;
uint64_t fail=~uint64_t(0);
bool batch_enabled=false;std::vector<uint64_t> batch_reads;
bool TryReadPs5GatherBytes(const uint64_t* addresses,uint32_t count,uint32_t bytes,void* out){
 if(!batch_enabled)return false;
 assert(count>1&&count<=8&&count*bytes<=32);
 for(unsigned lane=0;lane<count;++lane){
  if(addresses[lane]==fail)return false;
  for(unsigned b=0;b<bytes;++b)if(!memory.contains(addresses[lane]+b))return false;
 }
 for(unsigned lane=0;lane<count;++lane){batch_reads.push_back(addresses[lane]);
  for(unsigned b=0;b<bytes;++b)static_cast<uint8_t*>(out)[lane*bytes+b]=memory.at(addresses[lane]+b);}
 return true;
}
[[noreturn]]void RaiseGuestMemoryFault(const char*,uint64_t a,uint32_t){throw a;}
void CopyBytesFromGuest(uint64_t a,void*p,uint32_t n){assert(n==4||n==8);reads.push_back(a);
 if(a==fail)throw a;for(unsigned i=0;i<n;++i){assert(memory.contains(a+i));static_cast<uint8_t*>(p)[i]=memory[a+i];}}
void CopyBytesToGuest(uint64_t a,const void*p,uint32_t n){if(a==fail)throw a;
 writes.push_back(a);for(unsigned i=0;i<n;++i)memory[a+i]=static_cast<const uint8_t*>(p)[i];}
'''


class Ps5GatherStream(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_batch_signed_vsib_wrapping_segments_and_sparse_masks(self):
        self.execute(PREAMBLE + SOURCE.read_text() + r'''
int main(){
 batch_enabled=true;
 for(unsigned mnemonic:{1u,3u,4u})for(unsigned bits:{128u,256u})
 for(unsigned scale:{1u,2u,4u,8u})for(unsigned aw:{32u,64u}){
  unsigned lane_bytes=mnemonic==3?8:4,lanes=bits/(lane_bytes*8);
  for(unsigned mask=0;mask<(1u<<lanes);++mask){
   LsxMachineImage s;for(auto&r:s.ymm)r.fill(0xa5);
   s.gpr[1]=aw==32?0x100000008ull:0x10000;s.segment=0x200000000ull;
   LsxDecodedOp ir;ir.mnemonic=mnemonic;ir.decoded.address_width=aw;
   ir.operands[0].size=ir.operands[2].size=bits;
   ir.operands[0].reg.value=bits==128?100:200;
   ir.operands[2].reg.value=bits==128?102:202;
   ir.operands[1].type=2;ir.operands[1].mem.index=(mnemonic==3||bits==128)?101:201;
   ir.operands[1].mem.scale=scale;ir.operands[1].mem.segment=1;ir.operands[1].mem.disp={-16,8};
   std::array<uint64_t,8> addresses{};unsigned enabled=0;
   memory.clear();reads.clear();batch_reads.clear();
   for(unsigned lane=0;lane<lanes;++lane){int32_t ix=int32_t(lane)*17-32;
    StoreUnaligned<int32_t>(s.ymm[1].data()+lane*4,ix);
    auto a=s.gpr[1]-16+uint64_t(int64_t(ix))*scale;if(aw==32)a=uint32_t(a);
    addresses[lane]=a+s.segment;
    std::fill_n(s.ymm[2].data()+lane*lane_bytes,lane_bytes,(mask>>lane&1)?0xff:0);
    if(mask>>lane&1){++enabled;for(unsigned b=0;b<lane_bytes;++b)memory[addresses[lane]+b]=uint8_t(lane*29+b*71);}
   }
   auto before=s;assert(ExecutePs5VectorMemory(s,ir));assert(reads.size()+batch_reads.size()==enabled);
   for(unsigned lane=0;lane<lanes;++lane)for(unsigned b=0;b<lane_bytes;++b)
    assert(s.ymm[0][lane*lane_bytes+b]==((mask>>lane&1)?uint8_t(lane*29+b*71):0xa5));
   assert(s.ymm[1]==before.ymm[1]&&s.gpr==before.gpr&&s.flags==before.flags);
   for(auto b:s.ymm[2])assert(b==0);
   for(unsigned b=bits/8;b<32;++b)assert(s.ymm[0][b]==0);
  }
 }
}
''')

    def test_batch_masked_lanes_raw_bits_and_precise_fault_fallback(self):
        self.execute(PREAMBLE + SOURCE.read_text() + r'''
int main(){
 batch_enabled=true;
 for(unsigned mnemonic:{1u,3u,4u})for(unsigned bits:{128u,256u}){
  unsigned lane_bytes=mnemonic==3?8:4,lanes=bits/(lane_bytes*8);
  for(unsigned mask=0;mask<(1u<<lanes);++mask)for(unsigned bad=0;bad<=lanes;++bad){
   LsxMachineImage s;for(auto&r:s.ymm)r.fill(0xa5);s.gpr[1]=0x20000;
   LsxDecodedOp ir;ir.mnemonic=mnemonic;
   ir.operands[0].size=ir.operands[2].size=bits;
   ir.operands[0].reg.value=bits==128?100:200;
   ir.operands[2].reg.value=bits==128?102:202;
   ir.operands[1].type=2;ir.operands[1].mem.index=(mnemonic==3||bits==128)?101:201;
   std::array<uint64_t,8> addresses{};
   memory.clear();reads.clear();batch_reads.clear();
   for(unsigned lane=0;lane<lanes;++lane){
    int32_t ix=int32_t(lane)*17-40;StoreUnaligned<int32_t>(s.ymm[1].data()+lane*4,ix);
    addresses[lane]=s.gpr[1]+int64_t(ix)*4;
    std::fill_n(s.ymm[2].data()+lane*lane_bytes,lane_bytes,(mask>>lane&1)?0xff:0);
    if(mask>>lane&1)for(unsigned b=0;b<lane_bytes;++b)memory[addresses[lane]+b]=uint8_t(lane*29+b*71);
   }
   auto before=s;fail=bad<lanes?addresses[bad]:~uint64_t(0);bool fault=false;
   try{assert(ExecutePs5VectorMemory(s,ir));}catch(uint64_t a){assert(a==fail);fault=true;}
   assert(fault==(bad<lanes&&bool(mask>>bad&1)));
   if(fault)assert(batch_reads.empty()); // No speculative lane publication.
   for(unsigned lane=0;lane<lanes;++lane){bool done=!fault||lane<bad;
    for(unsigned b=0;b<lane_bytes;++b)assert(s.ymm[0][lane*lane_bytes+b]==
      ((done&&(mask>>lane&1))?uint8_t(lane*29+b*71):0xa5));
    for(unsigned b=0;b<lane_bytes;++b)assert(s.ymm[2][lane*lane_bytes+b]==
      ((!done&&(mask>>lane&1))?0xff:0));
   }
   for(auto a:batch_reads){bool enabled=false;
    for(unsigned lane=0;lane<lanes;++lane)enabled|=(mask>>lane&1)&&a==addresses[lane];assert(enabled);}
   assert(s.ymm[1]==before.ymm[1]&&s.gpr==before.gpr&&s.flags==before.flags);
   for(unsigned b=bits/8;b<32;++b)assert(s.ymm[0][b]==0&&s.ymm[2][b]==0);
  }
 }
}
''')

    def test_vzeroupper_preserves_low_lanes_gprs_flags_and_memory(self):
        self.execute(PREAMBLE + SOURCE.read_text() + r'''
int main(){
 LsxMachineImage s; for(unsigned r=0;r<16;++r){s.gpr[r]=0x12340000+r;
  for(unsigned b=0;b<32;++b)s.ymm[r][b]=uint8_t(1+r*7+b);}
 auto before=s;LsxDecodedOp ir;ir.mnemonic=5;ir.operand_count=0;
 assert(CanExecutePs5VectorMemory(ir));assert(ExecutePs5VectorMemory(s,ir));
 assert(s.gpr==before.gpr&&s.flags==before.flags&&s.segment==before.segment);
 assert(reads.empty()&&writes.empty()&&memory.empty());
 for(unsigned r=0;r<16;++r)for(unsigned b=0;b<32;++b)
  assert(s.ymm[r][b]==(b<16?before.ymm[r][b]:0));
 auto once=s.ymm;assert(ExecutePs5VectorMemory(s,ir)&&s.ymm==once);
 ir.operand_count=1;assert(!CanExecutePs5VectorMemory(ir));
 assert(!ExecutePs5VectorMemory(s,ir)&&s.ymm==once);
 ir.operand_count=0;ir.decoded.encoding=4;assert(!CanExecutePs5VectorMemory(ir));
}
''')

    def test_gather_masks_signed_indices_scale_wrap_fault_restart_and_stores(self):
        self.execute(PREAMBLE + SOURCE.read_text() + r'''
LsxDecodedOp gather(unsigned bits){LsxDecodedOp ir;
 ir.operands[0].size=ir.operands[2].size=bits;
 ir.operands[0].reg.value=bits==128?100:200;
 ir.operands[1].type=2;ir.operands[1].size=32;
 ir.operands[1].mem.index=bits==128?101:201;
 ir.operands[2].reg.value=bits==128?102:202;return ir;}
int main(){
 for(unsigned mnemonic:{1u,4u})for(unsigned bits:{128u,256u})for(unsigned scale:{1u,2u,4u,8u})
 for(unsigned aw:{32u,64u})for(unsigned maskbits=0;maskbits<(1u<<(bits/32));++maskbits){
  memory.clear();reads.clear();LsxMachineImage s;for(auto&r:s.ymm)r.fill(0xa5);
  s.gpr[1]=aw==32?0x100000008ull:0x10000;s.segment=0x200000000ull;
  auto ir=gather(bits);ir.mnemonic=mnemonic;ir.decoded.address_width=aw;ir.operands[1].mem.scale=scale;
  ir.operands[1].mem.segment=1;ir.operands[1].mem.disp={-16,8};
  auto original=s.ymm;std::array<uint32_t,8> expected{};unsigned count=0;
  for(unsigned i=0;i<bits/32;++i){int32_t index=int32_t(i)*17-32;
   StoreUnaligned<int32_t>(s.ymm[1].data()+i*4,index);
   StoreUnaligned<uint32_t>(s.ymm[2].data()+i*4,(maskbits>>i&1)?0x80000001u:0x7fffffffu);
   auto a=s.gpr[1]-16+uint64_t(int64_t(index))*scale;if(aw==32)a=uint32_t(a);a+=s.segment;
   expected[i]=0x91827300+i;
   if(maskbits>>i&1){++count;for(unsigned b=0;b<4;++b)memory[a+b]=uint8_t(expected[i]>>(8*b));}
  }
  auto indices=s.ymm[1];auto gpr=s.gpr;assert(CanExecutePs5VectorMemory(ir));
  assert(ExecutePs5VectorMemory(s,ir));assert(reads.size()==count&&s.gpr==gpr&&s.flags==0x246);
  for(unsigned i=0;i<bits/32;++i)assert(LoadUnaligned<uint32_t>(s.ymm[0].data()+i*4)==
    ((maskbits>>i&1)?expected[i]:0xa5a5a5a5u));
  assert(s.ymm[1]==indices);for(auto b:s.ymm[2])assert(b==0);
  for(unsigned i=bits/8;i<32;++i)assert(s.ymm[0][i]==0);
 }
 // Precise lane progress survives a fault and restart skips completed lanes.
 for(unsigned mnemonic:{1u,4u})for(unsigned bits:{128u,256u})for(unsigned bad=0;bad<bits/32;++bad){
  auto ir=gather(bits);ir.mnemonic=mnemonic;LsxMachineImage s;s.gpr[1]=0x1000;
  for(auto&r:s.ymm)r.fill(0xa5);memory.clear();reads.clear();
  for(unsigned i=0;i<bits/32;++i){StoreUnaligned<int32_t>(s.ymm[1].data()+4*i,i);
   StoreUnaligned<uint32_t>(s.ymm[2].data()+4*i,0xffffffffu);
   for(unsigned b=0;b<4;++b)memory[0x1000+4*i+b]=uint8_t((i+10)>>(8*b));}
  fail=0x1000+4*bad;bool fault=false;try{ExecutePs5VectorMemory(s,ir);}catch(uint64_t a){fault=a==fail;}
  assert(fault&&reads.size()==bad+1);
  for(unsigned i=0;i<bits/32;++i){assert(LoadUnaligned<uint32_t>(s.ymm[0].data()+4*i)==(i<bad?i+10:0xa5a5a5a5u));
   assert(LoadUnaligned<uint32_t>(s.ymm[2].data()+4*i)==(i<bad?0u:0xffffffffu));}
  fail=~uint64_t(0);reads.clear();assert(ExecutePs5VectorMemory(s,ir));assert(reads.size()==bits/32-bad);
 }
 for(unsigned bits:{128u,256u}){
  auto ir=gather(bits);LsxMachineImage s;for(auto&r:s.ymm)r.fill(0x5a);
  ir.mnemonic=2;ir.operand_count=2;ir.operands[1]=ir.operands[0];
  ir.operands[0].type=2;ir.operands[0].mem.base=1;ir.operands[0].mem.index=0;
  s.gpr[1]=0x1000;auto before=s.ymm;writes.clear();memory.clear();
  assert(CanExecutePs5VectorMemory(ir)&&ExecutePs5VectorMemory(s,ir));
  assert(s.ymm==before&&writes.size()==1&&memory.size()==bits/8);
  for(unsigned offset=1;offset<bits/8;++offset){s.gpr[1]=0x1000+offset;bool fault=false;
   try{ExecutePs5VectorMemory(s,ir);}catch(uint64_t){fault=true;}assert(fault&&writes.size()==1);}
  s.gpr[1]=fail=0x1000;bool fault=false;try{ExecutePs5VectorMemory(s,ir);}catch(uint64_t){fault=true;}
  assert(fault&&writes.size()==1&&s.ymm==before);fail=~uint64_t(0);
 }
 auto valid=gather(256);for(unsigned mode=0;mode<9;++mode){auto ir=valid;
  switch(mode){case 0:ir.operands[2].reg.value=200;break;case 1:ir.operands[1].mem.index=200;break;
   case 2:ir.operands[1].mem.index=202;break;case 3:ir.operands[1].mem.index=101;break;
   case 4:ir.decoded.encoding=4;break;case 5:ir.decoded.address_width=16;break;
   case 6:ir.operands[1].mem.scale=3;break;case 7:ir.operands[1].mem.base=100;break;
   case 8:ir.operand_count=2;break;}
  assert(!CanExecutePs5VectorMemory(ir));}
}
''')

    def test_double_gather_xmm_indices_masks_and_fault_restart(self):
        self.execute(PREAMBLE + SOURCE.read_text() + r'''
int main(){
 for(unsigned bits:{128u,256u})for(unsigned scale:{1u,2u,4u,8u})
 for(unsigned aw:{32u,64u})for(unsigned maskbits=0;maskbits<(1u<<(bits/64));++maskbits)
 for(unsigned bad=0;bad<=bits/64;++bad){
  memory.clear();reads.clear();LsxMachineImage s;for(auto&r:s.ymm)r.fill(0xa5);
  LsxDecodedOp ir;ir.mnemonic=3;ir.decoded.address_width=aw;
  ir.operands[0].size=ir.operands[2].size=bits;
  ir.operands[0].reg.value=bits==128?100:200;
  ir.operands[2].reg.value=bits==128?102:202;
  ir.operands[1].type=2;ir.operands[1].size=64;
  ir.operands[1].mem.index=101;ir.operands[1].mem.scale=scale;
  ir.operands[1].mem.segment=1;ir.operands[1].mem.disp={-16,8};
  s.gpr[1]=aw==32?0x100000008ull:0x10000;s.segment=0x200000000ull;
  std::array<uint64_t,4> addresses{},values{};
  for(unsigned i=0;i<bits/64;++i){int32_t index=int32_t(i)*17-32;
   StoreUnaligned<int32_t>(s.ymm[1].data()+i*4,index);
   StoreUnaligned<uint64_t>(s.ymm[2].data()+i*8,(maskbits>>i&1)?0x8000000000000001ull:0x7fffffffffffffffull);
   auto a=s.gpr[1]-16+uint64_t(int64_t(index))*scale;if(aw==32)a=uint32_t(a);a+=s.segment;
   addresses[i]=a;values[i]=0x91827364f0e0d000ull+i;
   if(maskbits>>i&1)for(unsigned b=0;b<8;++b)memory[a+b]=uint8_t(values[i]>>(8*b));
  }
  auto indices=s.ymm[1];auto gpr=s.gpr;
  fail=bad<bits/64?addresses[bad]:~uint64_t(0);
  bool expected_fault=bad<bits/64&&(maskbits>>bad&1),fault=false;
  assert(CanExecutePs5VectorMemory(ir));
  try{assert(ExecutePs5VectorMemory(s,ir));}catch(uint64_t a){assert(a==fail);fault=true;}
  assert(fault==expected_fault&&s.ymm[1]==indices&&s.gpr==gpr&&s.flags==0x246);
  for(unsigned i=0;i<bits/64;++i){bool done=!fault||i<bad;
   auto expected=done&&(maskbits>>i&1)?values[i]:0xa5a5a5a5a5a5a5a5ull;
   assert(LoadUnaligned<uint64_t>(s.ymm[0].data()+8*i)==expected);
   assert(LoadUnaligned<uint64_t>(s.ymm[2].data()+8*i)==
      ((!done&&(maskbits>>i&1))?~uint64_t(0):uint64_t(0)));
  }
  for(unsigned i=bits/8;i<32;++i)assert(s.ymm[0][i]==0&&s.ymm[2][i]==0);
  fail=~uint64_t(0);reads.clear();assert(ExecutePs5VectorMemory(s,ir));
  unsigned remaining=0;for(unsigned i=0;i<bits/64;++i){
   if(fault&&i>=bad&&(maskbits>>i&1))++remaining;
   assert(LoadUnaligned<uint64_t>(s.ymm[0].data()+8*i)==((maskbits>>i&1)?values[i]:0xa5a5a5a5a5a5a5a5ull));
  }
  assert(reads.size()==remaining);for(auto b:s.ymm[2])assert(b==0);
  ir.operands[1].mem.index=201;assert(!CanExecutePs5VectorMemory(ir));
  ir.operands[1].mem.index=100;assert(!CanExecutePs5VectorMemory(ir));
  ir.operands[1].mem.index=102;assert(!CanExecutePs5VectorMemory(ir));
 }
}
''')

    def test_admission_and_dispatch_are_ps5_only(self):
        core=(ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text()
        for text in ('#include "executor/dynamic_translation/ps5_vector_memory.inl"',
                     'if (CanExecutePs5VectorMemory(ir))',
                     'if (ir.mnemonic == X86_MNEMONIC_VGATHERDPS',
                     'if (mnemonic == X86_MNEMONIC_VGATHERDPS'):
            at=core.index(text)
            self.assertGreater(core.rfind('#if defined(LSX4_PS5_DESKTOP_PATH)',0,at),
                               core.rfind('#endif',0,at))

if __name__=='__main__':unittest.main()

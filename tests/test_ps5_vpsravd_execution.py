"""Execute the actual variable-shift body; native ARM64 oracle is separate."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class Vpsravd(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_per_lane_sign_fill_saturated_counts_and_existing_logical_shifts(self):
        core=(ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text()
        predicate=execution.block(core,'bool IsPackedVariableShiftMnemonic(')
        body=execution.block(core,'if (IsPackedVariableShiftMnemonic(mnemonic)) {')
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include <algorithm>
#include <array>
#include <bit>
#include <cassert>
#include <cstdint>
#include <cstring>
enum X86Mnemonic {X86_MNEMONIC_VPSRAVD,X86_MNEMONIC_VPSLLVD,X86_MNEMONIC_VPSRLVD,
 X86_MNEMONIC_VPSLLVQ,X86_MNEMONIC_VPSRLVQ};
template<class T>T LoadUnaligned(const void*p){T v;std::memcpy(&v,p,sizeof(v));return v;}
template<class T>void StoreUnaligned(void*p,T v){std::memcpy(p,&v,sizeof(v));}
struct Transaction {
 std::array<uint8_t,32> lhs{},rhs{},out{};size_t width=32;bool fault=false;
 template<class F>bool TransformBinary(bool vex,F f){
  assert(vex);if(fault)return false;
  // Production transaction snapshots both sources before publication.
  auto a=lhs,b=rhs;return f(out.data(),a.data(),b.data(),width);
 }
};
''' + predicate + '\nbool run(X86Mnemonic mnemonic,Transaction& transaction){'+body+r'''
return false;}
int main(){
 for(size_t width:{16u,32u})for(uint32_t count:{0u,1u,15u,30u,31u,32u,255u,0x80000000u,0xffffffffu}){
  Transaction t;t.width=width;t.out.fill(0xa5);
  const uint32_t v[]={0x80000000,0x7fffffff,0xffffffff,0,0x87654321,1,0x55555555,0xaaaaaaaa};
  for(unsigned i=0;i<8;i++){StoreUnaligned(t.lhs.data()+i*4,v[i]);StoreUnaligned(t.rhs.data()+i*4,count);}
  auto before=t;assert(run(X86_MNEMONIC_VPSRAVD,t));
  for(unsigned i=0;i<width/4;i++){
   uint32_t expected=v[i];for(unsigned j=0;j<std::min(count,32u);j++)expected=(expected>>1)|(expected&0x80000000);
   assert(LoadUnaligned<uint32_t>(t.out.data()+i*4)==expected);
  }
  for(unsigned i=width;i<32;i++)assert(t.out[i]==0xa5);
  t=before;t.fault=true;assert(!run(X86_MNEMONIC_VPSRAVD,t)&&t.out==before.out);
  for(auto op:{X86_MNEMONIC_VPSLLVD,X86_MNEMONIC_VPSRLVD}){
   t=before;assert(run(op,t));
   for(unsigned i=0;i<width/4;i++)assert(LoadUnaligned<uint32_t>(t.out.data()+i*4)==
    (count>=32?0:op==X86_MNEMONIC_VPSLLVD?v[i]<<count:v[i]>>count));
  }
 }
 Transaction t;
 for(unsigned i=0;i<8;i++){StoreUnaligned(t.lhs.data()+i*4,0x87654321u);StoreUnaligned(t.rhs.data()+i*4,i*7u);}
 assert(run(X86_MNEMONIC_VPSRAVD,t));
 for(unsigned i=0;i<8;i++)assert(LoadUnaligned<uint32_t>(t.out.data()+i*4)==
  uint32_t(int32_t(0x87654321u)>>std::min(i*7u,31u)));
}
''')
        self.assertIn('#if defined(LSX4_PS5_DESKTOP_PATH)\n        if (mnemonic == X86_MNEMONIC_VPSRAVD)\n            return strict_binary_width(true);',core)
        self.assertEqual(core.count('#if defined(LSX4_PS5_DESKTOP_PATH)\n    case X86_MNEMONIC_VPSRAVD:'),2)

if __name__=='__main__':unittest.main()

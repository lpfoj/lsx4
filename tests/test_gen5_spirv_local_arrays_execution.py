"""Production array-bound transformation: scalar loads/stores, no pointer escapes.

Real modules additionally pass spirv-val in runtime before and after the transform.
The intentionally minimal modules here exercise conservative range/alias handling.
"""
import unittest
from pathlib import Path
import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]

class LocalArrays(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_bounded_and_unknown_indices_and_escapes(self):

        implementation=(ROOT/'src/executor/ps5_desktop/gen5_spirv_local_arrays.cpp').read_text()
        implementation=implementation.replace('"executor/ps5_desktop/gen5_spirv_local_arrays.h"',
            '"'+(ROOT/'src/executor/ps5_desktop/gen5_spirv_local_arrays.h').as_posix()+'"')
        implementation=implementation.replace('<spirv/unified1/spirv.hpp>',
            '"'+(ROOT/'externals/sirit/externals/SPIRV-Headers/include/spirv/unified1/spirv.hpp').as_posix()+'"')
        self.execute(implementation+r'''
#include <cassert>
#include <initializer_list>
using namespace Lsx4::Ps5Desktop::SpirvLocalArrays;
void emit(std::vector<uint32_t>& w,spv::Op op,std::initializer_list<uint32_t> a){
 w.push_back(uint32_t((a.size()+1)<<16)|op);w.insert(w.end(),a);
}
std::vector<uint32_t> module(unsigned mode){
 std::vector<uint32_t>w{0x07230203,0x00010300,0,64,0};
 emit(w,spv::OpTypeInt,{1,32,0}); emit(w,spv::OpConstant,{1,2,8192});
 emit(w,spv::OpTypeArray,{3,1,2});emit(w,spv::OpTypePointer,{4,7,3});
 emit(w,spv::OpTypePointer,{5,7,1});emit(w,spv::OpConstant,{1,6,63});
 emit(w,spv::OpConstant,{1,7,64});emit(w,spv::OpTypePointer,{8,1,1});
 emit(w,spv::OpVariable,{8,9,1});emit(w,spv::OpDecorate,{9,spv::DecorationBuiltIn,spv::BuiltInSubgroupLocalInvocationId});
 emit(w,spv::OpFunction,{1,10,0,1});emit(w,spv::OpVariable,{4,11,7});
 emit(w,spv::OpLoad,{1,12,9});
 emit(w,spv::OpBitwiseAnd,{1,13,12,6}); // lane masked 0..63
 emit(w,spv::OpIAdd,{1,14,13,7}); // 64..127
 unsigned index=14;
 if(mode==1) {emit(w,spv::OpUndef,{1,15});index=15;}
 if(mode==2) {emit(w,spv::OpConstant,{1,15,0xffffffff});emit(w,spv::OpIAdd,{1,16,14,15});index=16;}
 if(mode==3) {emit(w,spv::OpPhi,{1,15,15,10,14,10});index=15;}
 if(mode==4) {emit(w,spv::OpISub,{1,15,13,7});index=15;}
 if(mode==5) {emit(w,spv::OpTypeInt,{30,16,0});emit(w,spv::OpConstant,{30,31,63});index=31;}
 if(mode==6) index=12; // Vulkan-wide subgroup upper bound128
 emit(w,spv::OpAccessChain,{5,20,11,index});
 emit(w,spv::OpLoad,{1,21,20});emit(w,spv::OpStore,{20,7});
 if(mode==7) emit(w,spv::OpCopyObject,{4,22,11}); // whole-array pointer escape
 if(mode==8) emit(w,spv::OpPtrAccessChain,{5,22,20,7}); // derived pointer offset
 if(mode==9) emit(w,spv::OpFunctionCall,{1,22,10,20}); // derived pointer escape
 if(mode==10) emit(w,spv::OpAccessChain,{5,22,11,2}); // one unbounded access disables entire var
 emit(w,spv::OpFunctionEnd,{});return w;
}
int main(){
 for(unsigned mode=0;mode<=10;mode++){
  auto w=module(mode);auto original=w;std::vector<uint32_t>out;
  auto r=Shrink(w,out);assert(w==original);
  bool expected=mode==0||mode==6;
  assert(r.changed==expected);
  if(expected){assert(r.arrays.size()==1);assert(r.arrays[0].new_length==128);
    assert(r.bytes_before==32768&&r.bytes_after==512);assert(out.size()>w.size());}
  else{assert(out.empty());assert(r.bytes_after==r.bytes_before);}
 }
 std::vector<uint32_t> bad{0,0,0,0,0}, out;assert(!Shrink(bad,out).changed);
}
''')

if __name__=='__main__':unittest.main()

"""Execute the production lane-local VPERMILPS byte-table builder on raw bit patterns."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class PermilByteIndices(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_all_four_bytes_follow_the_selected_dword(self):
        core=(ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text()
        emitter=execution.block(core,'const auto emit_variable_permute =')+';'
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <random>
struct Lane{unsigned reg,index;};struct VReg4S{unsigned reg;Lane operator[](unsigned i)const{return{reg,i};}};
struct VReg16B{unsigned reg;};struct R{VReg4S s4;VReg16B b16;};
struct Code{
 uint32_t w10=0,w11=0,w12=0;uint64_t nzcv=0xabcdef;
 std::array<std::array<uint8_t,16>,8>q{};R v4{{4},{4}};
 void mov(uint32_t&d,uint32_t v){d=v;}
 void umov(uint32_t&d,Lane l){memcpy(&d,q[l.reg].data()+l.index*4,4);}
 void and_(uint32_t&d,uint32_t a,uint32_t b){d=a&b;}void lsl(uint32_t&d,uint32_t a,unsigned s){d=a<<s;}
 void mul(uint32_t&d,uint32_t a,uint32_t b){d=a*b;}void add(uint32_t&d,uint32_t a,uint32_t b){d=a+b;}
 void ins(Lane l,uint32_t v){memcpy(q[l.reg].data()+l.index*4,&v,4);}
 void tbl(VReg16B dst,VReg16B src,unsigned count,VReg16B ix){auto before=q;assert(count==1);
  for(unsigned i=0;i<16;++i)q[dst.reg][i]=before[ix.reg][i]<16?before[src.reg][before[ix.reg][i]]:0;
 }
};
int main(){std::mt19937 rng(28997);
for(unsigned width:{16u,32u})for(unsigned alias:{0u,6u})for(unsigned trial=0;trial<1024;++trial){
 std::array<uint32_t,8>values{},indices{},expected{},actual{};
 for(unsigned i=0;i<8;++i){values[i]=rng();indices[i]=trial<4?trial:rng();expected[i]=0;}
 if(trial==1){values[0]=0x11223344;values[1]=0xa1b2c3d4;}
 for(unsigned i=0;i<width/4;++i)expected[i]=values[(i&~3u)+(indices[i]&3)];
 Code instance;auto*code=&instance;memcpy(code->q[0].data(),values.data(),16);memcpy(code->q[1].data(),values.data()+4,16);
 memcpy(code->q[2].data(),indices.data(),16);memcpy(code->q[3].data(),indices.data()+4,16);
'''+emitter+r'''
 emit_variable_permute(VReg16B{0},VReg4S{2},VReg16B{alias});
 if(width==32)emit_variable_permute(VReg16B{1},VReg4S{3},VReg16B{alias+1});
 memcpy(actual.data(),code->q[alias].data(),16);if(width==32)memcpy(actual.data()+4,code->q[alias+1].data(),16);
 assert(actual==expected&&code->nzcv==0xabcdef);
}
}
''')
if __name__=='__main__':unittest.main()

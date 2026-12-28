"""Execute bounded PS5 AGC semantic mapping, including both SDK ABIs."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class InterpolantMappingExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_mapping_and_transactional_guest_reader(self):
        header = (ROOT / 'src/executor/ps5_desktop/agc_interpolant_mapping.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
#include <cstring>
using namespace Lsx4::Ps5Desktop;
int main() {
 std::array<unsigned char, 2048> memory{};
 auto set=[&](size_t at, auto value){std::memcpy(memory.data()+at,&value,sizeof(value));};
 bool deny=false; size_t reads=0;
 auto read=[&](uint64_t at,void* dst,size_t count){
   ++reads; if(deny || at>memory.size() || count>memory.size()-at)return false;
   std::memcpy(dst,memory.data()+at,count);return true;};
 constexpr uint64_t gs=128,ps=256,ins=512,outs=768;
 set(ps+0x30,ins);set(ps+0x50,uint32_t{3});
 set(gs+0x38,outs);set(gs+0x56,uint16_t{2});
 set(gs+0x58,uint16_t{0xbeef}); // adjacent special_sizes must not enlarge count
 set(ins,uint32_t{0x01040005}); // custom 4 components, semantic5
 set(ins+4,uint32_t{0x00410008}); // flat semantic8
 set(ins+8,uint32_t{0x30010009}); // absent semantic9, default1111
 set(outs,uint32_t{0x00010b08}); // semantic8 lives in export11, not input1
 set(outs+4,uint32_t{0x00040705}); // semantic5 in export7
 AgcInterpolantRegisters result{};
 assert(ResolveAgcInterpolants(gs,ps,false,read,result)==AgcInterpolantResult::Success);
 assert(result[0][1]==0x427 && result[1][1]==0x40b && result[2][1]==0x320);
 for(unsigned i=3;i<32;++i)assert(result[i][0]==0x191+i && result[i][1]==i);
 const auto before=result;
 deny=true;
 assert(ResolveAgcInterpolants(gs,ps,false,read,result)==AgcInterpolantResult::Unreadable);
 assert(result==before);deny=false;
 set(ps+0x50,uint32_t{33});
 assert(ResolveAgcInterpolants(gs,ps,false,read,result)==AgcInterpolantResult::Invalid);
 assert(result==before);set(ps+0x50,uint32_t{3});
 assert(ResolveAgcInterpolants(0,ps,false,read,result)==AgcInterpolantResult::Invalid);
 set(gs+0x56,uint16_t{257});
 assert(ResolveAgcInterpolants(gs,ps,false,read,result)==AgcInterpolantResult::Invalid);
 assert(result==before);
 assert(ResolveAgcInterpolants(gs,UINT64_MAX,false,read,result)==AgcInterpolantResult::Unreadable);
 // No pixel inputs is the SDK identity table, even without a GS header.
 reads=0;assert(ResolveAgcInterpolants(0,0,false,read,result)==AgcInterpolantResult::Success);
 assert(reads==0);for(unsigned i=0;i<32;++i)assert(result[i][1]==i);
 // The v2 high-half-only equation differs deliberately from v1.
 const uint32_t output=0x00200409;
 assert(AgcInterpolantValue(0xd0200009,&output,true)==0x02680304);
 assert(AgcInterpolantValue(0xd0200009,&output,false)==0x02680124);
 assert(AgcInterpolantValue(0xd0200009,nullptr,true)==0x02680320);
 // F32 passthrough/default, flat and mapping are independent of semantic ID.
 for(unsigned loc=0;loc<32;++loc){
  uint32_t o=0x00040005|(loc<<8);
  assert(AgcInterpolantValue(0x01040005,&o,false)==(loc|0x420));
  assert(AgcInterpolantValue(0x00440005,&o,true)==(loc|0x400));
  assert(AgcInterpolantValue(0x00040005,&o,false)==loc);
 }
}
''')


if __name__ == '__main__':
    unittest.main()

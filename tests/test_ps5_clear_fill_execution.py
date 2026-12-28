"""Byte-exact DCC clear expansion, no skipped surface or metadata admission."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]

class ClearFill(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_pattern_all_sizes_unaligned_edges_and_failed_output(self):
        header=(ROOT/'src/executor/ps5_desktop/agc_color_metadata.h').as_posix()
        self.execute('#include "'+header+'"\n#include <cassert>\n'+r'''
using namespace Lsx4::Ps5Desktop;
int main(){
 for(unsigned bytes=1;bytes<=16;++bytes)for(size_t count:{0u,1u,2u,3u,17u,257u,1920u*1080u}){
  std::array<uint8_t,16> texel;for(unsigned b=0;b<16;++b)texel[b]=uint8_t(b*21+11);
  std::vector<uint8_t> actual(count*bytes+3,0xae);
  assert(FillGen5ClearTexels({actual.data()+1,count*bytes},{texel.data(),bytes}));
  assert(actual.front()==0xae&&actual[actual.size()-1]==0xae&&actual[actual.size()-2]==0xae);
  for(size_t i=0;i<count*bytes;++i)assert(actual[i+1]==texel[i%bytes]);
 }
 std::array<uint8_t,31> bytes;bytes.fill(0x91);const auto old=bytes;
 assert(!FillGen5ClearTexels(bytes,{}));assert(bytes==old);
 assert(!FillGen5ClearTexels(bytes,{old.data(),17}));assert(bytes==old);
 assert(!FillGen5ClearTexels(bytes,{old.data(),2}));assert(bytes==old);
 std::array<uint8_t,18> alias{1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18};
 assert(FillGen5ClearTexels(alias,{alias.data()+5,3}));
 for(unsigned i=0;i<alias.size();++i)assert(alias[i]==uint8_t(6+i%3));
}
''')

if __name__=='__main__':unittest.main()

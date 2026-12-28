"""Execute portable position-only rect lowering, including actual Astro SPIR-V."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class RectListExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_bounded_fail_closed_and_corner_contract(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_rect_list.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <algorithm>
#include <cmath>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::vector<uint32_t> out{42}, bad{0x07230203,0x10300,0,30,0};
 assert(!LowerGen5PositionRect(bad,out) && out==std::vector<uint32_t>{42});
 bad.push_back(0);assert(!LowerGen5PositionRect(bad,out));
 bad.back()=(10u<<16)|15u;assert(!LowerGen5PositionRect(bad,out));
 // Every permutation of three axis-aligned corners must recover the fourth.
 std::array<std::array<float,4>,3> p{{{-1,-1,0,1},{1,-1,0,1},{-1,1,0,1}}};
 std::array<int,3> perm{0,1,2};
 do {
  std::array<float,4> fourth{};unsigned edges=0;
  for(unsigned i=0;i<3;++i){auto a=p[perm[i]],b=p[perm[(i+1)%3]],c=p[perm[(i+2)%3]];
   bool edge=(a[0]==b[0]&&a[1]==c[1])||(a[1]==b[1]&&a[0]==c[0]);edges+=edge;
   for(unsigned n=0;n<4;++n)fourth[n]+=a[n]*(edge?-1.0f:1.0f);
  }
  assert(edges==1 && (fourth==std::array<float,4>{1,1,0,1}));
 }while(std::next_permutation(perm.begin(),perm.end()));
}
''')

    def test_saved_actual_shader_and_official_validation(self):
        fixture=Path('F:/lsx4-astro-diagnostics-20261010/astro-wave-2c8c-stage-proof')
        shader=fixture/'vs-928e6cd00-5822673204964644339.spv'
        validator=Path('C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/27.2.12479018/shader-tools/windows-x86_64/spirv-val.exe')
        if not shader.exists() or not validator.exists():
            self.skipTest('Optional captured Astro shader/official validator absent')
        header = (ROOT/'src/executor/ps5_desktop/gen5_rect_list.h').as_posix()
        out=fixture.parent/'rect-list-actual-2c8c.spv'
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <fstream>
#include <cstdlib>
#include <cstring>
#include <iterator>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::ifstream f("'''+shader.as_posix()+r'''",std::ios::binary);
 std::vector<char> bytes((std::istreambuf_iterator<char>(f)),{});
 assert(bytes.size()%4==0);std::vector<uint32_t> words(bytes.size()/4),out;
 std::memcpy(words.data(),bytes.data(),bytes.size());auto before=words;
 assert(LowerGen5PositionRect(words,out));assert(words==before && out.size()>words.size());
 std::ofstream dest("'''+out.as_posix()+r'''",std::ios::binary);
 dest.write(reinterpret_cast<const char*>(out.data()),out.size()*4);dest.close();
 assert(std::system("\"\"'''+validator.as_posix()+r'''\" --target-env vulkan1.1 \"'''+out.as_posix()+r'''\"\"")==0);
 // Adding a global resource must not permit replaying guest side effects.
 auto at=words.begin()+5;while((at[0]&0xffff)!=54)at+=at[0]>>16;
 words.insert(at,{(4u<<16)|59u,1u,words[3]++,12u});
 std::vector<uint32_t> sentinel{42};assert(!LowerGen5PositionRect(words,sentinel));
 assert(sentinel==std::vector<uint32_t>{42});
}
''')


if __name__=='__main__':
    unittest.main()

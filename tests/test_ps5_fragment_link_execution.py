"""Run bounded actual-shader linking; no fullscreen VS substitution."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class FragmentLinkExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_missing_only_and_fail_closed(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_fragment_link.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <algorithm>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::vector<uint32_t> s{0x07230203,0x10300,0,200,0,
 (8u<<16)|15u,4,20,0x6e69616d,0,100,101,102,
 (4u<<16)|71u,100,30,0,(4u<<16)|71u,101,30,1,
 (4u<<16)|71u,102,11,41,
 (3u<<16)|22u,1,32,(4u<<16)|23u,2,1,4,
 (4u<<16)|21u,3,32,0,(4u<<16)|32u,4,1,2,(4u<<16)|32u,5,1,3,
 (4u<<16)|59u,4,100,1,(4u<<16)|59u,4,101,1,(4u<<16)|59u,5,102,1,
 (5u<<16)|54u,6,20,0,7,(4u<<16)|61u,2,103,100,
 (4u<<16)|61u,2,104,101,(4u<<16)|61u,3,105,102,(1u<<16)|56u};
 auto before=s;std::vector<uint32_t> out;
 assert(ZeroGen5UnwrittenFragmentInputs(s,1,out) && s==before);
 unsigned zero=0,written=0,builtin=0,missingvar=0;
 for(size_t at=5;at<out.size();at+=out[at]>>16){
  auto op=out[at]&0xffff;
  if(op==83 && out[at+2]==103)++zero;
  if(op==61 && out[at+3]==101)++written;
  if(op==61 && out[at+3]==102)++builtin;
  if(op==59 && out[at+2]==100 && out[at+3]==1)++missingvar;
 }
 assert(zero==1 && written==1 && builtin==1 && missingvar==0);
 assert(ZeroGen5UnwrittenFragmentInputs(s,3,out));
 std::vector<uint32_t> unchanged{42};
 assert(!ZeroGen5UnwrittenFragmentInputs(s,4,unchanged) && unchanged==std::vector<uint32_t>{42});
 s.insert(s.end()-1,{(5u<<16)|65u,4u,110u,100u,0u});
 assert(!ZeroGen5UnwrittenFragmentInputs(s,1,unchanged) && unchanged==std::vector<uint32_t>{42});
 s=before;s[5]=0;
 assert(!ZeroGen5UnwrittenFragmentInputs(s,1,unchanged));
 s=before;s[6]=0;
 assert(!ZeroGen5UnwrittenFragmentInputs(s,1,unchanged));
}
''')
        presenter=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        graphics=execution.block(presenter,'bool ExecuteVulkanGen5Graphics(')
        self.assertNotIn('VulkanFullscreenTriangleShader',graphics)
        self.assertIn('create_module(effective_pixel_spirv, pixel_module)',graphics)

    def test_actual_astro_pixel_shader_official_validation(self):
        fixture=Path('F:/lsx4-astro-diagnostics-20261010/astro-wave-2c8c-stage-proof')
        shader=fixture/'ps-500706b00-18276265285637204722.spv'
        validator=Path('C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/27.2.12479018/shader-tools/windows-x86_64/spirv-val.exe')
        if not shader.exists() or not validator.exists():
            self.skipTest('Optional captured Astro shader/official validator absent')
        header=(ROOT/'src/executor/ps5_desktop/gen5_fragment_link.h').as_posix()
        dest=fixture.parent/'fragment-link-actual.spv'
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <fstream>
#include <iterator>
#include <cstring>
#include <cstdlib>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::ifstream f("'''+shader.as_posix()+r'''",std::ios::binary);
 std::vector<char> b((std::istreambuf_iterator<char>(f)),{});
 assert(b.size()%4==0);std::vector<uint32_t> s(b.size()/4),out;
 std::memcpy(s.data(),b.data(),b.size());auto before=s;
 assert(ZeroGen5UnwrittenFragmentInputs(s,3,out) && before==s);
 std::ofstream d("'''+dest.as_posix()+r'''",std::ios::binary);
 d.write(reinterpret_cast<const char*>(out.data()),out.size()*4);d.close();
 assert(std::system("\"\"'''+validator.as_posix()+r'''\" --target-env vulkan1.1 \"'''+dest.as_posix()+r'''\"\"")==0);
}
''')


if __name__=='__main__':
    unittest.main()

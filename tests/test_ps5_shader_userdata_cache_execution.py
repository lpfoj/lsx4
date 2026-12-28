"""Execute actual runtime key loops: undeclared SGPR tails must not split variants."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class ShaderUserDataCache(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_actual_compute_and_graphics_key_prefixes(self):
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        begin = runtime.index('const auto compute_user_data_count =')
        end = runtime.index('const std::lock_guard cache_lock{', begin)
        compute = runtime[begin:end]
        begin = runtime.index('const auto declared_user_data =')
        end = runtime.index('// Vertex tables are nested guest data', begin)
        graphics = runtime[begin:end]
        header = (ROOT/'src/executor/ps5_desktop/gen5_user_data.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <algorithm>
using namespace Lsx4::Ps5Desktop;
enum {AgcComputeUserData=0,AgcComputeNumThreadX=64,AgcComputeNumThreadY,
 AgcComputeNumThreadZ,AgcComputePgmRsrc1,AgcComputePgmRsrc2};
uint64_t Compute(const std::array<uint32_t,69>& words){
 auto value=[&](uint32_t i){return words[i];};
 uint64_t shader_address=0x500123400ULL;uint32_t initiator=0;
 std::array<uint32_t,3> dimensions{5,3,1};
'''+compute+r'''
 return kernel_key;
}
uint64_t Graphics(const Gen5GraphicsUserData& user_data,uint32_t user_data_count){
 uint64_t cache_key=0x500567800ULL;
'''+graphics+r'''
 return cache_key;
}
int main(){
 for(uint32_t n=0;n<32;++n){
  std::array<uint32_t,69> words{};
  for(uint32_t i=0;i<64;++i)words[i]=i*7919+123;
  words[AgcComputePgmRsrc2]=n<<1;
  const auto key=Compute(words);
  for(uint32_t i=0;i<64;++i){auto changed=words;changed[i]^=0x13579bdf;
   assert((Compute(changed)==key)==(i>=n));}
  for(uint32_t r=64;r<69;++r){auto changed=words;changed[r]^=0x100;
   assert(Compute(changed)!=key);}
 }
 for(uint32_t n=0;n<=32;++n){
  Gen5GraphicsUserData words{};
  for(uint32_t i=0;i<32;++i)words[i]=i*8171+551;
  auto key=Graphics(words,n);
  for(uint32_t i=0;i<32;++i){auto changed=words;changed[i]^=0x87654321;
   assert((Graphics(changed,n)==key)==(i>=n));}
  auto view=Gen5DeclaredUserData(words,n);assert(view.size()==n);
  std::array<uint32_t,64> request{};std::copy(view.begin(),view.end(),request.begin());
  for(uint32_t i=0;i<64;++i)assert(request[i]==(i<n?words[i]:0));
 }
 Gen5GraphicsUserData bank{};
 assert(Gen5DeclaredUserData(bank,33).empty());
 assert(Gen5DeclaredUserData(bank,UINT32_MAX).empty());
}
''')

    def test_compile_consumers_share_the_declared_boundary_and_validation_stays(self):
        compiler = (ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text()
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertIn('offset + descriptor.dword_count <=\n                     options.user_data_count;', compiler)
        self.assertIn('options.user_data_count = std::min<std::uint32_t>', compiler)
        self.assertIn('index < compute_user_data_count;', runtime)
        self.assertIn('declared_user_data.begin(), declared_user_data.end(),', runtime)
        self.assertLess(runtime.index('if (user_data_count > user_data.size())'),
                        runtime.index('Gen5DeclaredUserData(user_data, user_data_count)'))
        self.assertEqual(runtime.count('dependencies.Matches(shader_code,'),2)
        self.assertEqual(runtime.count('ShaderCompileDependencies::Capture captured_reads{'),2)


if __name__ == '__main__': unittest.main()

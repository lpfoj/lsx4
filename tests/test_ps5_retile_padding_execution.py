"""Full-byte oracle for initialized padding + completely regenerated native texels."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class RetilePadding(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_production_bytes_padding_canaries_and_rank_refusal(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        pattern=execution.block(source,'bool GetGen5SwizzlePattern(')
        pattern=pattern.replace('bool GetGen5SwizzlePattern(', 'bool OriginalPattern(',1)
        header=(ROOT/'src/executor/ps5_desktop/agc_video_scanout.h').as_posix()
        wrapper=r'''
bool bad_rank=false;
bool GetGen5SwizzlePattern(unsigned m,unsigned b,std::array<uint32_t,16>& x,
 std::array<uint32_t,16>& y,unsigned& bits,unsigned& block,bool native=false){
 bool ok=OriginalPattern(m,b,x,y,bits,block,native);
 if(bad_rank)x.fill(0);return ok;
}
'''
        functions='\n'.join(execution.block(source,n) for n in
            ('bool TransformGen5GuestImage(', 'bool InitializeGen5RetilePadding('))
        self.execute('#include "'+header+'"\n#include <vector>\n#include <cassert>\n'
            'inline int __builtin_ctz(unsigned x){return std::countr_zero(x);}\n'
            'inline int __builtin_popcount(unsigned x){return std::popcount(x);}\n'
            'using namespace Lsx4::Ps5Desktop;\n'+pattern+wrapper+functions+r'''
int main(){
 for(unsigned mode:{24u,27u})for(unsigned bytes:{1u,2u,4u,8u,16u})
 for(auto shape:{std::pair{1u,1u},std::pair{127u,129u},std::pair{256u,256u},
                 std::pair{513u,257u},std::pair{960u,540u},std::pair{2432u,1368u}}){
  auto [w,h]=shape;unsigned bits{},block{};std::array<uint32_t,16>x{},y{};
  assert(GetGen5SwizzlePattern(mode,bytes,x,y,bits,block,true));
  unsigned n=std::countr_zero(block/bytes),bw=1u<<((n+1)/2),bh=1u<<(n/2);
  size_t guest=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*block;
  for(bool zero:{false,true}){
   std::vector<uint8_t> input(size_t(w)*h*bytes);
   uint32_t state=179;for(auto& v:input){state=state*1664525u+1013904223u;v=zero?0:uint8_t(state>>24);}
   std::vector<uint8_t> actual(guest+13,0xa7),expected=actual;
   auto dst=std::span(actual).subspan(5,guest),ref=std::span(expected).subspan(5,guest);
   std::fill(ref.begin(),ref.end(),0);
   assert(TransformGen5GuestImage(false,input,ref,mode,w,h,bytes,true));
   assert(InitializeGen5RetilePadding(dst,mode,w,h,bytes,true));
   assert(TransformGen5GuestImage(false,input,dst,mode,w,h,bytes,true,0,false,true,true,true));
   assert(actual==expected); // ALL active bytes, macro padding and outer canaries
   const auto before=actual;
   assert(!InitializeGen5RetilePadding(dst,mode,w,h,bytes,false));assert(actual==before);
   assert(!InitializeGen5RetilePadding(dst.first(guest-1),mode,w,h,bytes,true));assert(actual==before);
   bad_rank=true;assert(!InitializeGen5RetilePadding(dst,mode,w,h,bytes,true));assert(actual==before);bad_rank=false;
  }
 }
 std::vector<uint8_t> small(65536,0x91);auto before=small;
 for(unsigned mode:{0u,9u,23u,28u})assert(!InitializeGen5RetilePadding(small,mode,128,128,4,true));
 assert(!InitializeGen5RetilePadding(small,24,0,128,4,true));
 assert(!InitializeGen5RetilePadding(small,24,128,128,3,true));assert(small==before);
}
''')
    def test_fail_closed_producer_and_publication_order(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(source,'bool ExecuteVulkanGen5ComputeImages(')
        for gate in ('native_ps5_layout && presenter.retile_padding_diagnostic',
                     'guest.depth==1u && native.guest_size==native.guest_slice_size',
                     'padding_lease.GenerateAll(', 'if(!initialized)std::memset(data,0,size)',
                     'completed=padding_lease.Bytes();', 'transformed && write_bytes('):
            self.assertIn(gate,body)
        self.assertLess(body.index('SubmitCommandBuffersAndRetire('),body.index('padding_lease.GenerateAll('))
        self.assertLess(body.index('padding_lease.GenerateAll('),body.index('publication, completed.size()'))
        self.assertNotIn('retile_padding',(ROOT/'src/executor/native_runtime_api.cpp').read_text())
if __name__=='__main__':unittest.main()

"""Exercise native mip backing offsets and uploads using the production helpers."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT / 'src/executor/ps5_desktop/agc_sampled_mip_zero.h').as_posix()
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'

class SampledMipZero(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_captured_bc7_chain_and_linear_tail_layouts(self):
        self.execute('#include "'+HEADER+'"\n#include <cassert>\nusing namespace Lsx4::Ps5Desktop;\n'+r'''
int main(){
 AgcSampledMipZero p;
 // Captured Astro 1600x256 BC7, max_mip=10, tile9: block dimensions 400x64.
 assert(PlanAgcSampledMipZero(400,64,16,11,9,p));
 assert(p.offset==0x80000 && p.bytes==0x70000 && p.total_bytes==0xf0000);
 assert(p.decode_width==400 && p.decode_height==64 && p.x==0);
 // MaxMip determines backing even if the sampled view exposes only level zero.
 assert(PlanAgcSampledMipZero(400,64,16,1,9,p));
 assert(p.offset==0 && p.total_bytes==0x70000);
 assert(PlanAgcSampledMipZero(13,7,4,4,0,p));
 assert(p.offset==1792 && p.bytes==1792 && p.total_bytes==3584);
 for(unsigned tile:{5u,9u,24u,27u})for(unsigned bytes:{1u,2u,4u,8u,16u}){
  if(tile==24 && bytes==16)continue;
  assert(PlanAgcSampledMipZero(2,2,bytes,2,tile,p));
  assert(p.offset==0 && p.bytes==(tile==5?4096:65536) && p.x==p.decode_width/2);
  assert(p.total_bytes==p.bytes);
 }
 p.total_bytes=123;
 assert(!PlanAgcSampledMipZero(0,64,16,11,9,p) && p.total_bytes==123);
 assert(!PlanAgcSampledMipZero(400,64,3,11,9,p));
 assert(!PlanAgcSampledMipZero(400,64,16,17,9,p));
 assert(!PlanAgcSampledMipZero(400,64,16,11,17,p));
 assert(!PlanAgcSampledMipZero(8192,8192,16,14,9,p)); // admission budget
}
''')

    def test_native_readonly_gate_and_descriptor_bounds(self):
        binding=(ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.h').as_posix()
        self.execute('#include "'+HEADER+'"\n#include "'+binding+'"\n#include <cassert>\nusing namespace Lsx4::Ps5Desktop;\n'+r'''
int main(){
 Gen5ImageBinding i;i.type=9;i.depth=1;i.read=true;i.tile_mode=9;
 i.guest_address=0x11766f0000ull;i.descriptor_dword_count=8;
 i.descriptor={0x11766f00,0xcb600000,0x003fc18f,0x909a0fac,0,0xa0,0,0};
 AgcSampledMipZero p;
 assert(PrepareAgcSampledMipZero(i,true,400,64,16,p)&&p.active&&p.offset==0x80000);
 assert(PrepareAgcSampledMipZero(i,false,400,64,16,p)&&!p.active);
 i.written=true;assert(PrepareAgcSampledMipZero(i,true,400,64,16,p)&&!p.active);i.written=false;
 i.atomic=true;assert(PrepareAgcSampledMipZero(i,true,400,64,16,p)&&!p.active);i.atomic=false;
 i.descriptor[3]|=0x1000;assert(!PrepareAgcSampledMipZero(i,true,400,64,16,p));
 i.descriptor[3]&=~0xf000u;i.descriptor[3]|=0xf0000;assert(!PrepareAgcSampledMipZero(i,true,400,64,16,p));
 i.descriptor[3]=0x909a0fac;i.guest_address=UINT64_MAX-0x10000;
 assert(!PrepareAgcSampledMipZero(i,true,400,64,16,p));
}
''')

    def test_actual_upload_preserves_tail_and_other_mips_and_rejects_short_inputs(self):
        source=SOURCE.read_text()
        helpers='\n'.join(execution.block(source,s) for s in [
            'bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage(', 'bool UploadAgcSampledMipZero('])
        swizzle=(ROOT/'src/executor/ps5_desktop/agc_native_swizzle.h').as_posix()
        self.execute('#include "'+HEADER+'"\n#include "'+swizzle+'"\n#include <vector>\n#include <cassert>\n'
            'inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}\n'
            'inline int __builtin_popcount(unsigned v){return std::popcount(v);}\n'
            'using namespace Lsx4::Ps5Desktop;\n'+helpers+r'''
int main(){
 for(unsigned tile:{0u,5u,9u,24u,27u})for(unsigned bytes:{1u,2u,4u,8u,16u})
 for(auto shape:{std::pair{2u,2u},std::pair{400u,64u}}){
  if(tile==24 && bytes==16)continue;
  auto [w,h]=shape; AgcSampledMipZero p;assert(PlanAgcSampledMipZero(w,h,bytes,6,tile,p));
  std::vector<uint8_t> backing(p.total_bytes,0xcd), expanded(size_t(p.decode_width)*p.decode_height*bytes,0xa7);
  std::vector<uint8_t> expected(size_t(w)*h*bytes), actual(expected.size()+16,0x6e);
  for(size_t n=0;n<expected.size();++n)expected[n]=uint8_t((n*13)^(n>>7));
  for(unsigned y=0;y<h;++y)std::memcpy(expanded.data()+(size_t(y+p.y)*p.decode_width+p.x)*bytes,
      expected.data()+size_t(y)*w*bytes,size_t(w)*bytes);
  assert(TransformGen5GuestImage(false,expanded,std::span(backing).subspan(p.offset,p.bytes),tile,
      p.decode_width,p.decode_height,bytes,true));
  auto original=backing;
  assert(UploadAgcSampledMipZero(p,backing,std::span(actual).first(expected.size()),tile,w,h,bytes));
  assert(std::equal(expected.begin(),expected.end(),actual.begin()) && backing==original);
  for(size_t n=expected.size();n<actual.size();++n)assert(actual[n]==0x6e);
  auto before=actual;
  assert(!UploadAgcSampledMipZero(p,std::span(backing).first(p.offset+p.bytes-1),actual,tile,w,h,bytes));
  assert(actual==before && backing==original);
  assert(!UploadAgcSampledMipZero(p,backing,std::span(actual).first(expected.size()-1),tile,w,h,bytes));
  assert(actual==before);
 }
}
''')

    def test_both_native_consumers_use_layout_before_admission_and_alias_checks(self):
        source=SOURCE.read_text()
        for name,gate in [('bool ExecuteVulkanGen5ComputeImages(','native_ps5_layout'),
                          ('bool ExecuteVulkanGen5Graphics(','draw.native_raster_domain')]:
            body=execution.block(source,name)
            self.assertIn('PrepareAgcSampledMipZero(guest,'+gate,body)
            self.assertIn('UploadAgcSampledMipZero(native.sampled_mip_zero,',body)
            self.assertLess(body.index('PrepareAgcSampledMipZero('),body.index('if (native.guest_size == 0u'))
            self.assertIn('static_cast<std::size_t>(native.sampled_mip_zero.total_bytes)',body)

if __name__=='__main__': unittest.main()

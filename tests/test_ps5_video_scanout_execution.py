"""Production native scanout, byte vs word addressing, exact VideoOut formats."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
HEADER=(ROOT/'src/executor/ps5_desktop/agc_video_scanout.h').as_posix()
class Scanout(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_independent_non_rb_scanout_reference_and_slice_bits(self):
        self.execute('#include "'+HEADER+'"\n#include <cassert>\n'+r'''
using namespace Lsx4::Ps5Desktop;
// Independent scalar scanout equation from pinned Gen5 translator ColorTargetLayout,
// not a round-trip through the production writer.
unsigned reference(unsigned x,unsigned y){
 return ((y<<4)&0x70)^((y<<5)&0xf00)^((y<<9)&0x1000)^((y<<8)&0x4000)^
        ((x<<2)&0xc)^((x<<5)&0x380)^((x<<4)&0x400)^((x<<6)&0x800)^((x<<9)&0xa000);
}
int main(){
 for(unsigned y=0;y<300;++y)for(unsigned x=0;x<400;++x)
  assert(AgcVideoOut32ByteOffset(400,x,y)==((y/128)*4u+x/128)*65536u+reference(x%128,y%128));
 for(unsigned mode:{24u,27u})for(unsigned bytes:{1u,2u,4u,8u,16u}){
  auto e=AgcNativeSwizzleEquation(mode,bytes);assert(e);
  assert(AgcNativeSwizzleTerm(*e,1,24)==2048u);
  assert(AgcNativeSwizzleTerm(*e,2,24)==1024u);
  assert(AgcNativeSwizzleTerm(*e,4,24)==512u);
  assert(AgcNativeSwizzleTerm(*e,8,24)==256u);
 }
 auto z=AgcNativeSwizzleEquation(24,4);assert(AgcNativeSwizzleTerm(*z,1,0)==4);
 assert(AgcNativeSwizzleTerm(*z,2,0)==16&&AgcNativeSwizzleTerm(*z,4,0)==64);
 assert(AgcNativeSwizzleTerm(*z,1,12)==8&&AgcNativeSwizzleTerm(*z,2,12)==32);
 assert(!AgcNativeSwizzleEquation(27,0)&&!AgcNativeSwizzleEquation(24,3));
 assert(!AgcNativeSwizzleEquation(25,4)&&!AgcNativeSwizzleEquation(27,32));
}
''')
    def test_native_all_element_sizes_layers_and_legacy_isolation(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        helpers=execution.block(source,'bool GetGen5SwizzlePattern(')+'\n'+execution.block(source,'bool TransformGen5GuestImage(')
        self.execute('#include "'+HEADER+'"\n#include <vector>\n#include <cassert>\n'
                     'inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}\n'
                     'inline int __builtin_popcount(unsigned v){return std::popcount(v);}\n'
                     'using namespace Lsx4::Ps5Desktop;\n'+helpers+r'''
int main(){
 for(unsigned mode:{24u,27u})for(unsigned bytes:{1u,2u,4u,8u,16u}){
  unsigned n=std::countr_zero(65536u/bytes),bw=1u<<((n+1)/2),bh=1u<<(n/2);
  unsigned w=bw+17,h=bh+9;std::vector<uint8_t> linear(w*h*bytes),out(linear.size());
  for(size_t i=0;i<linear.size();++i)linear[i]=uint8_t((i*19)^(i>>8));
  for(unsigned slice:{0u,1u,2u,4u,8u}){
   std::vector<uint8_t> tiled(4u*65536u,0x5a);std::vector<bool> seen(65536u/bytes);
   auto&e=*AgcNativeSwizzleEquation(mode,bytes);
   for(unsigned y=0;y<bh;++y)for(unsigned x=0;x<bw;++x){
    auto a=AgcNativeSwizzleTerm(e,x,0)^AgcNativeSwizzleTerm(e,y,12)^AgcNativeSwizzleTerm(e,slice,24);
    assert(a<65536u&&a%bytes==0&&!seen[a/bytes]);seen[a/bytes]=true;
   }
   assert(TransformGen5GuestImage(false,linear,tiled,mode,w,h,bytes,true,slice));
   assert(TransformGen5GuestImage(true,tiled,out,mode,w,h,bytes,true,slice)&&out==linear);
   auto before=out;assert(!TransformGen5GuestImage(true,{tiled.data(),tiled.size()-1},out,mode,w,h,bytes,true,slice)&&out==before);
  }
 }
 std::array<uint32_t,16> x{},y{},explicit_x{},explicit_y{};unsigned bits,block;
 assert(GetGen5SwizzlePattern(27,4,x,y,bits,block));
 assert(GetGen5SwizzlePattern(27,4,explicit_x,explicit_y,bits,block,false)&&x==explicit_x&&y==explicit_y);
 assert(x[8]==128&&y[8]==144); // exact historical RB+ default retained
 assert(GetGen5SwizzlePattern(27,4,explicit_x,explicit_y,bits,block,true)&&explicit_x[8]==8&&explicit_y[8]==8);
}
''')
    def test_exact_formats_offsets_and_atomic_invalid_input(self):
        self.execute('#include "'+HEADER+'"\n'+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main(){
 assert(AgcVideoOut32ByteOffset(256,1,0)==4);
 assert(AgcVideoOut32ByteOffset(256,0,1)==16);
 assert(AgcVideoOut32ByteOffset(256,2,0)==8);
 assert(AgcVideoOut32ByteOffset(256,128,0)==65536u);
 assert(AgcVideoOut32StorageBytes(3840,2160)==30u*17u*65536u);
 assert(!AgcVideoOut32StorageBytes(8193,1));
 uint32_t out=123;
 assert(ConvertAgcVideoOut32Texel(0xaabbccdd,0x8000000022000000ull,out)&&out==0xaabbccdd);
 assert(ConvertAgcVideoOut32Texel(0xaabbccdd,0x8000000000000000ull,out)&&out==0xaaddccbb);
 assert(ConvertAgcVideoOut32Texel(0xc00003ff,0x8100000022000000ull,out)&&out==0xff0000ff);
 assert(ConvertAgcVideoOut32Texel(0xc00003ff,0x8100000000000000ull,out)&&out==0xffff0000);
 assert(ConvertAgcVideoOut32Texel(0xfff00000,0x8100000000000000ull,out)&&out==0xff0000ff);
 assert(!ConvertAgcVideoOut32Texel(0,0xc001000600000000ull,out)&&out==0xff0000ff);
 constexpr uint32_t w=257,h=129;std::vector<uint8_t> tiled(AgcVideoOut32StorageBytes(w,h),0x11),rgba(w*h*4,0x33);
 for(uint32_t y=0;y<h;++y)for(uint32_t x=0;x<w;++x){
  uint32_t v=0xff000000u|(x&255u)|((y&255u)<<8u)|(((x^y)&255u)<<16u);
  auto offset=AgcVideoOut32ByteOffset(w,x,y);assert(offset+4<=tiled.size());
  std::memcpy(tiled.data()+offset,&v,4);
 }
 assert(DecodeAgcVideoOut32Rgba(tiled,rgba,w,h,0x8000000022000000ull));
 for(uint32_t y=0;y<h;++y)for(uint32_t x=0;x<w;++x){
  uint32_t v;std::memcpy(&v,rgba.data()+(y*w+x)*4,4);
  assert(v==(0xff000000u|(x&255u)|((y&255u)<<8u)|(((x^y)&255u)<<16u)));
 }
 auto before=rgba;
 assert(!DecodeAgcVideoOut32Rgba({tiled.data(),tiled.size()-1},rgba,w,h,0x8000000022000000ull)&&rgba==before);
 assert(!DecodeAgcVideoOut32Rgba(tiled,rgba,w,h,1)&&rgba==before);
}
''')
    def test_full_equation_matches_native_attachment_bytes(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        helpers=execution.block(source,'bool GetGen5SwizzlePattern(')+'\n'+execution.block(source,'bool TransformGen5GuestImage(')
        self.execute('#include "'+HEADER+'"\n#include <vector>\n#include <cassert>\n'
                     'inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}\n'
                     'inline int __builtin_popcount(unsigned v){return std::popcount(v);}\n'
                     'using namespace Lsx4::Ps5Desktop;\n'+helpers+r'''
using namespace Lsx4::Ps5Desktop;
int main(){
 for(auto shape:{std::pair{257u,129u},std::pair{128u,128u},std::pair{1920u,1080u}}){
  auto [w,h]=shape;std::vector<uint8_t> linear(w*h*4),tiled(AgcVideoOut32StorageBytes(w,h)),out(linear.size());
  for(size_t i=0;i<linear.size();++i)linear[i]=uint8_t((i*17u)^(i>>7u));
  assert(TransformGen5GuestImage(false,linear,tiled,27,w,h,4,true));
  assert(DecodeAgcVideoOut32Rgba(tiled,out,w,h,0x8000000022000000ull));assert(out==linear);
 }
}
''')
    def test_native_only_real_consumer_legacy_path_unchanged(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        read=execution.block(source,'bool TryReadGuestPresenterRgba(')
        flip=execution.block(source,'void ObserveAgcFlip(')
        self.assertIn('if (texture.native_video_pixel_format)',read)
        self.assertIn('DecodeAgcVideoOut32Rgba(',read)
        self.assertIn('(x_terms[x] ^ y_term)',read)
        gate=execution.block(flip,'if (UseFullGen5Graphics())')
        self.assertIn('presenter.tile_mode=27u',gate)
        self.assertIn('presenter.native_video_pixel_format=port.pixel_format',gate)
        self.assertIn('AgcVideoOut32Format(port.pixel_format)',gate)
if __name__=='__main__':unittest.main()

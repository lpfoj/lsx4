"""Compare PS5 readback materialization with a byte-at-a-time address oracle."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class MappedReadback(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_all_sizes_layouts_slices_unaligned_spans_and_padding(self):
        source = SOURCE.read_text()
        helpers = execution.block(source, 'bool GetGen5SwizzlePattern(') + '\n' + execution.block(source, 'bool TransformGen5GuestImage(')
        helpers = helpers.replace(
            'const auto copy_texels = [&]<std::size_t Bytes, std::size_t CopyBytes>() {',
            'const auto copy_texels = [&]<std::size_t Bytes, std::size_t CopyBytes>() { '
            'selected_copy_bytes = CopyBytes;')
        header = (ROOT / 'src/executor/ps5_desktop/agc_video_scanout.h').as_posix()
        self.execute('#include "' + header + '"\n#include <vector>\n#include <cassert>\n'
            'unsigned selected_copy_bytes=0;\n'
            'inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}\n'
            'inline int __builtin_popcount(unsigned v){return std::popcount(v);}\n'
            'using namespace Lsx4::Ps5Desktop;\n' + helpers + r'''
void reference(bool to, std::span<const uint8_t> src, std::span<uint8_t> dst,
               unsigned mode, unsigned w, unsigned h, unsigned bytes, bool native, unsigned slice) {
    std::array<uint32_t,16> xm{},ym{}; unsigned bits{},block{};
    if(mode) assert(GetGen5SwizzlePattern(mode,bytes,xm,ym,bits,block,native));
    auto n=mode?std::countr_zero(block/bytes):0;
    unsigned bw=1u<<((n+1)/2), bh=1u<<(n/2);
    const auto* equation=native?AgcNativeSwizzleEquation(mode,bytes):nullptr;
    for(unsigned y=0;y<h;++y)for(unsigned x=0;x<w;++x){
        size_t guest=((size_t(w)*bytes+255)&~size_t(255))*y+x*bytes;
        if(mode){
            unsigned offset=equation?AgcNativeSwizzleTerm(*equation,slice,24):0;
            for(unsigned bit=0;bit<bits;++bit)
                offset^=((std::popcount(x&xm[bit])+std::popcount(y&ym[bit]))&1u)<<bit;
            guest=((size_t(y)/bh)*((w+bw-1)/bw)+x/bw)*block+offset;
        }
        const size_t linear=(size_t(y)*w+x)*bytes;
        for(unsigned byte=0;byte<bytes;++byte)
            dst[(to?linear:guest)+byte]=src[(to?guest:linear)+byte];
    }
}
int main(){
 for(unsigned mode:{0u,5u,9u,24u,27u})for(unsigned bytes:{1u,2u,4u,8u,16u})
 for(bool native:{false,true})for(unsigned slice:{0u,1u,8u})
 for(auto shape:{std::pair{1u,3u},std::pair{2u,3u},std::pair{3u,3u},
                std::pair{7u,3u},std::pair{8u,3u},std::pair{9u,3u},
                std::pair{15u,3u},std::pair{16u,3u},std::pair{17u,3u},
                std::pair{13u,7u},std::pair{257u,129u},std::pair{1025u,17u}}){
  auto [w,h]=shape; size_t linear=size_t(w)*h*bytes;
  size_t guest=((size_t(w)*bytes+255)&~size_t(255))*h;
  if(mode){std::array<uint32_t,16> x{},y{};unsigned bits{},block{};
   assert(GetGen5SwizzlePattern(mode,bytes,x,y,bits,block,native));
   unsigned n=std::countr_zero(block/bytes),bw=1u<<((n+1)/2),bh=1u<<(n/2);
   guest=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*block;}
  for(bool to:{false,true})for(bool materialize:{false,true}){
   std::vector<uint8_t> src((to?guest:linear)+19), actual((to?linear:guest)+19,0xA7), expected=actual;
   for(size_t i=0;i<src.size();++i)src[i]=uint8_t((i*13)^(i>>7));
   auto input=std::span<const uint8_t>(src).subspan(3,to?guest:linear);
   auto output=std::span<uint8_t>(actual).subspan(5,to?linear:guest);
   reference(to,input,std::span<uint8_t>(expected).subspan(5,to?linear:guest),mode,w,h,bytes,native,slice);
   assert(TransformGen5GuestImage(to,input,output,mode,w,h,bytes,native,slice,materialize));
   assert(actual==expected); // includes padding + guards outside unaligned spans
   if(native&&mode==24&&bytes<4)assert(selected_copy_bytes==bytes*2);
   auto before=actual;
   assert(!TransformGen5GuestImage(to,input.first(input.size()-1),output,mode,w,h,bytes,native,slice,materialize));
   assert(actual==before);
   assert(!TransformGen5GuestImage(to,input,output.first(output.size()-1),mode,w,h,bytes,native,slice,materialize));
   assert(actual==before);
  }
 }
}
''')

    def test_mapped_reads_stay_after_gpu_retirement(self):
        graphics = execution.block(SOURCE.read_text(), 'bool ExecuteVulkanGen5Graphics(')
        retired = graphics.index('result = SubmitCommandBuffersAndRetire(')
        outputs = graphics[retired:]
        self.assertIn('if (result != VK_SUCCESS)', outputs)
        self.assertIn('buffer.memory, &buffer.cached_readback', graphics)
        self.assertIn('using NativeBuffer=Gen5ReusableHostBuffer;', graphics)
        self.assertIn('cached_readback', execution.block(SOURCE.read_text(), 'struct Gen5ReusableHostBuffer'))



        self.assertEqual(graphics.count('!staging.cached_readback'), 3)
        for route in ['draw.native_raster_domain,0u,!staging.cached_readback)',
                      '0u,!staging.cached_readback,true,true,false,',
                      'draw.native_raster_domain, slice,!staging.cached_readback,true,true,false,']:
            self.assertIn(route, outputs)
            self.assertNotIn(route, graphics[:retired])

    def test_primary_snapshot_lease_preserves_bytes_padding_and_other_targets(self):
        graphics = execution.block(SOURCE.read_text(), 'bool ExecuteVulkanGen5Graphics(')
        start=graphics.index('std::vector<std::uint8_t> legacy_tiled(')
        end=graphics.index('auto copied = true;',start)
        declaration=graphics[start:end]
        self.assertIn('static_cast<std::span<std::uint8_t>>(color_snapshots[primary_slot])',declaration)
        tail = graphics[end:]
        self.assertNotIn('color_snapshots[primary_slot]', tail)
        self.assertIn('slot!=primary_slot', tail)
        header=(ROOT/'src/executor/ps5_desktop/gen5_attachment_snapshot.h').as_posix()
        self.execute('#include "'+header+'"\n#include <array>\n#include <vector>\n#include <cstdint>\n#include <algorithm>\n'
                     '#include <cassert>\n#include <utility>\nint main(){\n'
                     'using namespace Lsx4::Ps5Desktop;\n'
                     'for(bool reuse:{false,true})for(bool native_colors:{false,true})for(unsigned primary_slot:{0u,3u,7u}){\n'
                     'Gen5AttachmentSnapshotPool pool(8192,8);\n'
                     'std::array<Gen5AttachmentSnapshot,8> color_snapshots;\n'
                     'std::array<std::vector<uint8_t>,8> before;\n'
                     'for(unsigned s=0;s<8;++s){before[s].resize(513);\n'
                     'for(unsigned i=0;i<513;++i)before[s][i]=uint8_t(i+s);\n'
                     'assert(color_snapshots[s].Read(reuse?&pool:nullptr,513,[&](void* p,size_t n){\n'
                     'std::copy_n(before[s].data(),n,static_cast<uint8_t*>(p));return true;}));}\n'
                     'auto* ptr=color_snapshots[primary_slot].data();\n'
                     'struct {size_t guest_size=513;} target;\n' + declaration + '\n'
                     'if(native_colors){assert(std::ranges::equal(tiled,before[primary_slot]));assert(tiled.data()==ptr);}\n'
                     'else assert(std::ranges::equal(tiled,std::vector<uint8_t>(513,0)));\n'
                     'for(unsigned s=0;s<8;++s)\n'
                     'assert(std::ranges::equal(std::span<const uint8_t>(color_snapshots[s]),before[s]));\n'
                     '}}\n')


if __name__ == '__main__':
    unittest.main()

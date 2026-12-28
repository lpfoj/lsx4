"""Byte-exact zero fast path versus the unchanged production swizzle path."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class ZeroSwizzle(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_full_span_mutations_slices_padding_and_short_reads(self):
        source = SOURCE.read_text()
        functions = '\n'.join(execution.block(source, name) for name in (
            'bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage('))
        header = (ROOT / 'src/executor/ps5_desktop/agc_video_scanout.h').as_posix()
        self.execute('#include "' + header + '"\n#include <vector>\n#include <cassert>\n'
            'inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}\n'
            'inline int __builtin_popcount(unsigned v){return std::popcount(v);}\n'
            'using namespace Lsx4::Ps5Desktop;\n' + functions + r'''
int main() {
 for(unsigned mode:{5u,9u,24u,27u}) for(unsigned bytes:{1u,2u,4u,8u,16u})
 for(bool native:{false,true}) for(unsigned slice:{0u,1u,8u,63u})
 for(auto shape:{std::pair{65u,67u},std::pair{257u,129u}}) {
  auto [w,h]=shape; const size_t linear=size_t(w)*h*bytes;
  std::array<uint32_t,16> xm{},ym{}; unsigned bits{},block{};
  assert(GetGen5SwizzlePattern(mode,bytes,xm,ym,bits,block,native));
  unsigned n=std::countr_zero(block/bytes), bw=1u<<((n+1)/2), bh=1u<<(n/2);
  const size_t guest=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*block;
  for(bool to:{false,true}) for(bool dirty_padding:{false,true}) {
   const auto in_size=to?guest:linear, out_size=to?linear:guest;
   std::vector<uint8_t> input(in_size+19,0), actual(out_size+19,0xC7), expected=actual;
   auto src=std::span<const uint8_t>(input).subspan(3,in_size);
   auto dst=std::span<uint8_t>(actual).subspan(5,out_size);
   auto ref=std::span<uint8_t>(expected).subspan(5,out_size);
   if(!dirty_padding) { std::fill(dst.begin(),dst.end(),0); std::fill(ref.begin(),ref.end(),0); }
   assert(TransformGen5GuestImage(to,src,dst,mode,w,h,bytes,native,slice,false,true));
   assert(TransformGen5GuestImage(to,src,ref,mode,w,h,bytes,native,slice,false,false));
   assert(actual==expected); // preserves dirty edge padding and outer canaries
   // Mutation at every relevant scan boundary must defeat the all-zero proof.
   for(size_t offset:{size_t(0),size_t(15),size_t(16),size_t(31),in_size/2,in_size-1}) {
    input[offset+3]=0x83;
    std::fill(dst.begin(),dst.end(),dirty_padding?0xC7:0);
    std::fill(ref.begin(),ref.end(),dirty_padding?0xC7:0);
    assert(TransformGen5GuestImage(to,src,dst,mode,w,h,bytes,native,slice,false,true));
    assert(TransformGen5GuestImage(to,src,ref,mode,w,h,bytes,native,slice,false,false));
    assert(actual==expected);
    input[offset+3]=0;
   }
   const auto before=actual;
   assert(!TransformGen5GuestImage(to,src.first(in_size-1),dst,mode,w,h,bytes,native,slice));
   assert(actual==before);
   assert(!TransformGen5GuestImage(to,src,dst.first(out_size-1),mode,w,h,bytes,native,slice));
   assert(actual==before);
  }
 }
}
''')


if __name__ == '__main__':
    unittest.main()

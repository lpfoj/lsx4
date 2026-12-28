"""Native Gen5 locality traversal versus row-major, preserving every output byte."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class SwizzleTraversal(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_gates_edges_slices_padding_short_spans_and_readback(self):
        source = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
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
 for(auto shape:{std::pair{0u,0u},std::pair{13u,7u},std::pair{511u,129u},
                 std::pair{512u,127u},std::pair{512u,128u},std::pair{513u,129u},
                 std::pair{1025u,259u}}) {
  auto [w,h]=shape; const size_t linear=size_t(w)*h*bytes;
  std::array<uint32_t,16> xm{},ym{}; unsigned bits{},block{};
  assert(GetGen5SwizzlePattern(mode,bytes,xm,ym,bits,block,native));
  unsigned n=std::countr_zero(block/bytes), bw=1u<<((n+1)/2), bh=1u<<(n/2);
  const size_t guest=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*block;
  for(bool to:{false,true}) for(bool readback:{false,true}) for(bool wide:{false,true}) {
   const auto in_size=to?guest:linear, out_size=to?linear:guest;
   std::vector<uint8_t> input(in_size+19), actual(out_size+19,0xC7), expected=actual;
   uint32_t state=0x137u;
   for(auto& value:input){ state=state*1664525u+1013904223u;value=uint8_t(state>>24); }
   auto src=std::span<const uint8_t>(input).subspan(3,in_size);
   auto dst=std::span<uint8_t>(actual).subspan(5,out_size);
   auto ref=std::span<uint8_t>(expected).subspan(5,out_size);
   assert(TransformGen5GuestImage(to,src,dst,mode,w,h,bytes,native,slice,readback,false,true,false,wide));
   assert(TransformGen5GuestImage(to,src,ref,mode,w,h,bytes,native,slice,readback,false,false));
   assert(actual==expected); // includes dirty tile padding and unaligned canaries
   const auto before=actual;
   if(in_size) {
    assert(!TransformGen5GuestImage(to,src.first(in_size-1),dst,mode,w,h,bytes,native,slice,readback,false,true,false,wide));
    assert(actual==before);
   }
   if(out_size) {
    assert(!TransformGen5GuestImage(to,src,dst.first(out_size-1),mode,w,h,bytes,native,slice,readback,false,true,false,wide));
    assert(actual==before);
   }
  }
 }
}
''')
        self.assertIn('cache_local_traversal && native_ps5_layout &&', functions)
        self.assertIn('wide_cache_local_traversal && (Bytes == 8u || Bytes == 16u)', functions)
        self.assertIn('width >= 512u && height >= 128u', functions)
        self.assertIn('const bool wide_cache_local_traversal = false', functions)


if __name__ == '__main__':
    unittest.main()

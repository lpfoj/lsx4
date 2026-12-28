"""Execute the production page-coverage validator, preserving byte ownership."""
from pathlib import Path
import unittest
from test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]

class GpuLedgerPageCoverage(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_sparse_page_coverage_and_missing_authority(self):
        text = (ROOT/'funnel-arm/src/video_core/buffer_cache/range_set.h').read_text()
        method = block(text, 'bool CoversEveryPage(')
        self.execute(r'''
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <limits>
#include <utility>
#include <vector>
using u64=uint64_t; using VAddr=u64;
struct Ledger {
 std::vector<std::pair<VAddr,VAddr>> spans;
 template<class F> void ForEachInRange(VAddr base,u64 size,F f) const {
  for(auto [a,b]:spans) if(a<base+size && b>base)
   f(std::max(base,a), std::min(base+size,b));
 }
''' + method + r'''
};
int main(){
 Ledger l;
 assert(!l.CoversEveryPage(0x1000,4096,4096));
 l.spans={{0x1100,0x1110}}; // Real 16-byte write in 4KiB page.
 assert(l.CoversEveryPage(0x1000,4096,4096));
 assert(l.spans[0].first==0x1100 && l.spans[0].second==0x1110);
 l.spans={{0x1100,0x1300},{0x2ff0,0x3001}};
 assert(l.CoversEveryPage(0x1000,3*4096,4096));
 assert(!l.CoversEveryPage(0x1000,4*4096,4096));
 l.spans={{0x1100,0x1300},{0x3000,0x3010}};
 assert(!l.CoversEveryPage(0x1000,3*4096,4096)); // Entire page missing.
 l.spans={{0x1000,0x5000}};
 assert(l.CoversEveryPage(0x1000,4*4096,4096));
 assert(!l.CoversEveryPage(0x1001,4096,4096));
 assert(!l.CoversEveryPage(0x1000,4095,4096));
 assert(!l.CoversEveryPage(0x1000,0,4096));
 assert(!l.CoversEveryPage(0x1000,4096,0));
 assert(!l.CoversEveryPage(~u64(4095),8192,4096));
 // Exhaustive oracle: every 1-byte-span subset over 4 pages.
 for(unsigned mask=0;mask<256;++mask){
  l.spans.clear(); bool expected=true;
  for(unsigned i=0;i<8;++i) if(mask&(1u<<i))
   l.spans.emplace_back(0x1000+(i/2)*4096+(i%2)*2048,
                        0x1001+(i/2)*4096+(i%2)*2048);
  for(unsigned page=0;page<4;++page) expected&=(mask&(3u<<(2*page)))!=0;
  assert(l.CoversEveryPage(0x1000,4*4096,4096)==expected);
 }
}
''')

    def test_exact_readback_and_fail_closed_guard_remain(self):
        text = (ROOT/'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text()
        self.assertIn('!gpu_modified_ranges.Contains(range.first, range.second) &&', text)
        self.assertIn('!gpu_modified_ranges.CoversEveryPage(', text)
        self.assertIn('"snapshot-gpu-range-ledger-mismatch"', text)
        self.assertIn('gpu_modified_ranges.ForEachInRange(device_addr_out, range_size, add_download)', text)
        self.assertLess(text.index('if (!wrote_all)'), text.index('gpu_modified_ranges.Subtract(buffer_cpu_addr + copy.srcOffset'))

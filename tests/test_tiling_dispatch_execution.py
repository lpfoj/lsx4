"""Execute host tiling geometry and check the matching shader bounds contract."""
from pathlib import Path
import unittest
from test_exact_snapshot_retry_execution import ExactSnapshotRetry

ROOT = Path(__file__).resolve().parents[1]

class TilingDispatch(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_geometry_and_linear_coverage(self):
        header = (ROOT/'funnel-arm/src/video_core/texture_cache/tiling_dispatch.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <limits>
#include <vector>
using VideoCore::TilingDispatchDimensions;
int main() {
 for (uint32_t limit : {3u, 65535u, 131072u}) {
  for (uint32_t n : {0u,1u,63u,64u,65u,4096u,65535u*64u,
                     65536u*64u,86016u*64u,UINT32_MAX}) {
   const auto d=TilingDispatchDimensions(n,limit);
   const uint64_t groups=(uint64_t(n)+63)/64;
   assert(d[0]<=limit && d[1]>=1);
   assert(uint64_t(d[0])*d[1]>=groups);
   if(n) {
    assert(uint64_t(d[0])*(d[1]-1)<groups);
    assert(d[0]==std::min<uint64_t>(groups,limit));
    if(limit>=65535) assert(d[1]<=65535);
    // Last valid index and padded groups cannot wrap to the buffer start.
    const uint64_t last_group=(uint64_t(n)-1)/64;
    assert(last_group*64+(n-1)%64==uint64_t(n)-1);
    assert(uint64_t(d[0])*d[1]<UINT32_MAX);
   }
  }
 }
 // Execute shader indexing for multiple padded rows and a partial last group.
 for(uint32_t n=0;n<1600;++n) {
  const auto d=TilingDispatchDimensions(n,3);
  std::vector<unsigned> hits(n);
  for(uint32_t y=0;y<d[1];++y) for(uint32_t x=0;x<d[0];++x) {
   uint32_t group=y*d[0]+x;
   if(group>=n/64+(n%64!=0)) continue;
   for(uint32_t lane=0;lane<64;++lane) {
    uint32_t index=group*64+lane;
    if(index<n) ++hits[index];
   }
  }
  for(auto count:hits) assert(count==1);
 }
}
''')

    def test_both_utility_routes_and_shader_guard(self):
        source=(ROOT/'funnel-arm/src/video_core/texture_cache/tile_manager.cpp').read_text()
        self.assertEqual(source.count('cmdbuf.dispatch(dim_x, dim_y, 1);'),2)
        self.assertEqual(source.count('instance.MaxComputeWorkGroupCount(0)'),2)
        shader=(ROOT/'funnel-arm/src/video_core/host_shaders/tiling.comp').read_text()
        self.assertIn('gl_WorkGroupID.y * gl_NumWorkGroups.x + gl_WorkGroupID.x',shader)
        self.assertLess(shader.index('if (group_index >= group_count)'),shader.index('group_index * 64u'))
        self.assertIn('linear_index >= element_count',shader)
        self.assertIn('tiled_index >= tiled_data.length()',shader)

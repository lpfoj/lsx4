"""Reproduce diagnostic reads of retired, inactive MRT slots using real call sites."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as fixture

ROOT=Path(__file__).resolve().parents[1]
RASTER=ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp'
POLICY=ROOT/'funnel-arm/src/video_core/texture_cache/gpu_content_probe_policy.h'


class ActiveProbeAttachments(unittest.TestCase):
    execute=fixture.ExactSnapshotRetry.execute

    def test_actual_direct_and_indirect_pre_post_probes_follow_live_mrt(self):
        source=RASTER.read_text()
        functions=[]
        for name,signature in (('Direct','void Rasterizer::Draw('),('Indirect','void Rasterizer::DrawIndirect(')):
            draw=fixture.block(source,signature)
            pre=fixture.block(draw,'        if (!executor_gpu_probe_late) {')
            role=draw.index('VideoCore::TextureCache::ExecutorGpuContentRole::ColorAfterDraw')
            start=draw.rfind('    if (executor_gpu_probe_selected',0,role)
            post=fixture.block(draw,draw[start:draw.index('{',start)])
            functions.append('void Pre'+name+'(){'+pre+'}\nvoid Post'+name+'(){'+post+'}\n')
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <utility>
#include <vector>
#include "HEADER"
using u32=std::uint32_t;using u64=std::uint64_t;
namespace Shader{enum class LogicalStage{Fragment};}
namespace VideoCore {
struct TextureCache {
 enum class ExecutorGpuContentRole{ColorBeforeDraw,ColorAfterDraw,DepthBeforeDraw,DepthAfterDraw};
 std::vector<unsigned>live,calls;
 void ExecutorGpuContentProbe(unsigned image,ExecutorGpuContentRole,u32,u64,u64){
  // A retained descriptor can name a retired Vulkan image, as observed on Vivo.
  assert(std::find(live.begin(),live.end(),image)!=live.end());calls.push_back(image);
 }
};}
struct Context {
 bool executor_gpu_probe_selected=true,executor_gpu_probe_late=false;
 u64 executor_gpu_probe_fragment_hash=1,executor_gpu_probe_draw=1;
 struct Pipeline {struct Key{u32 mrt_mask=1;}key;const Key& GetGraphicsKey()const{return key;}}p;
 Pipeline* pipeline=&p;
 std::array<std::pair<unsigned,unsigned>,8>cb_descs{};
 std::pair<unsigned,unsigned>db_desc{};
 VideoCore::TextureCache texture_cache;
FUNCTIONS
};
int main(){
 for(unsigned mask:{0u,1u,5u,128u,255u}){
  Context c;c.p.key.mrt_mask=mask;
  std::vector<unsigned>expected;
  for(unsigned i=0;i<8;++i){c.cb_descs[i].first=100+i;
   if(mask&(1u<<i))expected.push_back(100+i);}
  c.texture_cache.live=expected;
  c.PreDirect();assert(c.texture_cache.calls==expected);c.texture_cache.calls.clear();
  c.PostDirect();assert(c.texture_cache.calls==expected);c.texture_cache.calls.clear();
  std::vector<unsigned>indirect=(mask&1u)?std::vector<unsigned>{100}:std::vector<unsigned>{};
  c.PreIndirect();assert(c.texture_cache.calls==indirect);c.texture_cache.calls.clear();
  c.PostIndirect();assert(c.texture_cache.calls==indirect);c.texture_cache.calls.clear();
  // No output bound in an active slot must remain a no-op.
  for(auto& cb:c.cb_descs)cb.first=0;
  c.PreDirect();c.PostDirect();c.PreIndirect();c.PostIndirect();
  assert(c.texture_cache.calls.empty());
  c.executor_gpu_probe_late=true;
  for(auto& cb:c.cb_descs)cb.first=999;
  c.PreDirect();c.PostDirect();c.PreIndirect();c.PostIndirect();
  assert(c.texture_cache.calls.empty());
 }
}
'''.replace('HEADER',POLICY.as_posix()).replace('FUNCTIONS','\n'.join(functions)))


if __name__=='__main__':unittest.main()

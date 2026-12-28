"""Execute contracts exposed by real app-scoped Vulkan validation on Vivo."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class ValidationContracts(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_complete_push_rows_preserve_data_and_reject_malformed(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_shader_abi.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 for(uint32_t n=1;n<=32;++n){
  uint32_t bytes=n*4;std::vector<uint32_t> values;
  for(uint32_t i=0;i<n;++i)values.push_back(0x80000000u+i);
  assert(CompleteGen5PushConstantRows(bytes,values));
  assert(bytes==((n*4+15)&~15u)&&values.size()==bytes/4);
  for(uint32_t i=0;i<n;++i)assert(values[i]==0x80000000u+i);
  for(uint32_t i=n;i<values.size();++i)assert(values[i]==0);
  assert(CompleteGen5PushConstantRows(bytes,values));
 }
 for(uint32_t n:{1u,3u,132u,0xffffffffu}){
  auto bytes=n;std::vector<uint32_t> values(33,9),before=values;
  assert(!CompleteGen5PushConstantRows(bytes,values)&&bytes==n&&values==before);
 }
 uint32_t bytes=56;std::vector<uint32_t> bad(13,4),before=bad;
 assert(!CompleteGen5PushConstantRows(bytes,bad)&&bytes==56&&bad==before);
}
''')

    def test_scalar_and_array_barriers_use_exact_layers_and_batch_identity(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        barrier=execution.block(source,'void ImageBarrier(')
        identity=execution.block(source,'bool SameDriverImageBarrier(')
        struct=source[source.index('struct DriverImageBarrier {'):source.index('bool SameDriverImageBarrier(')]
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <initializer_list>
using VkCommandBuffer=unsigned;using VkImage=unsigned;using VkImageLayout=unsigned;
using VkAccessFlags=unsigned;using VkPipelineStageFlags=unsigned;
constexpr unsigned VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER=1,VK_QUEUE_FAMILY_IGNORED=~0u,VK_IMAGE_ASPECT_COLOR_BIT=1;
struct Range{unsigned aspectMask,baseMipLevel,levelCount,baseArrayLayer,layerCount;};
struct VkImageMemoryBarrier{unsigned type;void* next;unsigned sa,da,oldl,newl,sq,dq,image;Range subresourceRange;};
static Range captured;
void vkCmdPipelineBarrier(unsigned,unsigned,unsigned,unsigned,unsigned,void*,unsigned,void*,unsigned,const VkImageMemoryBarrier* b){captured=b->subresourceRange;}
''' + barrier + struct + identity + r'''
int main(){
 ImageBarrier(1,2,0,1,0,1,1,2);assert(captured.layerCount==1);
 for(unsigned layers:{3u,16u,192u}){
  ImageBarrier(1,2,0,1,0,1,1,2,layers);
  assert(captured.layerCount==layers&&captured.baseArrayLayer==0&&captured.levelCount==1);
  DriverImageBarrier a{2,0,1,0,1,1,2,layers},b=a;
  assert(SameDriverImageBarrier(a,b));b.array_layers=1;
  assert(!SameDriverImageBarrier(a,b));
  b=a;b.aspect_mask=2;assert(!SameDriverImageBarrier(a,b));
  ImageBarrier(1,2,0,1,0,1,1,2,layers,2);
  assert(captured.aspectMask==2&&captured.layerCount==layers);
 }
}
''')
        batch=execution.block(source,'void EmitDriverImageBarriers(')
        self.assertIn('request.array_layers',batch)
        self.assertIn('request.aspect_mask',batch)

    def test_depth_sampled_formats_preserve_exact_stored_size(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        types=execution.block(source,'struct Gen5GuestFormat {')+';'
        mapping=execution.block(source,'Gen5GuestFormat GetGen5DepthSampledFormat(')
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <initializer_list>
using VkFormat=unsigned;
constexpr unsigned VK_FORMAT_UNDEFINED=0,VK_FORMAT_D16_UNORM=1,VK_FORMAT_D32_SFLOAT=2;
'''+types+mapping+r'''
int main(){assert(GetGen5DepthSampledFormat(7).element_bytes==2);
 assert(GetGen5DepthSampledFormat(22).element_bytes==4);
 assert(GetGen5DepthSampledFormat(7).vulkan==VK_FORMAT_D16_UNORM);
 assert(GetGen5DepthSampledFormat(22).vulkan==VK_FORMAT_D32_SFLOAT);
 for(unsigned f:{0u,71u,77u,169u,179u,0xffffffffu})assert(GetGen5DepthSampledFormat(f).vulkan==0);}
''')
        for fn in ['bool ExecuteVulkanGen5ComputeImages(', 'bool ExecuteVulkanGen5Graphics(']:
            body=execution.block(source,fn)
            self.assertGreaterEqual(body.count('native.array_layers'),6)

    def test_no_overlapping_stage_push_or_unenabled_vrs_attachment(self):
        wrapper=(ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text()
        self.assertIn('if (request.stage != Gen5ShaderStage::Compute)',wrapper)
        self.assertIn('options.push_constant_offset = 128u;',wrapper)
        self.assertIn('CompleteGen5PushConstantRows(',wrapper)
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertNotIn('VK_FRAGMENT_SHADING_RATE_COMBINER_OP_REPLACE_KHR',source)
        self.assertIn('key.pipeline_flags |= VK_PIPELINE_CREATE_DISPATCH_BASE_BIT;',source)
        self.assertIn('enabled_features.shaderImageGatherExtended = supported_features.shaderImageGatherExtended;',source)
        self.assertIn('enabled_features.vertexPipelineStoresAndAtomics = supported_features.vertexPipelineStoresAndAtomics;',source)
        self.assertIn('enabled_features.fragmentStoresAndAtomics = supported_features.fragmentStoresAndAtomics;',source)


if __name__=='__main__':
    unittest.main()

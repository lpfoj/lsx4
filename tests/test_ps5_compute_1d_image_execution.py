"""Execute actual PS5 1D shape/type admission; existing dimensions stay unchanged."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Compute1dImage(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_1d_types_and_shape_with_legacy_dimensions(self):
        source = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(encoding='utf-8')
        helpers = '\n'.join(execution.block(source, fn) for fn in (
            'bool Gen5ComputeImageShapeSupported(',
            'VkImageType Gen5ComputeImageType(',
            'VkImageViewType Gen5ComputeImageViewType('))
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <initializer_list>
enum VkImageType {VK_IMAGE_TYPE_1D,VK_IMAGE_TYPE_2D,VK_IMAGE_TYPE_3D};
enum VkImageViewType {VK_IMAGE_VIEW_TYPE_1D,VK_IMAGE_VIEW_TYPE_2D,
 VK_IMAGE_VIEW_TYPE_3D,VK_IMAGE_VIEW_TYPE_2D_ARRAY};
''' + helpers + r'''
int main(){
 for(unsigned w:{1u,64u,8192u}) {
  assert(Gen5ComputeImageShapeSupported(8,w,1,1,false));
  assert(Gen5ComputeImageType(8)==VK_IMAGE_TYPE_1D);
  assert(Gen5ComputeImageViewType(8)==VK_IMAGE_VIEW_TYPE_1D);
 }
 assert(!Gen5ComputeImageShapeSupported(8,1,2,1,false));
 assert(!Gen5ComputeImageShapeSupported(8,1,1,2,false));
 for(unsigned t:{8u,9u,10u,11u,13u}) {
  assert(!Gen5ComputeImageShapeSupported(t,0,1,1,false));
  assert(!Gen5ComputeImageShapeSupported(t,8193,1,1,false));
  assert(!Gen5ComputeImageShapeSupported(t,1,0,1,false));
  assert(!Gen5ComputeImageShapeSupported(t,1,1,0,false));
  assert(!Gen5ComputeImageShapeSupported(t,1,1,257,false));
 }
 for(unsigned t:{9u,10u,11u,13u}) {
  assert(Gen5ComputeImageShapeSupported(t,64,32,4,false));
  assert(Gen5ComputeImageType(t)==(t==10?VK_IMAGE_TYPE_3D:VK_IMAGE_TYPE_2D));
  assert(Gen5ComputeImageViewType(t)==(t==10?VK_IMAGE_VIEW_TYPE_3D:
    (t==11||t==13)?VK_IMAGE_VIEW_TYPE_2D_ARRAY:VK_IMAGE_VIEW_TYPE_2D));
 }
 for(unsigned t:{0u,7u,12u,14u,15u,0xffffffffu})
  assert(!Gen5ComputeImageShapeSupported(t,1,1,1,false));
 assert(Gen5ComputeImageShapeSupported(0,1,1,1,true));
 assert(Gen5ComputeImageType(0)==VK_IMAGE_TYPE_2D);
 assert(Gen5ComputeImageViewType(0)==VK_IMAGE_VIEW_TYPE_2D);
}
''')

    def test_real_route_uses_shape_types_transfer_and_retirement(self):
        source = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(encoding='utf-8')
        body = execution.block(source, 'bool ExecuteVulkanGen5ComputeImages(')
        self.assertLess(body.index('Gen5ComputeImageShapeSupported('), body.index('vkCreateImage('))
        self.assertIn('Gen5ComputeImageType(guest.type)', body)
        self.assertIn('Gen5ComputeImageViewType(guest.type)', body)
        self.assertIn('vkCmdCopyBufferToImage(', body)
        self.assertIn('vkCmdCopyImageToBuffer(', body)
        self.assertIn('{guest.width, guest.height,', body)
        self.assertIn('VK_FORMAT_FEATURE_STORAGE_IMAGE_BIT', body)
        self.assertIn('VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT', body)
        self.assertLess(body.index('SubmitCommandBuffersAndRetire'), body.index('bool copied = true;'))
        self.assertIn('if (!transformed || !write_bytes(', body)

    def test_graphics_route_preserves_1d_and_legacy_feature_checks(self):
        source = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(encoding='utf-8')
        body = execution.block(source, 'bool ExecuteVulkanGen5Graphics(')
        self.assertLess(body.index('Gen5ComputeImageShapeSupported('), body.index('vkCreateImage('))
        self.assertIn('Gen5ComputeImageType(guest_type)', body)
        self.assertIn('Gen5ComputeImageViewType(guest_type)', body)
        self.assertIn('usage, guest.type)', body)
        self.assertIn('VK_IMAGE_USAGE_TRANSFER_SRC_BIT, 9u, blend_contract.enabled)', body)
        self.assertIn('Gen5ImageFormatFeaturesSupported(', body)
        self.assertIn('ImageProperties(', body)
        self.assertIn('vkCmdCopyBufferToImage(', body)
        self.assertIn('vkCmdCopyImageToBuffer(', body)
        self.assertIn('SubmitCommandBuffersAndRetire', body)


if __name__ == '__main__':
    unittest.main()

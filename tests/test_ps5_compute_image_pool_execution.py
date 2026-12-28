"""Retired image allocations are never a content cache or early completion."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class ComputeImagePool(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_exact_view_contract_and_fresh_full_upload(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_retired_resource_pool.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <array>
#include <cassert>
#include <cstring>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main(){
 using Key=std::array<uint64_t,16>;
 struct Image{unsigned handle{};std::vector<unsigned char> texels;};
 Gen5RetiredResourcePool<Key,Image> pool(1024,4);
 unsigned dead=0;auto destroy=[&](Image& r){assert(r.handle);++dead;r={};};
 Key key{1,37,8,8,1,1,1,1,0,15,0,0,1,1,0,0};
 Image old{1,std::vector<unsigned char>(256,0xef)},out;
 assert(!pool.Return(key,old,256,false,destroy));
 assert(pool.Return(key,old,256,true,destroy));
 for(unsigned i=0;i<14;++i){auto changed=key;++changed[i];assert(!pool.Take(changed,out));}
 assert(pool.Take(key,out));assert(!pool.Take(key,old)); // exclusive owner
 std::vector<unsigned char> current(256);
 for(unsigned i=0;i<256;++i)current[i]=(i*17u+7u)&255;
 // A same-sized allocation does not establish any current texture contents.
 assert(out.texels!=current);
 std::memcpy(out.texels.data(),current.data(),current.size());
 assert(out.texels==current);
 assert(pool.Return(key,out,256,true,destroy));pool.Clear(destroy);assert(dead==1);
}
''')
    def test_production_preserves_every_producer_and_retirement(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(text,'bool ExecuteVulkanGen5ComputeImages(')
        checkout=body[body.index('if(reuse_compute_images && !native.retained_source)'):body.index('auto result = vkCreateImage(')]
        for field in ('image_info.imageType','image_info.format','image_info.extent.width',
                      'image_info.extent.height','image_info.extent.depth','image_info.mipLevels',
                      'image_info.arrayLayers','image_info.samples','image_info.tiling',
                      'image_info.usage','image_info.flags','image_info.sharingMode',
                      'Gen5ComputeImageViewType(guest.type)','native.aspect_mask'):
            self.assertIn(field,checkout)
        self.assertNotIn('retained_hit = true',checkout)
        self.assertNotIn('retained_hit=true',checkout)
        for producer in ('snapshot.ReadAll(', 'if (!uploaded)', 'vkGetPhysicalDeviceFormatProperties('):
            self.assertLess(body.index(producer),body.index('retired_compute_images.Take('))
        cleanup=body[body.index('const auto cleanup ='):body.index('const auto fail =')]
        for gate in ('!image.retained_source','images_retired && images_cacheable',
                     '!presenter.permanently_failed','image.image && image.memory && image.view'):
            self.assertIn(gate,cleanup)
        self.assertIn('allocation_pool_eligible=false; // Fallback usage differs',body)
        self.assertGreaterEqual(body.count('vkCmdCopyBufferToImage('),2)
        self.assertIn('VK_IMAGE_LAYOUT_UNDEFINED',body)
        self.assertIn('images_cacheable = copied;',body)
        teardown=execution.block(text,'void DestroyPresenter(')
        self.assertLess(teardown.index('WaitForPresenterDeviceRetirement('),teardown.index('retired_compute_images.Clear('))
if __name__=='__main__':unittest.main()

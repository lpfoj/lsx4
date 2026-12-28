"""Retired storage-result handoff never substitutes old bytes for fresh authority."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'

class RetainedResult(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_partial_gpu_result_read_write_handoff_and_full_padding(self):
        text=SOURCE.read_text()
        functions='\n'.join(execution.block(text,name) for name in
            ('bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage('))
        folder=ROOT/'src/executor/ps5_desktop'
        self.execute(''.join('#include "'+(folder/h).as_posix()+'"\n' for h in
            ('agc_video_scanout.h','gen5_retained_image_cache.h'))+r'''
#include <cassert>
#include <vector>
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
using namespace Lsx4::Ps5Desktop;
struct Resource {unsigned handle{},layout{};std::vector<uint8_t> pixels;};
'''+functions+r'''
int main(){
 for(unsigned tile:{24u,27u})for(unsigned bytes:{4u,8u,16u}){
  const unsigned w=17,h=9;const size_t gs=65536,ls=w*h*bytes;
  std::vector<uint8_t> guest(gs,0x3a),linear(ls),published(gs),oracle(ls);
  assert(TransformGen5GuestImage(true,guest,linear,tile,w,h,bytes,true,0,false,false,false));
  // Partial writes retain untouched PIXELS. Compute's original output padding is zero.
  linear[0]=0x19;linear.back()=0x82;
  assert(TransformGen5GuestImage(false,linear,published,tile,w,h,bytes,true,0,false,false,false));
  guest=published;std::array<uint64_t,24> key{};key[0]=0x500010000ull;key[1]=tile;
  Gen5RetainedImageCache<decltype(key),Resource> cache(gs*4,3);unsigned dead=0;
  auto destroy=[&](Resource& r){assert(r.handle);++dead;r={};};
  auto source=std::make_unique<uint8_t[]>(gs);std::memcpy(source.get(),published.data(),gs);
  Resource result{1,2,linear},out; // retired TRANSFER_SRC after mandatory readback
  assert(!cache.Return(key,source,gs,result,ls,false,destroy));
  assert(cache.Return(key,source,gs,result,ls,true,destroy));
  assert(cache.Take(key,guest,out,source,destroy)&&out.layout==2);
  assert(TransformGen5GuestImage(true,guest,oracle,tile,w,h,bytes,true,0,false,false,false));
  assert(out.pixels==oracle);
  // A sampled consumer restores GENERAL; another writer sees the actual retired layout.
  out.layout=1;assert(cache.Return(key,source,gs,out,ls,true,destroy));
  assert(cache.Take(key,guest,out,source,destroy)&&out.layout==1);
  auto alias=out;std::unique_ptr<uint8_t[]> alias_source;
  assert(!cache.Take(key,guest,alias,alias_source,destroy)); // exclusive allocation
  out.pixels[bytes]^=0x7f;std::fill(published.begin(),published.end(),0);
  assert(TransformGen5GuestImage(false,out.pixels,published,tile,w,h,bytes,true,0,false,false,false));
  guest=published;std::memcpy(source.get(),published.data(),gs);out.layout=2;
  assert(cache.Return(key,source,gs,out,ls,true,destroy));
  // External same-address mutation, even padding, must invalidate the completed result.
  guest.back()^=1;assert(!cache.Take(key,guest,out,source,destroy)&&dead==1);
 }
}
''')

    def test_production_union_capability_and_published_only_authority(self):
        text=SOURCE.read_text();body=execution.block(text,'bool ExecuteVulkanGen5ComputeImages(')
        take=body.index('image_cache.Take(')
        for guard in ('guest.type==9u && guest.depth==1u','!guest.atomic',
                      '!native.sampled_mip_zero.active','native.uncompressed',
                      'guest.descriptor_dword_count>=6u',
                      'Gen5ImageFormatFeaturesSupported(properties.optimalTilingFeatures,result_usage,false)',
                      'vkGetPhysicalDeviceImageFormatProperties(', 'support.maxExtent.width',
                      'support.maxMipLevels>=1u','support.sampleCounts&VK_SAMPLE_COUNT_1_BIT'):
            self.assertLess(body.index(guard),take)
        self.assertLess(body.index('snapshot.ReadAll('),take)
        self.assertIn('VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_STORAGE_BIT',body)
        self.assertIn('image_info.usage=original_usage;',body)
        self.assertEqual(body.count('if(native.retired_layout==VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL)'),2)
        self.assertIn('for(auto& native:images)if(native.retained_hit)native.retired_layout=VK_IMAGE_LAYOUT_GENERAL;',body)
        retirement=body.index('images_retired = true;')
        for start in ('const bool published=write_bytes(', 'const bool published=transformed && write_bytes('):
            self.assertLess(retirement,body.index(start))
        self.assertEqual(body.count('if(published && native.retained_result && native.retained_source)'),2)
        self.assertLess(body.index('images_cacheable = copied;'),body.rindex('cleanup();'))
        self.assertIn('images_retired && image.retained_source && images_cacheable',body)
        self.assertIn('image.retained_result ? presenter.retained_results : presenter.retained_images',body)
        destroy=execution.block(text,'void DestroyPresenter(')
        self.assertLess(destroy.index('WaitForPresenterDeviceRetirement('),destroy.index('retained_results.Clear('))

if __name__=='__main__':unittest.main()

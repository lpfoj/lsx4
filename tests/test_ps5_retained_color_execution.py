"""Native color residency: exact published pixels/padding and fresh ownership."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'


class RetainedColor(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_native_roundtrip_and_published_cache_authority(self):
        source=SOURCE.read_text()
        functions='\n'.join(execution.block(source,name) for name in
            ('bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage('))
        headers=('agc_video_scanout.h','gen5_retained_color_key.h','gen5_retained_image_cache.h')
        self.execute(''.join('#include "'+(ROOT/'src/executor/ps5_desktop'/h).as_posix()+'"\n'
            for h in headers)+r'''
#include <cassert>
#include <cstring>
#include <vector>
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
using namespace Lsx4::Ps5Desktop;
struct Resource { unsigned handle{}; std::vector<uint8_t> pixels; };
''' + functions+r'''
int main(){
 for(unsigned tile:{24u,27u})for(unsigned bytes:{4u,8u,16u}){
  const unsigned width=17,height=9;const size_t size=65536,ls=width*height*bytes;
  std::vector<uint8_t> guest(size),linear(ls),oracle(ls);unsigned seed=61;
  for(auto& v:guest){seed=seed*1664525u+1013904223u;v=uint8_t(seed>>24);}
  assert(TransformGen5GuestImage(true,guest,linear,tile,width,height,bytes,true,0,false,false,false));
  auto before=guest;linear[0]^=0x63;linear[ls-1]^=0x91;
  assert(TransformGen5GuestImage(false,linear,guest,tile,width,height,bytes,true,0,false,false,false));
  // Original non-texel padding must NOT be reset by output publication.
  unsigned modified=0;for(size_t i=0;i<size;i++)modified+=guest[i]!=before[i];assert(modified==2);
  auto key=MakeGen5RetainedColorKey(0x500000000ull,tile,width,height,bytes,37,size,ls,10,0,0);
  Gen5RetainedImageCache<decltype(key),Resource> cache(4*size,2);
  Resource result{1,linear},out;auto saved=std::make_unique<uint8_t[]>(size);
  std::memcpy(saved.get(),guest.data(),size);unsigned destroyed=0;
  auto destroy=[&](Resource& r){assert(r.handle);++destroyed;r={};};
  assert(!cache.Return(key,saved,size,result,ls,false,destroy)); // pending != retired
  assert(cache.Return(key,saved,size,result,ls,true,destroy));
  assert(cache.Take(key,guest,out,saved,destroy)); // complete fresh admitted bytes
  assert(TransformGen5GuestImage(true,guest,oracle,tile,width,height,bytes,true,0,false,false,false));
  assert(out.pixels==oracle); // retained GPU texels == baseline reupload
  Resource alias;std::unique_ptr<uint8_t[]> alias_source;
  assert(!cache.Take(key,guest,alias,alias_source,destroy)); // exclusive checkout
  assert(cache.Return(key,saved,size,out,ls,true,destroy));
  auto mutated=guest;mutated.back()^=0x01; // even unused padding cannot authorize a hit
  assert(!cache.Take(key,mutated,out,saved,destroy)&&destroyed==1);
  result={2,linear};saved=std::make_unique<uint8_t[]>(size);std::memcpy(saved.get(),guest.data(),size);
  assert(cache.Return(key,saved,size,result,ls,true,destroy));
  mutated=guest;mutated[0]^=0x01;
  assert(!cache.Take(key,mutated,out,saved,destroy)&&destroyed==2);
 }
}
''')

    def test_complete_geometry_key(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_retained_color_key.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 auto key=MakeGen5RetainedColorKey(100,27,1920,1080,4,37,8388608,8294400,10,0,0);
 auto changed=[&](auto address,auto tile,auto width,auto height,auto bytes,auto format,
                 auto guest,auto linear,auto layout,auto number,auto order){
  assert(key!=MakeGen5RetainedColorKey(address,tile,width,height,bytes,format,guest,linear,layout,number,order));};
 changed(101,27,1920,1080,4,37,8388608,8294400,10,0,0);
 changed(100,24,1920,1080,4,37,8388608,8294400,10,0,0);
 changed(100,27,1921,1080,4,37,8388608,8294400,10,0,0);
 changed(100,27,1920,1081,4,37,8388608,8294400,10,0,0);
 changed(100,27,1920,1080,8,37,8388608,8294400,10,0,0);
 changed(100,27,1920,1080,4,38,8388608,8294400,10,0,0);
 changed(100,27,1920,1080,4,37,8388609,8294400,10,0,0);
 changed(100,27,1920,1080,4,37,8388608,8294401,10,0,0);
 changed(100,27,1920,1080,4,37,8388608,8294400,11,0,0);
 changed(100,27,1920,1080,4,37,8388608,8294400,10,1,0);
 changed(100,27,1920,1080,4,37,8388608,8294400,10,0,1);
}
''')

    def test_production_admission_metadata_limits_and_retirement(self):
        source=SOURCE.read_text()
        body=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        refresh=execution.block(source,'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        self.assertIn('diag-ps5-retained-colors',refresh)
        for text in ('draw.native_raster_domain && native_colors && color_count==1u',
                     '!presenter.render_capture', 'image.linear_size>=1024u*1024u',
                     'retained_colors.CanCapture(image.guest_size)',
                     'pool_resources_retired && color_publication_complete',
                     '!presenter.permanently_failed', 'color_publication_complete=copied;'):
            self.assertIn(text,body)
        take=body.index('presenter.retained_colors.Take(')
        self.assertLess(body.index('Metadata materialization.'),take)
        self.assertLess(body.index('if(!snapshot.Read(attachment_pool,image.guest_size'),take)


        hit=body.index('image.retained_hit=true;',take)
        self.assertLess(take,hit)
        self.assertIn('std::memset(',body[hit:body.index('prep_timing.Mark(3);')])
        create=body[body.index('const auto create_image ='):body.index('samplers.reserve(')]
        self.assertLess(create.index('Gen5ImageFormatFeaturesSupported('),create.index('if(native.retained_hit)'))
        self.assertLess(create.index('support.result != VK_SUCCESS'),create.index('if(native.retained_hit)'))
        self.assertIn('if(!target.retained_hit) vkCmdCopyBufferToImage(',body)
        self.assertEqual(body.count('target.retained_hit?VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL'),2)
        self.assertEqual(body.count('target.retained_hit?VK_ACCESS_TRANSFER_READ_BIT'),2)


        retire=body.index('pool_resources_retired=!deferred_submission;')
        publication=body.index('if(copied && target.retained_source)')
        self.assertLess(body.index('SubmitCommandBuffersAndRetire('),retire)
        self.assertIn('if (result != VK_SUCCESS)', body[body.index('SubmitCommandBuffersAndRetire('):retire])
        self.assertIn('pool_resources_retired && color_publication_complete', body[:retire])
        self.assertLess(retire,publication)
        self.assertIn('retile_color(primary_slot,tiled,draw.target_tile_mode)',body[retire:publication])
        self.assertIn('publication, tiled.size()',body[retire:publication])
        self.assertIn('target.retained_source.get(),publication,tiled.size()',body[publication:])
        self.assertLess(publication,body.index('color_publication_complete=copied;'))
        destroy=execution.block(source,'void DestroyPresenter(')
        self.assertLess(destroy.index('WaitForPresenterDeviceRetirement('),destroy.index('retained_colors.Clear('))


if __name__=='__main__':
    unittest.main()

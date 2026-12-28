"""Read-only graphics images require fresh full bytes and exclusive retired ownership."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'


class GraphicsSampledResidency(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_new_selector_is_scoped_default_off_and_keeps_legacy_route(self):
        gate=support.block(SOURCE.read_text(),'bool Gen5GraphicsSampledResidencyEnabled(')
        self.execute(r'''
#define __ANDROID__ 1
#include <cassert>
#include <string>
bool scoped=false;
bool Ps5TitleScopedDiagnosticEnabled(const char* marker){
 assert(std::string(marker)=="diag-ps5-graphics-sampled-residency-scoped");return scoped;
}
''' + gate + r'''
int main(){
 assert(!Gen5GraphicsSampledResidencyEnabled(false));
 scoped=true;assert(Gen5GraphicsSampledResidencyEnabled(false));
 scoped=false;assert(!Gen5GraphicsSampledResidencyEnabled(false));
 assert(Gen5GraphicsSampledResidencyEnabled(true));
}
''')

    def test_actual_key_admission_byte_identity_and_exclusive_lifetime(self):
        headers=('gen5_graphics_sampled_residency.h','gen5_retained_image_cache.h')
        self.execute(''.join('#include "'+(ROOT/'src/executor/ps5_desktop'/h).as_posix()+'"\n' for h in headers)+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
struct Binding{uint64_t guest_address=100;unsigned type=9,depth=1;bool read=true,written=false,atomic=false;};
struct Resource{unsigned handle{};std::vector<uint8_t> pixels;};
int main(){
 Binding b;
 assert(Gen5CanRetainGraphicsSampled(true,b,false,false,8192,4096,0));
 for(unsigned shape:{9u,10u,11u,13u}){b.type=shape;assert(Gen5CanRetainGraphicsSampled(true,b,false,false,8192,4096,0));}
 b.type=9;
 for(unsigned mode=0;mode<10;++mode){
  auto v=b;if(mode==3)v.written=true;if(mode==4)v.atomic=true;if(mode==5)v.read=false;
  if(mode==6)v.guest_address=0;if(mode==7)v.depth=0;if(mode==8)v.type=0;
  assert(!Gen5CanRetainGraphicsSampled(mode!=0,v,mode==1,mode==2,mode==9?0:8192,4096,0));
 }
 assert(!Gen5CanRetainGraphicsSampled(true,b,false,false,8192,4095,0));
 for(size_t bytes:{1u,4u,64u,1024u,4095u}){
  assert(Gen5CanRetainGraphicsSampled(true,b,false,false,8192,bytes,0,true));
  assert(!Gen5CanRetainGraphicsSampled(true,b,true,false,8192,bytes,0,true));
  assert(!Gen5CanRetainGraphicsSampled(true,b,false,true,8192,bytes,0,true));
  auto wrong=b;wrong.written=true;assert(!Gen5CanRetainGraphicsSampled(true,wrong,false,false,8192,bytes,0,true));
  wrong=b;wrong.type=11;assert(!Gen5CanRetainGraphicsSampled(true,wrong,false,false,8192,bytes,0,true));
 }
 assert(!Gen5CanRetainGraphicsSampled(true,b,false,false,8192,0,0,true));
 assert(!Gen5CanRetainGraphicsSampled(true,b,false,false,1,4096,128u*1024u*1024u+1u));
 assert(!Gen5CanRetainGraphicsSampled(true,b,false,false,8192,4096,128u*1024u*1024u-8191u));
 AgcSampledMipZero mip{};
 auto upload=MakeGen5ImageUploadKey(100,27,32,32,4,1,8192,4096,mip);
 auto key=MakeGen5RetainedSampledKey(upload,37,9,32,32,1,1,4096,8192);
 for(unsigned i=0;i<16;++i){auto changed=upload;changed[i]^=1;
  assert(key!=MakeGen5RetainedSampledKey(changed,37,9,32,32,1,1,4096,8192));}
 assert(key!=MakeGen5RetainedSampledKey(upload,38,9,32,32,1,1,4096,8192));
 assert(key!=MakeGen5RetainedSampledKey(upload,37,10,32,32,1,1,4096,8192));
 assert(key!=MakeGen5RetainedSampledKey(upload,37,9,33,32,1,1,4096,8192));
 assert(key!=MakeGen5RetainedSampledKey(upload,37,9,32,33,1,1,4096,8192));
 assert(key!=MakeGen5RetainedSampledKey(upload,37,9,32,32,2,1,4096,8192));
 assert(key!=MakeGen5RetainedSampledKey(upload,37,9,32,32,1,2,4096,8192));
 assert(key!=MakeGen5RetainedSampledKey(upload,37,9,32,32,1,1,4097,8192));
 assert(key!=MakeGen5RetainedSampledKey(upload,37,9,32,32,1,1,4096,8193));
 Gen5RetainedImageCache<decltype(key),Resource> cache(65536,2);
 std::vector<uint8_t> fresh(8192,0x51),pixels(4096,0x51);unsigned destroyed=0;
 auto destroy=[&](Resource& r){assert(r.handle);++destroyed;r={};};
 auto snapshot=std::make_unique<uint8_t[]>(fresh.size());std::memcpy(snapshot.get(),fresh.data(),fresh.size());
 Resource image{1,pixels},out;
 assert(!cache.Return(key,snapshot,fresh.size(),image,pixels.size(),false,destroy));
 assert(cache.Return(key,snapshot,fresh.size(),image,pixels.size(),true,destroy));
 assert(cache.Take(key,fresh,out,snapshot,destroy));assert(out.pixels==pixels);
 Resource second;std::unique_ptr<uint8_t[]> second_snapshot;
 assert(!cache.Take(key,fresh,second,second_snapshot,destroy)); // No sharing mutable handle ownership.
 assert(cache.Return(key,snapshot,fresh.size(),out,pixels.size(),true,destroy));
 auto changed=fresh;changed.back()^=1; // Includes padding/unused tail, not a sample/hash.
 assert(!cache.Take(key,changed,out,snapshot,destroy));assert(destroyed==1);
 assert(!cache.CanCapture(32769));
 assert(cache.RetainedBytes()==0 && cache.EntryCount()==0);
}
''')

    def test_production_full_read_precedes_checkout_and_all_upload_routes_skip_only_hits(self):
        text=SOURCE.read_text();body=support.block(text,'bool ExecuteVulkanGen5Graphics(')
        upload=support.block(body,'const auto upload_guest_image =')
        self.assertLess(upload.index('snapshot.ReadAll('),upload.index('retained_graphics_sampled.Take('))
        self.assertLess(upload.index('retained_graphics_sampled.Take('),upload.index('GpuDetileJob job;'))
        self.assertIn('bool(presenter.render_capture)',upload)
        self.assertIn('std::memset(static_cast<std::uint8_t*>(staging.map)+native.staging_offset,0,native.linear_size)',upload)
        self.assertEqual(body.count('if(native.retained_sampled && native.retained_hit)continue;'),3)
        creation=support.block(body,'const auto create_image =')
        for check in ('Gen5ImageFormatFeaturesSupported(', 'support.result != VK_SUCCESS',
                      'limits.maxExtent', 'limits.maxArrayLayers'):
            self.assertLess(creation.index(check),creation.index('if(native.retained_hit)'))
        destruction=support.block(body,'const auto destroy_image =')
        self.assertIn('color_publication_complete && !presenter.permanently_failed',destruction)
        self.assertIn('pool_resources_retired',destruction)
        self.assertLess(destruction.index('retained_graphics_sampled.Return('),destruction.index('retired_graphics_images.Return('))
        self.assertIn('!image.retained_source',destruction)
        self.assertLess(body.index('SubmitCommandBuffersAndRetire('),body.index('color_publication_complete=copied'))
        teardown=support.block(text,'void DestroyPresenter(')
        self.assertLess(teardown.index('WaitForPresenterDeviceRetirement('),teardown.index('retained_graphics_sampled.Clear('))
        self.assertIn('diag-ps5-graphics-sampled-residency',text)


if __name__=='__main__': unittest.main()

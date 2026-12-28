"""Execute exact-byte GPU image checkout, retirement and bounded ownership rules."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT / 'src/executor/ps5_desktop/gen5_retained_image_cache.h').as_posix()
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
PREAMBLE = '#include "' + HEADER + '"\n' + r'''
#include <array>
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
using Key=std::array<uint64_t,24>;
struct Resource { unsigned handle{}; };
auto capture(const std::vector<uint8_t>& src) {
 auto p=std::make_unique<uint8_t[]>(src.size());
 std::memcpy(p.get(),src.data(),src.size());return p;
}
'''


class RetainedImageCache(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_bytes_and_exclusive_checkout(self):
        self.execute(PREAMBLE + r'''
int main(){
 Gen5RetainedImageCache<Key,Resource> c(32768,2); Key key{};
 std::vector<uint8_t> src(4096,0x27);unsigned destroyed=0;
 auto destroy=[&](Resource& r){assert(r.handle);++destroyed;r={};};
 Resource r{1},out;auto snap=capture(src);std::unique_ptr<uint8_t[]> taken;
 assert(!c.Return(key,snap,src.size(),r,4096,false,destroy));
 assert(r.handle==1&&snap&&c.EntryCount()==0); // no speculative retirement
 assert(c.Return(key,snap,src.size(),r,4096,true,destroy));
 assert(!r.handle&&!snap&&c.RetainedBytes()==8192);
 assert(c.Take(key,src,out,taken,destroy)&&out.handle==1&&taken);
 assert(c.EntryCount()==0&&c.RetainedBytes()==0);
 Resource second;std::unique_ptr<uint8_t[]> second_snap;
 assert(!c.Take(key,src,second,second_snap,destroy)); // no alias while checked out
 assert(c.Return(key,taken,src.size(),out,4096,true,destroy));
 for(size_t n:{0u,2048u,4095u}){
  src[n]^=0x53;
  assert(!c.Take(key,src,out,taken,destroy));
  assert(c.EntryCount()==0&&!out.handle&&!taken);
  r={unsigned(n+2)};snap=capture(src);
  assert(c.Return(key,snap,src.size(),r,4096,true,destroy));
 }
 assert(destroyed==3&&c.stats.changed==3&&c.stats.hits==1);
 // Every view, format, dimensionality and mip field belongs to identity.
 for(size_t n=0;n<key.size();++n){
  auto changed=key;changed[n]++;
  assert(!c.Take(changed,src,out,taken,destroy));
 }
 assert(!c.Take(key,std::span(src).first(src.size()-1),out,taken,destroy));
 assert(destroyed==4&&c.EntryCount()==0);
 assert(!c.Take(key,{},out,taken,destroy));
}
''')

    def test_lru_budget_duplicate_and_teardown(self):
        self.execute(PREAMBLE + r'''
int main(){
 Gen5RetainedImageCache<Key,Resource> c(16384,2); Key a{},b{},d{};b[0]=1;d[0]=2;
 std::vector<uint8_t> src(4096,0x42);std::vector<unsigned> dead;
 auto destroy=[&](Resource& r){assert(r.handle);dead.push_back(r.handle);r={};};
 auto put=[&](Key k,unsigned id){Resource r{id};auto s=capture(src);
  assert(c.Return(k,s,src.size(),r,4096,true,destroy)&&!r.handle&&!s);};
 put(a,1);put(b,2);
 Resource out;std::unique_ptr<uint8_t[]> s;
 assert(c.Take(a,src,out,s,destroy));
 assert(c.Return(a,s,src.size(),out,4096,true,destroy));
 put(d,3);assert((dead==std::vector<unsigned>{2}));
 assert(!c.Take(b,src,out,s,destroy));
 put(a,4);assert((dead==std::vector<unsigned>{2,1}));
 assert(c.RetainedBytes()==16384&&c.EntryCount()==2);
 Resource too_big{7};s=capture(src);
 assert(!c.Return(b,s,src.size(),too_big,16384,true,destroy));
 assert(too_big.handle==7&&s&&c.EntryCount()==2);
 c.Clear(destroy);assert(c.EntryCount()==0&&c.RetainedBytes()==0&&dead.size()==4);
 c.Clear(destroy);assert(dead.size()==4);
 Gen5RetainedImageCache<Key,Resource> disabled(16384,0);
 assert(!disabled.CanCapture(4096));
 assert(!disabled.Return(b,s,src.size(),too_big,4096,true,destroy));
}
''')

    def test_production_scope_fresh_read_retirement_and_upload_skip(self):
        src = SOURCE.read_text()
        body = execution.block(src, 'bool ExecuteVulkanGen5ComputeImages(')
        self.assertIn('native_ps5_layout && coalesce_stages', body)
        self.assertIn('guest.read && !guest.written && !guest.atomic', body)
        self.assertIn('native.retained_result ? presenter.retained_results : presenter.retained_images',body)
        self.assertLess(body.index('snapshot.ReadAll('), body.index('image_cache.Take('))
        self.assertLess(body.index('snapshot.Bytes()'), body.index('image_cache.Take('))
        self.assertEqual(body.count('if (native.retained_hit) continue;'), 1)
        self.assertEqual(body.count('if (native.retained_hit) {'), 2)
        self.assertEqual(body.count('if(native.retired_layout==VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL)'),2)
        self.assertLess(body.index('SubmitCommandBuffersAndRetire('), body.index('images_retired = true;'))
        self.assertIn('images_retired && image.retained_source', body)
        self.assertIn('diag-ps5-retained-images', src)
        destroy = execution.block(src, 'void DestroyPresenter(')
        self.assertLess(destroy.index('WaitForPresenterDeviceRetirement('),
                        destroy.index('retained_images.Clear('))


if __name__ == '__main__':
    unittest.main()

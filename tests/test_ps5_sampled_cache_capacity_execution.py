"""Execute the bounded sampled-cache count experiment, never a game FPS claim."""
from pathlib import Path
import unittest

from tests import test_exact_snapshot_retry_execution as support


ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT/'src/executor/ps5_desktop/gen5_retained_image_cache.h'
SOURCE = ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'

PREAMBLE = '#include "' + HEADER.as_posix() + '"\n' + r'''
#include <array>
#include <cassert>
#include <limits>
#include <set>
#include <vector>
using namespace Lsx4::Ps5Desktop;
constexpr size_t Budget=512u*1024u*1024u;
using Key=std::array<uint64_t,24>;
struct Resource{unsigned id{};};
using Cache=Gen5RetainedImageCache<Key,Resource>;
Key key(unsigned id){Key value{};value[0]=id;return value;}
std::unique_ptr<uint8_t[]> bytes(size_t size=16){
 auto result=std::make_unique<uint8_t[]>(size);
 for(size_t i=0;i<size;++i)result[i]=uint8_t(i*17u+3u);
 return result;
}
'''


class SampledCacheCapacity(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_count_policy_resize_eviction_checked_out_ownership_and_reset(self):
        self.execute(PREAMBLE + r'''
int main(){
 for(bool sampled:{false,true})for(bool selected:{false,true})
  assert(Gen5GraphicsSampledEntryLimit(sampled,selected)==(sampled&&selected?256u:64u));
 Cache cache(Budget,64);std::vector<unsigned> destroyed;std::set<unsigned> checked_out;
 auto destroy=[&](Resource& resource){
  assert(resource.id&&!checked_out.contains(resource.id));
  destroyed.push_back(resource.id);resource={};
 };
 assert(cache.SetEntryLimit(256,destroy)&&cache.EntryLimit()==256);
 for(unsigned id=1;id<=120;++id){
  auto source=bytes();Resource image{id};
  assert(cache.Return(key(id),source,16,image,32,true,destroy)&&!image.id&&!source);
 }
 assert(cache.EntryCount()==120&&cache.RetainedBytes()==120*48&&destroyed.empty());
 auto fresh=bytes();Resource one,two;std::unique_ptr<uint8_t[]> source_one,source_two;
 assert(cache.Take(key(1),{fresh.get(),16},one,source_one,destroy));
 assert(cache.Take(key(2),{fresh.get(),16},two,source_two,destroy));
 checked_out={1,2};const auto stats=cache.stats;
 assert(cache.SetEntryLimit(64,destroy)&&cache.EntryLimit()==64);
 assert(cache.EntryCount()==64&&cache.RetainedBytes()==64*48);
 assert(destroyed.size()==54&&destroyed.front()==3&&destroyed.back()==56);
 assert(one.id==1&&two.id==2&&source_one&&source_two);
 assert(cache.stats.requests==stats.requests&&cache.stats.hits==stats.hits&&
        cache.stats.changed==stats.changed&&cache.stats.hit_source_bytes==stats.hit_source_bytes);
 // Neither a queued draw nor a failed retirement can return checked-out authority.
 assert(!cache.Return(key(1),source_one,16,one,32,false,destroy)&&one.id==1&&source_one);
 assert(cache.SetEntryLimit(64,destroy)&&destroyed.size()==54);
 const auto before=cache.RetainedBytes();
 assert(!cache.SetEntryLimit(257,destroy));
 assert(!cache.SetEntryLimit(std::numeric_limits<size_t>::max(),destroy));
 assert(cache.EntryLimit()==64&&cache.RetainedBytes()==before&&destroyed.size()==54);
 // A later actual retirement lets the original owner return under the NEW limit.
 checked_out.erase(1);
 assert(cache.Return(key(1),source_one,16,one,32,true,destroy)&&!one.id&&!source_one);
 assert(cache.EntryCount()==64&&destroyed.back()==57);
 cache.Clear(destroy);assert(cache.EntryCount()==0&&cache.RetainedBytes()==0);
 assert(two.id==2&&source_two); // Clear/resize never owned this live draw.
 checked_out.erase(2);
 assert(cache.Return(key(2),source_two,16,two,32,true,destroy));
 assert(cache.SetEntryLimit(0,destroy)&&!cache.CanCapture(16));
 assert(cache.EntryCount()==0&&cache.RetainedBytes()==0);
 assert(cache.SetEntryLimit(64,destroy));
 // Presenter reset reconstructs the original 64-entry control after Clear.
 cache=Cache(Budget,64);assert(cache.EntryLimit()==64&&cache.stats.requests==0);
 assert(cache.CanCapture(Budget/2)&&!cache.CanCapture(Budget/2+1));
}
''')

    def test_actual_cyclic_65_image_workload_and_unchanged_byte_budget(self):
        self.execute(PREAMBLE + r'''
unsigned run(size_t capacity){
 Cache cache(Budget,64);unsigned destroyed=0;
 auto destroy=[&](Resource& image){assert(image.id);++destroyed;image={};};
 assert(cache.SetEntryLimit(capacity,destroy));
 for(unsigned round=0;round<2;++round)for(unsigned id=1;id<=65;++id){
  auto fresh=bytes();Resource image;std::unique_ptr<uint8_t[]> source;
  if(!cache.Take(key(id),{fresh.get(),16},image,source,destroy)){
   image.id=id;source=bytes();
  }
  assert(cache.Return(key(id),source,16,image,32,true,destroy));
 }
 auto hits=cache.stats.hits;assert(cache.EntryCount()==(capacity==64u?64u:65u));
 assert(cache.EntryCount()<=capacity&&cache.RetainedBytes()<=Budget);
 cache.Clear(destroy);return unsigned(hits);
}
int main(){
 assert(run(64)==0);assert(run(256)==65); // Structural synthetic oracle, NOT FPS.
 Cache cache(Budget,64);std::vector<unsigned> destroyed;
 auto destroy=[&](Resource& image){destroyed.push_back(image.id);image={};};
 assert(cache.SetEntryLimit(256,destroy));
 auto first=bytes();Resource image{1};
 assert(cache.Return(key(1),first,16,image,Budget-16,true,destroy));
 assert(cache.EntryCount()==1&&cache.RetainedBytes()==Budget);
 auto second=bytes();image.id=2;
 assert(cache.Return(key(2),second,16,image,32,true,destroy));
 assert(destroyed==std::vector<unsigned>{1}&&cache.EntryCount()==1&&cache.RetainedBytes()==48);
 auto refused=bytes();image.id=3;
 assert(!cache.Return(key(3),refused,16,image,Budget-15,true,destroy));
 assert(image.id==3&&refused&&cache.EntryCount()==1);destroy(image);
 assert(cache.CanCapture(Budget/2)&&!cache.CanCapture(Budget/2+1));
 cache.Clear(destroy);assert(cache.RetainedBytes()==0);
}
''')

    def test_actual_full_keys_fresh_read_padding_and_failed_admission(self):
        sampled = (ROOT/'src/executor/ps5_desktop/gen5_graphics_sampled_residency.h').as_posix()
        scratch = (ROOT/'src/executor/ps5_desktop/gen5_snapshot_scratch.h').as_posix()
        self.execute('#include "'+sampled+'"\n#include "'+scratch+'"\n'+PREAMBLE+r'''
int main(){
 Cache cache(Budget,64);unsigned destroyed=0;size_t admitted_bytes=0;
 auto destroy=[&](Resource& image){assert(image.id);++destroyed;image={};};
 assert(cache.SetEntryLimit(256,destroy));
 AgcSampledMipZero mip{};
 auto full_key=MakeGen5RetainedSampledKey(
  MakeGen5ImageUploadKey(100,27,32,32,4,1,8192,4096,mip),37,9,32,32,1,1,4096,8192);
 auto stored=bytes(8192);Resource image{1};
 assert(cache.Return(full_key,stored,8192,image,4096,true,destroy));
 auto guest=bytes(8192);Gen5SnapshotScratch scratch;Resource out;
 std::unique_ptr<uint8_t[]> snapshot;
 // Exact fresh admission fails after touching a prefix: no cache lookup occurs.
 {
  auto lease=scratch.Acquire(8192);auto requests=cache.stats.requests;
  const bool read=lease.ReadAll([&](void* data,size_t count){
   assert(count==8192);std::memset(data,0xA7,17);return false;
  });
  assert(!read&&lease.Bytes().empty()&&cache.stats.requests==requests);
 }
 {
  auto lease=scratch.Acquire(8192);
  assert(lease.ReadAll([&](void* data,size_t count){
   assert(count==8192);std::memcpy(data,guest.get(),count);admitted_bytes+=count;return true;
  }));
  for(unsigned field=0;field<24;++field){
   auto changed=full_key;changed[field]^=1;
   assert(!cache.Take(changed,lease.Bytes(),out,snapshot,destroy));
  }
  assert(cache.Take(full_key,lease.Bytes(),out,snapshot,destroy)&&out.id==1&&destroyed==0);
  Resource simultaneous;std::unique_ptr<uint8_t[]> other;
  assert(!cache.Take(full_key,lease.Bytes(),simultaneous,other,destroy));
 }
 assert(admitted_bytes==8192);
 assert(!cache.Return(full_key,snapshot,8192,out,4096,false,destroy)&&out.id==1);
 assert(cache.Return(full_key,snapshot,8192,out,4096,true,destroy));
 guest[8191]^=1; // Poison only padding, outside the 4096-byte linear image.
 {
  auto lease=scratch.Acquire(8192);
  assert(lease.ReadAll([&](void* data,size_t count){
   std::memcpy(data,guest.get(),count);admitted_bytes+=count;return true;
  }));
  assert(!cache.Take(full_key,lease.Bytes(),out,snapshot,destroy));
 }
 assert(admitted_bytes==16384&&destroyed==1&&cache.stats.changed==1);
 assert(cache.EntryCount()==0&&cache.RetainedBytes()==0);
}
''')

    def test_actual_scoped_selector_rejects_empty_wrong_title_and_non_android(self):
        source = SOURCE.read_text(encoding='utf-8')
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        parser = support.block(runtime,'bool Ps5MarkerAppliesToTitle(')
        parser = parser.replace('std::fopen(path, "rb")','OpenMarker(path)')
        gate = support.block(runtime,'bool Ps5TitleScopedDiagnosticEnabled(')
        selector = support.block(source,'bool Gen5SampledCache256Enabled()')
        self.execute(r'''
#define __ANDROID__ 1
#include <atomic>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <string_view>
std::atomic<bool> g_ps5_marker_title_ready{false};
std::string g_ps5_marker_title="PPSA28997_00",content;
bool exists=true;unsigned opens=0;
FILE* OpenMarker(const char* path){
 ++opens;assert(std::string(path)=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-sampled-cache-256-scoped");
 if(!exists)return nullptr;auto* file=std::tmpfile();assert(file);
 assert(std::fwrite(content.data(),1,content.size(),file)==content.size());
 std::rewind(file);return file;
}
'''+parser+gate+selector+r'''
int main(){
 content="PPSA28997";assert(!Gen5SampledCache256Enabled()&&opens==0);
 g_ps5_marker_title_ready=true;assert(Gen5SampledCache256Enabled());
 for(const char* title:{"PPSA02929","PPSA03061","PPSA21564","CUSA03173",""}){
  g_ps5_marker_title=title;assert(!Gen5SampledCache256Enabled());
 }
 g_ps5_marker_title="PPSA28997_00";
 for(const char* rejected:{""," \t\n,;","PPSA289970","PPSA02929"}){
  content=rejected;assert(!Gen5SampledCache256Enabled());
 }
 content="PPSA28997";exists=false;assert(!Gen5SampledCache256Enabled());
}
''')
        self.execute('#include <cassert>\n'+selector+r'''
int main(){assert(!Gen5SampledCache256Enabled());}
''')

    def test_actual_refresh_statement_preserves_512mib_and_evicts_only_retired_entries(self):
        source=SOURCE.read_text(encoding='utf-8')
        refresh=support.block(source,'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        begin=refresh.index('presenter.retained_graphics_sampled.SetEntryLimit(')
        end=refresh.index('    presenter.wide_swizzle_diagnostic',begin)
        statement=refresh[begin:end]
        selector=support.block(source,'bool Gen5SampledCache256Enabled()')
        self.execute(PREAMBLE+r'''
#define __ANDROID__ 1
#include <string>
bool selected=false;
bool Ps5TitleScopedDiagnosticEnabled(const char* marker){
 assert(std::string(marker)=="diag-ps5-sampled-cache-256-scoped");return selected;
}
'''+selector+r'''
struct Gen5RetainedImage{unsigned image{},memory{},view{};};
struct Presenter{
 unsigned device=1;bool graphics_sampled_residency_diagnostic=false;
 Gen5RetainedImageCache<Key,Gen5RetainedImage> retained_graphics_sampled{Budget,64};
};
std::vector<unsigned> destroyed;unsigned checked_out=0;
void vkDestroyImageView(unsigned device,unsigned view,const void*){assert(device==1&&view!=checked_out);}
void vkDestroyImage(unsigned device,unsigned image,const void*){assert(device==1&&image!=checked_out);destroyed.push_back(image);}
void vkFreeMemory(unsigned device,unsigned memory,const void*){assert(device==1&&memory!=checked_out);}
void update(Presenter& presenter){
'''+statement+r'''
}
int main(){
 Presenter presenter;auto& cache=presenter.retained_graphics_sampled;
 for(bool sampled:{false,true})for(bool experiment:{false,true}){
  selected=experiment;presenter.graphics_sampled_residency_diagnostic=sampled;update(presenter);
  assert(cache.EntryLimit()==(sampled&&experiment?256u:64u));
 }
 selected=true;presenter.graphics_sampled_residency_diagnostic=true;update(presenter);
 auto destroy=[](Gen5RetainedImage& image){image={};};
 for(unsigned id=1;id<=80;++id){
  auto source=bytes();Gen5RetainedImage image{id,id,id};
  assert(cache.Return(key(id),source,16,image,32,true,destroy));
 }
 auto fresh=bytes();Gen5RetainedImage live;std::unique_ptr<uint8_t[]> snapshot;
 assert(cache.Take(key(1),{fresh.get(),16},live,snapshot,destroy));checked_out=1;
 selected=false;update(presenter);
 assert(cache.EntryLimit()==64&&cache.EntryCount()==64&&destroyed.size()==15);
 assert(destroyed.front()==2&&destroyed.back()==16&&live.image==1);
 selected=true;presenter.graphics_sampled_residency_diagnostic=false;update(presenter);
 assert(cache.EntryLimit()==64&&destroyed.size()==15);
 assert(cache.CanCapture(Budget/2)&&!cache.CanCapture(Budget/2+1));
 checked_out=0;assert(cache.Return(key(1),snapshot,16,live,32,true,destroy));cache.Clear(destroy);
}
''')
        self.assertIn('retained_graphics_sampled{512u*1024u*1024u,64u}',source)
        self.assertLess(refresh.index('graphics_sampled_residency_diagnostic=Gen5GraphicsSampledResidencyEnabled('),begin)
        draw=support.block(source,'bool ExecuteVulkanGen5Graphics(')
        upload=support.block(draw,'const auto upload_guest_image =')
        self.assertLess(upload.index('snapshot.ReadAll('),upload.index('retained_graphics_sampled.Take('))
        for unchanged in ('!guest.written','!guest.atomic','!depth_alias'):
            self.assertIn(unchanged,upload)
        returned=support.block(draw,'const auto destroy_image =')
        self.assertIn('pool_resources_retired',returned)
        self.assertIn('color_publication_complete',returned)
        teardown=support.block(source,'void DestroyPresenter(')
        self.assertLess(teardown.index('WaitForPresenterDeviceRetirement('),teardown.index('retained_graphics_sampled.Clear('))
        self.assertLess(teardown.index('retained_graphics_sampled.Clear('),teardown.index('presenter = {};'))


if __name__=='__main__':
    unittest.main()

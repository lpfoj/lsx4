"""Execute opt-in retired allocation checkout, never a Vulkan binding certificate."""
import hashlib
from pathlib import Path
import re
import subprocess
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as vulkan

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/gen5_retained_image_cache.h'
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
PREAMBLE = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "gen5_retained_image_cache.h"
#include <array>
#include <cassert>
#include <cstdlib>
#include <vector>
using namespace Lsx4::Ps5Desktop;
using Key=std::array<std::uint64_t,24>;
bool fail_new{};
void* operator new(std::size_t n){if(fail_new){fail_new=false;throw std::bad_alloc();}
 if(auto* p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void* p)noexcept{std::free(p);}
void operator delete(void* p,std::size_t)noexcept{std::free(p);}
auto capture(const std::vector<std::uint8_t>& bytes){
 auto p=std::make_unique<std::uint8_t[]>(bytes.size());
 std::memcpy(p.get(),bytes.data(),bytes.size());return p;}
'''


class RetiredSampledAllocationRefresh(unittest.TestCase):
    execute = vulkan.GraphicsPipelineBundleCache.execute

    def test_actual_checkout_full_bytes_unknown_refusal_and_original_take(self):
        self.execute(r'''
struct Resource{unsigned handle{};};
using Cache=Gen5RetainedImageCache<Key,Resource>;
using Result=Cache::RetiredRefreshResult;
int main(){
 Cache cache(32768,2);Key key{};std::vector<std::uint8_t> fresh(4096,0x27);
 unsigned destroyed{};auto destroy=[&](Resource& r){assert(r.handle);++destroyed;r={};};
 Resource initial{1};auto stored=capture(fresh);
 assert(!cache.Return(key,stored,fresh.size(),initial,4096,false,destroy));
 assert(initial.handle==1&&stored&&cache.EntryCount()==0);
 assert(cache.Return(key,stored,fresh.size(),initial,4096,true,destroy));
 Resource out{77};auto occupied=capture(fresh);auto* occupied_pointer=occupied.get();
 assert(cache.TakeRetiredForRefresh(key,fresh,out,occupied)==Result::Miss);
 assert(out.handle==77&&occupied.get()==occupied_pointer&&cache.EntryCount()==1);
 out={};occupied.reset();std::unique_ptr<std::uint8_t[]> snapshot;
 for(unsigned word=0;word<24;++word){auto different=key;different[word]=1;
  assert(cache.TakeRetiredForRefresh(different,fresh,out,snapshot)==Result::Miss);
  assert(!out.handle&&!snapshot&&cache.EntryCount()==1&&cache.RetainedBytes()==8192);}
 for(auto bytes:{std::size_t(0),fresh.size()-1,fresh.size()+1}){
  std::vector<std::uint8_t> wrong(bytes,0x27);
  assert(cache.TakeRetiredForRefresh(key,wrong,out,snapshot)==Result::Miss);
  assert(!out.handle&&!snapshot&&cache.EntryCount()==1&&cache.RetainedBytes()==8192);}
 // This checkout allocates nothing and transfers exclusive ownership.
 fail_new=true;assert(cache.TakeRetiredForRefresh(key,fresh,out,snapshot)==Result::SameContents);
 assert(fail_new);fail_new=false;
 assert(out.handle==1&&snapshot&&cache.EntryCount()==0&&cache.RetainedBytes()==0);
 assert(cache.stats.hits==1&&cache.stats.hit_source_bytes==fresh.size()&&cache.stats.changed==0);
 Resource absent;std::unique_ptr<std::uint8_t[]> absent_source;
 assert(cache.TakeRetiredForRefresh(key,fresh,absent,absent_source)==Result::Miss);
 assert(!absent.handle&&!absent_source); // A second draw cannot alias checked-out ownership.
 assert(cache.Return(key,snapshot,fresh.size(),out,4096,true,destroy));
 for(auto byte:{std::size_t(0),fresh.size()/2,fresh.size()-1}){
  const auto old=fresh[byte];fresh[byte]^=0x53;
  fail_new=true;assert(cache.TakeRetiredForRefresh(key,fresh,out,snapshot)==Result::ChangedContents);
  assert(fail_new);fail_new=false;
  assert(out.handle==1&&snapshot[byte]==old&&destroyed==0&&cache.EntryCount()==0);
  // The returned snapshot is OLD, not an assertion that fresh contents reached GPU.
  assert(std::memcmp(snapshot.get(),fresh.data(),fresh.size())!=0);
  snapshot=capture(fresh); // Model caller's separate successful refresh/publication.
  assert(cache.Return(key,snapshot,fresh.size(),out,4096,true,destroy));
 }
 assert(cache.stats.changed==3&&cache.stats.hits==1);
 // The OLD Take contract is deliberately destructive on changed contents.
 fresh.back()^=1;
 assert(!cache.Take(key,fresh,out,snapshot,destroy));
 assert(destroyed==1&&!out.handle&&!snapshot&&cache.EntryCount()==0);
 assert(cache.stats.changed==4&&cache.stats.hits==1);
}
''', preamble=PREAMBLE)

    def test_actual_owner_lease_pending_return_oom_budget_and_failure(self):
        self.execute(r'''
std::array<unsigned,16> dead{};
struct Allocation{unsigned id;explicit Allocation(unsigned n):id(n){}~Allocation(){++dead.at(id);}};
struct Resource{
 std::unique_ptr<Allocation> owner;
 Resource()=default;explicit Resource(unsigned id):owner(std::make_unique<Allocation>(id)){}
 Resource(Resource&&)noexcept=default;Resource& operator=(Resource&&)noexcept=default;
};
using Cache=Gen5RetainedImageCache<Key,Resource>;using Result=Cache::RetiredRefreshResult;
int main(){
 Cache cache(16384,2);Key a{},b{},c{};b[0]=1;c[0]=2;
 std::vector<std::uint8_t> bytes(4096,0x31);
 auto destroy=[](Resource& r){assert(r.owner);r={};};
 auto put=[&](Key key,unsigned id){Resource r(id);auto source=capture(bytes);
  assert(cache.Return(key,source,bytes.size(),r,4096,true,destroy));assert(!r.owner&&!source);};
 put(a,1);put(b,2);Resource out;std::unique_ptr<std::uint8_t[]> source;
 bytes.back()^=1;
 assert(cache.TakeRetiredForRefresh(a,bytes,out,source)==Result::ChangedContents);
 assert(out.owner&&out.owner->id==1&&!dead[1]);
 // Cache eviction/clear cannot destroy a caller-owned retired allocation.
 put(c,3);assert(cache.EntryCount()==2&&cache.RetainedBytes()==16384);
 cache.Clear(destroy);assert(dead[2]==1&&dead[3]==1&&dead[1]==0);
 Resource queued=std::move(out);auto queued_source=std::move(source);
 assert(!out.owner&&!source);
 // Model new accepted GPU work: it must not re-enter the cache while pending.
 assert(!cache.Return(a,queued_source,bytes.size(),queued,4096,false,destroy));
 assert(queued.owner&&queued_source&&dead[1]==0&&cache.EntryCount()==0);
 cache.Clear(destroy);assert(dead[1]==0);
 // Only the caller's separate retirement authority permits Return again.
 queued_source=capture(bytes);
 assert(cache.Return(a,queued_source,bytes.size(),queued,4096,true,destroy));
 cache.Clear(destroy);assert(dead[1]==1&&!queued.owner&&!queued_source);
 // Rejected-before-submission ownership may be destroyed by its caller.
 put(a,4);bytes.front()^=1;
 assert(cache.TakeRetiredForRefresh(a,bytes,out,source)==Result::ChangedContents);
 out={};source.reset();assert(dead[4]==1&&cache.EntryCount()==0);
 // Preserve old Return OOM behavior: no resource/source transfer on node failure.
 Resource failed(5);source=capture(bytes);auto* exact=source.get();
 fail_new=true;assert(!cache.Return(a,source,bytes.size(),failed,4096,true,destroy));
 assert(!fail_new&&failed.owner&&source.get()==exact&&dead[5]==0&&cache.EntryCount()==0);
 failed={};source.reset();assert(dead[5]==1);
 Resource oversized(6);source=capture(bytes);
 assert(!cache.Return(a,source,bytes.size(),oversized,16384,true,destroy));
 assert(oversized.owner&&source&&cache.RetainedBytes()==0);
 oversized={};source.reset();assert(dead[6]==1);
}
''', preamble=PREAMBLE)

    def test_actual_24word_key_fixed_creation_identity_and_device_scope(self):
        text = SOURCE.read_text()
        gfx = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        create = support.block(gfx, '    const auto create_image =')
        start = create.index('            const VkImageCreateInfo image_info{')
        ci = create[start:create.index(';', start)+1]
        start = gfx.index('        VkImageUsageFlags usage =', gfx.index('    const auto create_image ='))
        usage = gfx[start:gfx.index('        if (!create_image(', start)]
        self.assertIn('images[index], guest.width, guest.height,', gfx)
        self.assertIn('guest.type == 10u ? guest.depth : 1u,', gfx)
        self.assertIn('(guest.type == 11u || guest.type == 13u)', gfx)
        self.assertIn('usage, guest.type)', gfx)
        destroy = support.block(text, 'void DestroyPresenter(')
        self.assertLess(destroy.index('WaitForPresenterDeviceRetirement('),
                        destroy.index('retained_graphics_sampled.Clear('))
        self.assertLess(destroy.index('retained_graphics_sampled.Clear('), destroy.index('vkDestroyDevice('))
        types = support.block(text, 'VkImageType Gen5ComputeImageType(')
        views = support.block(text, 'VkImageViewType Gen5ComputeImageViewType(')
        preamble = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include <vulkan/vulkan.h>
#include "gen5_graphics_sampled_residency.h"
#include <cassert>
#include <tuple>
using namespace Lsx4::Ps5Desktop;
'''
        self.execute(types + '\n' + views + r'''
struct Binding{uint64_t guest_address=0x10000;unsigned type=9,width=32,height=64,depth=1;
 bool read=true,written=false,atomic=false;};
VkImageCreateInfo Creation(const Binding& guest,VkFormat format){
 struct{VkFormat format;}native{format};
 const unsigned width=guest.width,height=guest.height,guest_type=guest.type;
 const unsigned depth=guest.type==10?guest.depth:1;
 const unsigned layers=(guest.type==11||guest.type==13)?guest.depth:1;
''' + usage + '\n' + ci + r'''
 return image_info;
}
auto Identity(const VkImageCreateInfo& c){return std::tuple(c.imageType,c.format,c.extent.width,
 c.extent.height,c.extent.depth,c.mipLevels,c.arrayLayers,c.samples,c.tiling,c.usage,c.flags,c.sharingMode,c.initialLayout);}
auto KeyFor(const Binding& g,VkFormat format){AgcSampledMipZero mip{};
 return MakeGen5RetainedSampledKey(MakeGen5ImageUploadKey(g.guest_address,27,g.width,g.height,4,
  g.depth,8192,8192,mip),format,g.type,g.width,g.height,g.depth,VK_IMAGE_ASPECT_COLOR_BIT,8192,8192);}
int main(){
 Binding base;const auto key=KeyFor(base,VK_FORMAT_R8G8B8A8_UNORM);
 assert(key[16]==VK_FORMAT_R8G8B8A8_UNORM&&key[17]==base.type&&key[18]==base.width&&
  key[19]==base.height&&key[20]==base.depth&&key[21]==VK_IMAGE_ASPECT_COLOR_BIT&&key[22]==8192&&key[23]==8192);
 for(unsigned word=0;word<24;++word){auto different=key;different[word]^=1;assert(different!=key);}
 for(unsigned type:{8u,9u,10u,11u,13u})for(unsigned w:{1u,32u,640u})for(unsigned d:{1u,2u,6u}){
  auto g=base;g.type=type;g.width=w;g.depth=d;
  const auto ci=Creation(g,VK_FORMAT_R8G8B8A8_UNORM);
  assert(ci.flags==0&&ci.mipLevels==1&&ci.samples==VK_SAMPLE_COUNT_1_BIT&&
   ci.tiling==VK_IMAGE_TILING_OPTIMAL&&ci.sharingMode==VK_SHARING_MODE_EXCLUSIVE&&
   ci.initialLayout==VK_IMAGE_LAYOUT_UNDEFINED&&ci.queueFamilyIndexCount==0&&ci.pQueueFamilyIndices==nullptr);
  assert(ci.usage==(VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_SAMPLED_BIT));
  assert(KeyFor(g,VK_FORMAT_R8G8B8A8_UNORM)!=key||Identity(ci)==Identity(Creation(base,VK_FORMAT_R8G8B8A8_UNORM)));
  for(unsigned change=0;change<5;++change){auto other=g;auto fmt=VK_FORMAT_R8G8B8A8_UNORM;
   if(change==0)++other.width;if(change==1)++other.height;if(change==2)++other.depth;
   if(change==3)other.type=other.type==9?10:9;if(change==4)fmt=VK_FORMAT_R16G16B16A16_SFLOAT;
   assert(KeyFor(other,fmt)!=KeyFor(g,VK_FORMAT_R8G8B8A8_UNORM));}
 }
 for(unsigned bad=0;bad<6;++bad){auto g=base;bool depth_alias=false,capture=false;
  if(bad==0)g.read=false;if(bad==1)g.written=true;if(bad==2)g.atomic=true;
  if(bad==3)depth_alias=true;if(bad==4)capture=true;if(bad==5)g.type=0;
  assert(!Gen5CanRetainGraphicsSampled(true,g,depth_alias,capture,8192,8192,0));}
 // Device identity is NOT encoded by these words. The method grants NO binding
 // authority: a future adapter must use the SAME live Presenter/device cache.
 assert(KeyFor(base,VK_FORMAT_R8G8B8A8_UNORM)==key);
}
''', preamble=preamble)

    def test_original_methods_and_complete_ps4_header_tokens_unchanged(self):
        text = HEADER.read_text()
        self.assertEqual(hashlib.sha256(support.block(text, '    bool Take(').encode()).hexdigest(),
                         'a1e8cc51331e82b3c19c4b7fdfeddf2ada22a90df8924946425f3995b8b4418d')
        self.assertEqual(hashlib.sha256(support.block(text, '    bool Return(').encode()).hexdigest(),
                         'b66a839467e7120e240dd00c079c2517f41ab36fef31780a16e7e36d16555f6e')
        compiler = Path('C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/'
                        'toolchains/llvm/prebuilt/windows-x86_64/bin/clang++.exe')
        if not compiler.is_file():
            self.skipTest('Exact Android NDK clang is required for PS4 token proof')
        result = subprocess.run([str(compiler), '--target=aarch64-linux-android26', '-std=c++23',
            '-E', '-P', '-x', 'c++', '-'], input=re.sub(r'^\s*#include[^\n]*', '', text, flags=re.M),
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        tokens = re.findall(r'\w+|[^\s]', result.stdout)
        self.assertEqual(len(tokens), 932)
        self.assertEqual(hashlib.sha256('\0'.join(tokens).encode()).hexdigest(),
                         '291f46a3f58446c5092becc0fc31a22a4bbae5b8a4a066aa2a09fd87ae2ef38d')
        self.assertNotIn('TakeRetiredForRefresh', result.stdout)


if __name__ == '__main__':
    unittest.main()

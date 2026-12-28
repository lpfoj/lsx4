"""Final-publication admission/key only; actual converter/cache, no Vulkan calls."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as vk

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
PREAMBLE = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_published_sampled_image.h"
#include "gen5_shared_sampled_cache.h"
#include "agc_video_scanout.h"
#include "agc_native_swizzle.h"
#include "gen5_r8_microtile.h"
#include <cassert>
#include <atomic>
#include <cstdlib>
#include <vector>
#include <algorithm>
#include <cstring>
using namespace Lsx4::Ps5Desktop;
bool fail_new{};unsigned allocations{};
void* operator new(std::size_t n){if(fail_new){fail_new=false;throw std::bad_alloc();}
 ++allocations;if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}
void operator delete(void*p,std::size_t)noexcept{std::free(p);}
template<class T>T handle(uint64_t n){return (T)(uintptr_t)n;}
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
struct Fixture {
 Gen5PublishedSampledImage shape{0x10000,128,64,27,4,VK_FORMAT_R8G8B8A8_UNORM,65536,32768};
 Gen5PendingPoolReleaseProof proof{true,true,false,7,8,true,true};
 Gen5PublishedSampledReceipt receipt{};
 VkImageCreateInfo image{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,nullptr,0,VK_IMAGE_TYPE_2D,
  VK_FORMAT_R8G8B8A8_UNORM,{128,64,1},1,1,VK_SAMPLE_COUNT_1_BIT,VK_IMAGE_TILING_OPTIMAL,
  VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT,
  VK_SHARING_MODE_EXCLUSIVE,0,nullptr,VK_IMAGE_LAYOUT_UNDEFINED};
 VkImageViewCreateInfo view{VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,nullptr,0,handle<VkImage>(3),
  VK_IMAGE_VIEW_TYPE_2D,VK_FORMAT_R8G8B8A8_UNORM,
  {VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY},
  {VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1}};
 std::vector<uint8_t> source=std::vector<uint8_t>(65536,0xa7);
 Fixture(){receipt.enabled=receipt.final_release=receipt.native_color=receipt.exclusive_owner=true;
  receipt.sampled_creation_admitted=true;receipt.device=receipt.producer_device=handle<VkDevice>(1);
  receipt.device_generation=receipt.producer_generation=17;receipt.image=handle<VkImage>(3);
  receipt.memory=handle<VkDeviceMemory>(4);receipt.identity_view=handle<VkImageView>(5);
  receipt.allocation_bytes=65536;receipt.retired_layout=VK_IMAGE_LAYOUT_GENERAL;}
 bool Admit(Gen5PublishedSampledKey& out)const{return Gen5CanSeedPublishedSampledImage(
  proof,receipt,shape,image,view,source,out);}
};
'''


class PublishedSampledImage(unittest.TestCase):
    execute = vk.GraphicsPipelineBundleCache.execute

    def test_actual_format_storage_converter_and_existing_24word_key(self):
        text = SOURCE.read_text()
        functions = '\n'.join(support.block(text, name) + (';' if name.startswith('struct ') else '')
            for name in ('struct Gen5GuestFormat {', 'Gen5GuestFormat GetGen5GuestFormat(',
                         'Gen5GuestFormat GetGen5RenderTargetFormat(', 'bool GetGen5SwizzlePattern(',
                         'std::size_t Gen5GuestImageStorageBytes(', 'bool TransformGen5GuestImage('))
        self.execute(functions + r'''
int main(){
 for(unsigned format=0;format<256;++format){auto f=GetGen5GuestFormat(format);
  auto bytes=Gen5PublishedSampledElementBytes(f.vulkan);
  if(bytes)assert(bytes==f.element_bytes&&f.block_width==1&&f.block_height==1);
  if(f.block_width>1||f.block_height>1)assert(!bytes);
 }
 for(unsigned layout=0;layout<16;++layout)for(unsigned number=0;number<10;++number)
 for(unsigned order=0;order<3;++order){auto f=GetGen5RenderTargetFormat(layout,number,order);
  if(auto bytes=Gen5PublishedSampledElementBytes(f.vulkan))assert(bytes==f.element_bytes);
 }
 const std::array formats{VK_FORMAT_R8_UNORM,VK_FORMAT_R16_UNORM,VK_FORMAT_R8G8B8A8_UNORM,
  VK_FORMAT_R16G16B16A16_SFLOAT,VK_FORMAT_R32G32B32A32_SFLOAT};
 for(auto format:formats)for(unsigned tile:{0u,5u,9u,24u,27u})
 for(auto dims:{std::pair{128u,32u},std::pair{257u,33u},std::pair{640u,360u},std::pair{960u,540u}}){
  auto [w,h]=dims;auto bytes=Gen5PublishedSampledElementBytes(format);
  Gen5PublishedSampledImage s{0x20000,w,h,tile,bytes,format,0,size_t(w)*h*bytes};
  auto actual=Gen5GuestImageStorageBytes(w,h,tile,bytes);
  if(tile==24&&bytes==16){assert(!Gen5PublishedSampledStorageBytes(s));continue;}
  s.guest_bytes=actual;assert(actual&&Gen5PublishedSampledStorageBytes(s)==actual);
  assert(Gen5PublishedSampledShapeEligible(s));
  std::vector<uint8_t> canonical(actual+32,0x91),linear(s.linear_bytes),roundtrip(s.linear_bytes+32,0xef);
  for(size_t i=0;i<linear.size();++i)linear[i]=uint8_t(i*17+(i>>9)+1);
  auto complete=std::span<uint8_t>(canonical).subspan(16,actual);
  assert(TransformGen5GuestImage(false,linear,complete,tile,w,h,bytes,true,0,false,false,false));
  assert(TransformGen5GuestImage(true,complete,std::span(roundtrip).subspan(16,s.linear_bytes),tile,w,h,bytes,true,0,false,false,false));
  assert(std::equal(linear.begin(),linear.end(),roundtrip.begin()+16));
  for(unsigned i=0;i<16;++i)assert(canonical[i]==0x91&&canonical[actual+16+i]==0x91&&
   roundtrip[i]==0xef&&roundtrip[s.linear_bytes+16+i]==0xef);
  Gen5PublishedSampledKey got{};assert(TryMakeGen5PublishedSampledKey(s,complete,got));
  auto expected=MakeGen5RetainedSampledKey(MakeGen5ImageUploadKey(s.address,tile,w,h,bytes,1,actual,s.linear_bytes,{}),
   format,9,w,h,1,VK_IMAGE_ASPECT_COLOR_BIT,s.linear_bytes,actual);
  assert(got==expected);for(unsigned i=8;i<16;++i)assert(!got[i]);
 }
}
''', PREAMBLE)

    def test_every_this_publication_receipt_create_view_field_and_refusal_transaction(self):
        self.execute(r'''
int main(){Fixture f;Gen5PublishedSampledKey original;original.fill(0xdeadbeef);auto key=original;
 assert(f.Admit(key)&&key!=original);auto allocation_count=allocations;
 for(unsigned i=0;i<100;++i)assert(f.Admit(key));assert(allocations==allocation_count);
 auto reject=[&](auto change){Fixture v;change(v);auto out=original;assert(!v.Admit(out)&&out==original);};
 reject([](auto&v){v.proof.active_before=false;});reject([](auto&v){v.proof.dirty_before=false;});
 reject([](auto&v){v.proof.stale_before=true;});reject([](auto&v){v.proof.publish_result=false;});
 reject([](auto&v){v.proof.retirement_proven=false;});reject([](auto&v){v.proof.publishes_after=7;});
 reject([](auto&v){v.proof.publishes_after=9;});
 reject([](auto&v){v.proof.publishes_before=UINT64_MAX;v.proof.publishes_after=0;});
 reject([](auto&v){v.receipt.enabled=false;});reject([](auto&v){v.receipt.final_release=false;});
 reject([](auto&v){v.receipt.native_color=false;});reject([](auto&v){v.receipt.exclusive_owner=false;});
 reject([](auto&v){v.receipt.device_failed=true;});reject([](auto&v){v.receipt.sampled_creation_admitted=false;});
 reject([](auto&v){v.receipt.capture=true;});reject([](auto&v){v.receipt.depth_alias=true;});
 reject([](auto&v){v.receipt.metadata_alias=true;});reject([](auto&v){v.receipt.device={};});
 reject([](auto&v){v.receipt.producer_device=handle<VkDevice>(9);});
 reject([](auto&v){v.receipt.device_generation=0;});reject([](auto&v){++v.receipt.producer_generation;});
 reject([](auto&v){v.receipt.image={};});reject([](auto&v){v.receipt.memory={};});
 reject([](auto&v){v.receipt.identity_view={};});reject([](auto&v){v.receipt.allocation_bytes=0;});
 reject([](auto&v){v.receipt.retired_layout=VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;});
 reject([](auto&v){v.image.sType=VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO;});
 reject([](auto&v){v.image.pNext=&v;});reject([](auto&v){v.image.flags=VK_IMAGE_CREATE_MUTABLE_FORMAT_BIT;});
 reject([](auto&v){v.image.imageType=VK_IMAGE_TYPE_3D;});reject([](auto&v){v.image.format=VK_FORMAT_R32_UINT;});
 reject([](auto&v){++v.image.extent.width;});reject([](auto&v){++v.image.extent.height;});
 reject([](auto&v){v.image.extent.depth=2;});reject([](auto&v){v.image.mipLevels=2;});
 reject([](auto&v){v.image.arrayLayers=2;});reject([](auto&v){v.image.samples=VK_SAMPLE_COUNT_2_BIT;});
 reject([](auto&v){v.image.tiling=VK_IMAGE_TILING_LINEAR;});
 for(auto bit:{VK_IMAGE_USAGE_SAMPLED_BIT,VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT,
  VK_IMAGE_USAGE_TRANSFER_SRC_BIT,VK_IMAGE_USAGE_TRANSFER_DST_BIT})reject([&](auto&v){v.image.usage&=~bit;});
 reject([](auto&v){v.image.usage|=VK_IMAGE_USAGE_STORAGE_BIT;});
 reject([](auto&v){v.image.sharingMode=VK_SHARING_MODE_CONCURRENT;});
 reject([](auto&v){v.image.queueFamilyIndexCount=1;});
 unsigned queue{};reject([&](auto&v){v.image.pQueueFamilyIndices=&queue;});
 reject([](auto&v){v.image.initialLayout=VK_IMAGE_LAYOUT_GENERAL;});
 reject([](auto&v){v.view.sType=VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO;});
 reject([](auto&v){v.view.pNext=&v;});reject([](auto&v){v.view.flags=1;});
 reject([](auto&v){v.view.image=handle<VkImage>(7);});reject([](auto&v){v.view.viewType=VK_IMAGE_VIEW_TYPE_2D_ARRAY;});
 reject([](auto&v){v.view.format=VK_FORMAT_R32_UINT;});
 reject([](auto&v){v.view.components.r=VK_COMPONENT_SWIZZLE_R;});
 reject([](auto&v){v.view.components.g=VK_COMPONENT_SWIZZLE_G;});
 reject([](auto&v){v.view.components.b=VK_COMPONENT_SWIZZLE_B;});
 reject([](auto&v){v.view.components.a=VK_COMPONENT_SWIZZLE_A;});
 reject([](auto&v){v.view.subresourceRange.aspectMask|=VK_IMAGE_ASPECT_DEPTH_BIT;});
 reject([](auto&v){v.view.subresourceRange.baseMipLevel=1;});reject([](auto&v){v.view.subresourceRange.levelCount=2;});
 reject([](auto&v){v.view.subresourceRange.baseArrayLayer=1;});reject([](auto&v){v.view.subresourceRange.layerCount=2;});
 reject([](auto&v){v.shape.address=0;});reject([](auto&v){++v.shape.address;});
 reject([](auto&v){v.shape.address=UINT64_MAX-255;});reject([](auto&v){v.shape.width=8193;});
 reject([](auto&v){v.shape.height=0;});reject([](auto&v){v.shape.tile=28;});
 reject([](auto&v){v.shape.format=VK_FORMAT_BC1_RGBA_UNORM_BLOCK;});
 reject([](auto&v){v.shape.element_bytes=8;});reject([](auto&v){--v.shape.guest_bytes;});
 reject([](auto&v){--v.shape.linear_bytes;});reject([](auto&v){v.source.pop_back();});
 auto shape=f.shape;shape.width=4096;shape.height=2049;shape.guest_bytes=Gen5PublishedSampledStorageBytes(shape);
 shape.linear_bytes=size_t(shape.width)*shape.height*4;assert(!Gen5PublishedSampledShapeEligible(shape));
 auto out=original;assert(!TryMakeGen5PublishedSampledKey(f.shape,{},out)&&out==original);
 // No reads or fake source allocation are required for optional pre-create selection.
 assert(Gen5PublishedSampledShapeEligible(f.shape));
}
''', PREAMBLE)

    def test_actual_existing_cache_full_fresh_padding_owner_eviction_and_failures(self):
        self.execute(r'''
struct Resource{unsigned id{};};struct Destroy{unsigned*count;void operator()(Resource&r)noexcept{if(r.id)++*count;r={};}};
int main(){Fixture f;Gen5PublishedSampledKey key{};assert(f.Admit(key));unsigned destroyed{};
 using Cache=Gen5SharedSampledCache<Gen5PublishedSampledKey,Resource,Destroy>;
 Cache cache(4*65536,2);auto source=std::make_unique<uint8_t[]>(f.source.size());
 std::memcpy(source.get(),f.source.data(),f.source.size());Resource image{1};
 auto ready=cache.AdoptRetired(key,source,f.source.size(),image,65536,17,{true,true,true},{&destroyed});
 assert(ready&&!source&&!image.id);auto fresh=f.source;assert(cache.FindReady(key,fresh,17)==ready);
 fresh.back()^=1;assert(!cache.FindReady(key,fresh,17)); // Dirty padding is NOT ignored.
 fresh=f.source;fresh[0]^=1;assert(!cache.FindReady(key,fresh,17));
 assert(!cache.FindReady(key,std::span(f.source).first(f.source.size()-1),17));
 assert(!cache.FindReady(key,f.source,18));auto wrong=key;++wrong[17];assert(!cache.FindReady(wrong,f.source,17));
 assert(ready->Source().back()==0xa7&&ready->ResourceValue().id==1);
 cache.ClearLookup();assert(cache.LiveOwners()==1&&destroyed==0);ready.reset();
 assert(cache.LiveOwners()==0&&cache.LiveBytes()==0&&destroyed==1);
 auto candidate=std::make_unique<uint8_t[]>(f.source.size());auto*owned=candidate.get();Resource resource{2};
 auto unchanged=f.source;fail_new=true;
 auto refused=cache.AdoptRetired(key,candidate,f.source.size(),resource,65536,17,{true,true,true},{&destroyed});
 assert(!refused&&candidate.get()==owned&&resource.id==2&&cache.LiveOwners()==0&&destroyed==1);
 Cache budget(65536,2);refused=budget.AdoptRetired(key,candidate,f.source.size(),resource,65536,17,{true,true,true},{&destroyed});
 assert(!refused&&candidate.get()==owned&&resource.id==2&&f.source==unchanged);
 // Helper never invents image retirement from canonical S or any cache pin.
 f.proof.retirement_proven=false;auto before=key;
 assert(!f.Admit(key)&&key==before&&candidate.get()==owned&&resource.id==2);
 Destroy{&destroyed}(resource);assert(destroyed==2);
}
''', PREAMBLE)

    def test_ps4_header_preprocessing_has_no_experiment_types_or_vulkan_dependency(self):
        self.execute(r'''
#ifdef VK_VERSION_1_0
#error PS5-only header leaked Vulkan into PS4
#endif
namespace Lsx4::Ps5Desktop { struct Gen5PublishedSampledImage {}; struct Gen5PublishedSampledReceipt {}; }
int main(){}
''', '#include "gen5_published_sampled_image.h"\n')


if __name__ == '__main__':
    unittest.main()

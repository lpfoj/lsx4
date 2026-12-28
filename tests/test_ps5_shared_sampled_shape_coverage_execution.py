"""Execute the actual wider predicate/format/key/CI; no device or native build."""
from pathlib import Path
import hashlib
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as vulkan

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'
ARCHIVE = Path('F:/lsx4-astro-diagnostics-20261010/sons-shared-sampled-pins-built-source-20261017/vulkan_presenter.cpp')
BASELINE_SHA = '6b6dd92380c0097c5378517d1856ce54e42ba0e3b97329485300bdec713c9202'
OUTSIDE_PREDICATE_SHA = '4b502bcb85bc907342d36a64aef10ad833d68db6ccfc160ab9a69dff45eefb4b'
PREAMBLE = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include <vulkan/vulkan.h>
#include "gen5_shared_sampled_cache.h"
#include "gen5_graphics_sampled_residency.h"
#include "gen5_snapshot_scratch.h"
#include "gen5_final_owner_allocation_pool.h"
#include <cassert>
#include <algorithm>
#include <limits>
#include <vector>
using namespace Lsx4::Ps5Desktop;
struct Binding{uint64_t guest_address=0x20000;uint32_t type=9,width=17,height=13,depth=1,format=169,tile_mode=27;
 bool read=true,written{},atomic{};};
using Gen5ImageAllocationKey=std::array<uint64_t,16>;
struct Creation {VkImageCreateInfo image{};VkImageViewCreateInfo view{};uint64_t generation{};bool admitted{};};
struct Image{VkImage image{};VkDeviceMemory memory{};VkImageView view{};VkDeviceSize allocation_bytes{};
 VkFormat format=VK_FORMAT_UNDEFINED;uint32_t element_width{},element_height{},element_bytes{},aspect_mask=VK_IMAGE_ASPECT_COLOR_BIT,array_layers=1;
 AgcSampledMipZero sampled_mip_zero{};bool pending_adopted{},retained_hit{},allocation_pool_eligible{},pending_pool_candidate{};
 std::unique_ptr<uint8_t[]> retained_source;std::array<uint64_t,16>allocation_key{};Creation published_sampled_creation;};
'''


class SharedSampledShapeCoverage(unittest.TestCase):
    execute = vulkan.GraphicsPipelineBundleCache.execute

    def actual(self):
        text = SOURCE.read_text()
        old = ARCHIVE.read_text()
        self.assertEqual(hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),BASELINE_SHA)
        formats = support.block(text,'struct Gen5GuestFormat {')+';\n'+support.block(text,'Gen5GuestFormat GetGen5GuestFormat(')
        predicate = 'template<class Binding,class Image>\n'+support.block(text,'bool Gen5SharedSampledCreationCandidate(')
        original = 'template<class Binding,class Image>\n'+support.block(old,'bool Gen5SharedSampledCreationCandidate(').replace(
            'Gen5SharedSampledCreationCandidate','OriginalSharedSampledCreationCandidate',1)
        return formats+'\n'+predicate+'\n'+original+r'''
Image ActualImage(const Binding& b,bool force_uint=false){auto f=GetGen5GuestFormat(b.format,force_uint);Image n;
 n.format=f.vulkan;n.element_bytes=f.element_bytes;n.element_width=(b.width+f.block_width-1)/f.block_width;
 n.element_height=(b.height+f.block_height-1)/f.block_height;return n;}
'''

    def test_actual_format_geometry_all_bc_and_plain_and_old_force_uint(self):
        self.execute(self.actual()+r'''
int main(){
 constexpr std::array ordinary{1u,5u,7u,11u,13u,14u,18u,20u,21u,22u,23u,27u,29u,36u,56u,60u,
   62u,64u,65u,69u,71u,75u,77u,128u,129u,130u};
 unsigned bc_formats{};
 for(unsigned fmt=0;fmt<256;++fmt){auto f=GetGen5GuestFormat(fmt);
  if(f.block_width==4&&f.block_height==4){assert(fmt>=169&&fmt<=182);++bc_formats;
   assert(f.element_bytes==8||f.element_bytes==16);
   for(unsigned width:{1u,2u,3u,4u,5u,17u,20u,31u,32u,33u,127u,130u,8191u})
    for(unsigned height:{1u,2u,4u,5u,13u,16u,17u,129u}){Binding b;b.format=fmt;b.width=width;b.height=height;
     auto n=ActualImage(b);assert(Gen5SharedSampledCreationCandidate(true,b,n,false,false));
     auto wrong=ActualImage(b);++wrong.element_width;assert(!Gen5SharedSampledCreationCandidate(true,b,wrong,false,false));
     wrong=ActualImage(b);++wrong.element_height;assert(!Gen5SharedSampledCreationCandidate(true,b,wrong,false,false));
     wrong=ActualImage(b);wrong.element_bytes=f.element_bytes==8?16:8;assert(!Gen5SharedSampledCreationCandidate(true,b,wrong,false,false));
    }
  }else if(f.vulkan!=VK_FORMAT_UNDEFINED){assert(f.block_width==1&&f.block_height==1);}
 }
 assert(bc_formats==14);
 for(unsigned fmt:ordinary){Binding b;b.format=fmt;auto n=ActualImage(b);
  assert(n.element_width==b.width&&n.element_height==b.height);
  assert(Gen5SharedSampledCreationCandidate(true,b,n,false,false));
  if(n.element_bytes>=4)assert(OriginalSharedSampledCreationCandidate(true,b,n,false,false));
  else assert(!OriginalSharedSampledCreationCandidate(true,b,n,false,false));
  // Descriptor-selected UINT still follows the old actual native format;
  // raw guest format is not substituted for the CI's R32_UINT interpretation.
  auto force=ActualImage(b,true);assert(force.format==VK_FORMAT_R32_UINT);
  assert(Gen5SharedSampledCreationCandidate(true,b,force,false,false)==OriginalSharedSampledCreationCandidate(true,b,force,false,false));
 }
 Binding b;auto n=ActualImage(b);
 for(unsigned mode=0;mode<15;++mode){auto v=b;auto im=ActualImage(b);bool selected=true,alias=false,capture=false;
  if(mode==0)selected=false;if(mode==1)alias=true;if(mode==2)capture=true;if(mode==3)v.guest_address=0;
  if(mode==4)v.type=11;if(mode==5)v.depth=2;if(mode==6)v.read=false;if(mode==7)v.written=true;if(mode==8)v.atomic=true;
  if(mode==9)im.sampled_mip_zero.active=true;if(mode==10)im.aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT;
  if(mode==11)im.pending_adopted=true;if(mode==12)im.format=VK_FORMAT_UNDEFINED;
  if(mode==13)im.format=VK_FORMAT_BC1_RGB_UNORM_BLOCK;if(mode==14)im.format=VK_FORMAT_ETC2_R8G8B8_UNORM_BLOCK;
  assert(!Gen5SharedSampledCreationCandidate(selected,v,im,alias,capture));
 }
 // Overflow-safe ceil is not itself CI admission; invalid raw extents remain
 // rejected by the unchanged outer shape/actual Vulkan property validation.
 for(unsigned huge:{UINT32_MAX,UINT32_MAX-1,UINT32_MAX-2,UINT32_MAX-3}){
  b.width=huge;b.height=huge;n=ActualImage(Binding{});
  n.element_width=huge/4+(huge%4!=0);n.element_height=n.element_width;
  assert(Gen5SharedSampledCreationCandidate(true,b,n,false,false));
  n.element_width=0;assert(!Gen5SharedSampledCreationCandidate(true,b,n,false,false));
 }
 b=Binding{};b.width=0;n=ActualImage(b);assert(!Gen5SharedSampledCreationCandidate(true,b,n,false,false));
 b=Binding{};b.height=0;n=ActualImage(b);assert(!Gen5SharedSampledCreationCandidate(true,b,n,false,false));
}
''',preamble=PREAMBLE)

    def test_actual_full_24_word_key_fresh_padding_and_two_readonly_pins(self):
        self.execute(self.actual()+r'''
using Key=std::array<uint64_t,24>;struct Resource{unsigned handle{};};
unsigned destroyed{};struct Delete{void operator()(Resource&r)noexcept{assert(r.handle==7);++destroyed;r={};}};
using Cache=Gen5SharedSampledCache<Key,Resource,Delete>;
Key ActualKey(const Binding& b,const Image& n,size_t guest,size_t linear){return MakeGen5RetainedSampledKey(
 MakeGen5ImageUploadKey(b.guest_address,b.tile_mode,n.element_width,n.element_height,n.element_bytes,1,guest,linear,n.sampled_mip_zero),
 n.format,b.type,b.width,b.height,b.depth,n.aspect_mask,linear,guest);}
int main(){Binding b;auto n=ActualImage(b);constexpr size_t S=2048,L=512;
 auto key=ActualKey(b,n,S,L);Cache cache;std::vector<uint8_t>canonical(S,0x42);canonical.back()=0xD7;
 auto owned=std::make_unique<uint8_t[]>(S);std::memcpy(owned.get(),canonical.data(),S);Resource resource{7};
 auto initial=cache.AdoptRetired(key,owned,S,resource,4096,11,{true,true,true},Delete{});assert(initial&&!owned&&!resource.handle);initial.reset();
 unsigned fresh_reads{};Gen5SnapshotScratch scratch;
 const auto lookup=[&](const Key& k){auto snapshot=scratch.Acquire(S);assert(snapshot.ReadAll([&](void*p,size_t size){
  ++fresh_reads;assert(size==S);std::memcpy(p,canonical.data(),size);return true;}));return cache.FindReady(k,snapshot.Bytes(),11);};
 auto a=lookup(key),c=lookup(key);assert(a&&c&&a.get()==c.get()&&a->ResourceValue().handle==7&&cache.stats.busy_shared_hits==1&&fresh_reads==2);
 for(unsigned fmt:{170u,175u,176u}){auto other=b;other.format=fmt;auto im=ActualImage(other);
  assert(im.element_width==n.element_width&&im.element_height==n.element_height&&im.element_bytes==n.element_bytes);
  auto different=ActualKey(other,im,S,L);assert(different!=key);assert(!lookup(different));}
 // Width17 and20 use the SAME5 BC blocks, but raw Vulkan extents differ.
 auto raw=b;raw.width=20;auto same_blocks=ActualImage(raw);assert(same_blocks.element_width==n.element_width);
 assert(ActualKey(raw,same_blocks,S,L)!=key&&!lookup(ActualKey(raw,same_blocks,S,L)));
 for(size_t i=0;i<key.size();++i){auto changed=key;changed[i]^=1;assert(!lookup(changed));}
 canonical.back()^=1;assert(!lookup(key));canonical.back()^=1;assert(lookup(key));
 assert(!cache.FindReady(key,std::span(canonical).first(S-1),11)&&!cache.FindReady(key,canonical,12));
 cache.ClearLookup();assert(cache.LiveOwners()==1&&!destroyed);a.reset();assert(!destroyed);c.reset();assert(destroyed==1);
}
''',preamble=PREAMBLE)

    def test_actual_create_image_ci_keeps_raw_extents_format_usage_and_caps(self):
        text=SOURCE.read_text()
        gfx=support.block(text,'bool ExecuteVulkanGen5Graphics(')
        create=support.block(gfx,'    const auto create_image =')+';\n'
        features=support.block(text,'bool Gen5ImageFormatFeaturesSupported(')
        image_type=support.block(text,'VkImageType Gen5ComputeImageType(')
        view_type=support.block(text,'VkImageViewType Gen5ComputeImageViewType(')
        retained=support.block(text,'struct Gen5RetainedImage {')+';\n'
        self.execute(self.actual()+features+image_type+view_type+retained+r'''
using NativeImage=Image;
template<class T>T H(uintptr_t n){return (T)n;}
struct Pool{template<class...T>bool Take(T&&...){return false;}};
struct Caps{bool enabled=true;struct Query{VkFormat format;VkImageType type;VkImageTiling tiling;VkImageUsageFlags usage;VkImageCreateFlags flags;};
 VkFormatProperties FormatProperties(VkPhysicalDevice,VkFormat){VkFormatProperties p{};p.optimalTilingFeatures=enabled?~0u:0u;return p;}
 struct Result{VkResult result;VkImageFormatProperties limits;};Result ImageProperties(VkPhysicalDevice,Query){Result r{};r.result=VK_SUCCESS;
 r.limits.maxExtent={8192,8192,1};r.limits.maxMipLevels=1;r.limits.maxArrayLayers=1;r.limits.sampleCounts=VK_SAMPLE_COUNT_1_BIT;return r;}};
unsigned recycled_destroys{};struct DirectImage{void operator()(Gen5RetainedImage&r)noexcept{assert(r.image);++recycled_destroys;r={};}};
using SharedImagePool=Gen5FinalOwnerAllocationPool<Gen5ImageAllocationKey,Gen5RetainedImage,DirectImage>;
struct Presenter{VkDevice device=H<VkDevice>(1);VkPhysicalDevice physical_device=H<VkPhysicalDevice>(1);Caps gen5_format_capabilities;
 Pool retired_graphics_images;bool pending_image_pool_diagnostic{},shared_image_allocation_flow{},graphics_readonly_buffers_diagnostic{};
 uint64_t graphics_pipeline_device_generation=1;
 SharedImagePool shared_image_allocations;};
VkImageCreateInfo last_ci{};VkImageViewCreateInfo last_view{};unsigned creates{};
VKAPI_ATTR VkResult VKAPI_CALL vkCreateImage(VkDevice,const VkImageCreateInfo*p,const VkAllocationCallbacks*,VkImage*out){last_ci=*p;++creates;*out=H<VkImage>(1);return VK_SUCCESS;}
VKAPI_ATTR void VKAPI_CALL vkGetImageMemoryRequirements(VkDevice,VkImage,VkMemoryRequirements*r){r->size=8192;r->memoryTypeBits=1;}
uint32_t FindMemoryType(Presenter&,uint32_t,VkMemoryPropertyFlags flags){assert(flags==VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);return 0;}
VKAPI_ATTR VkResult VKAPI_CALL vkAllocateMemory(VkDevice,const VkMemoryAllocateInfo*,const VkAllocationCallbacks*,VkDeviceMemory*out){*out=H<VkDeviceMemory>(2);return VK_SUCCESS;}
VKAPI_ATTR VkResult VKAPI_CALL vkBindImageMemory(VkDevice,VkImage,VkDeviceMemory,VkDeviceSize){return VK_SUCCESS;}
VKAPI_ATTR VkResult VKAPI_CALL vkCreateImageView(VkDevice,const VkImageViewCreateInfo*p,const VkAllocationCallbacks*,VkImageView*out){last_view=*p;*out=H<VkImageView>(3);return VK_SUCCESS;}
int main(){Presenter presenter;bool reuse_images=false;VkResult image_create_failure=VK_SUCCESS;
''' + create+r'''
 constexpr auto usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_SAMPLED_BIT;
 for(unsigned fmt:{1u,5u,7u,11u,13u,14u,18u,128u,129u,169u,170u,171u,172u,173u,174u,175u,176u,177u,178u,179u,180u,181u,182u}){
  Binding b;b.format=fmt;auto n=ActualImage(b);assert(Gen5SharedSampledCreationCandidate(true,b,n,false,false));
  assert(create_image(n,b.width,b.height,1,1,usage,b.type));
  assert(last_ci.imageType==VK_IMAGE_TYPE_2D&&last_ci.format==n.format&&last_ci.extent.width==17&&last_ci.extent.height==13&&last_ci.extent.depth==1);
  assert(last_ci.usage==usage&&last_ci.mipLevels==1&&last_ci.arrayLayers==1&&last_ci.samples==VK_SAMPLE_COUNT_1_BIT);
  assert(last_ci.flags==0&&last_ci.tiling==VK_IMAGE_TILING_OPTIMAL&&last_ci.sharingMode==VK_SHARING_MODE_EXCLUSIVE&&last_ci.initialLayout==VK_IMAGE_LAYOUT_UNDEFINED);
  assert(last_view.format==n.format&&last_view.viewType==VK_IMAGE_VIEW_TYPE_2D&&last_view.components.r==VK_COMPONENT_SWIZZLE_IDENTITY);
  assert(last_view.subresourceRange.aspectMask==VK_IMAGE_ASPECT_COLOR_BIT&&last_view.subresourceRange.levelCount==1&&last_view.subresourceRange.layerCount==1);
  presenter.gen5_format_capabilities.enabled=false;auto denied=ActualImage(b);auto before=creates;
  assert(!create_image(denied,b.width,b.height,1,1,usage,b.type)&&creates==before);presenter.gen5_format_capabilities.enabled=true;
 }
 // Actual production CI construction -> final-owner recycler -> exact checkout.
 // A same-block-count/different-raw-extent image MUST still create its own CI.
 presenter.shared_image_allocation_flow=true;reuse_images=true;
 assert(presenter.shared_image_allocations.Open({1,1}));Binding b;auto first=ActualImage(b);
 auto before=creates;assert(create_image(first,17,13,1,1,usage,9)&&creates==before+1);
 auto key=first.allocation_key;auto handle=first.image;
 Gen5RetainedImage resource{first.image,first.memory,first.view,first.allocation_bytes};first={};
 auto final_owner=presenter.shared_image_allocations.MakeDeleter({{1,1},key,resource.allocation_bytes,true},DirectImage{});
 final_owner(resource);assert(!resource.image&&!recycled_destroys);
 auto next=ActualImage(b);assert(create_image(next,17,13,1,1,usage,9));
 assert(creates==before+1&&next.image==handle&&!next.retained_hit); // allocation ONLY, not a content-cache HIT
 resource={next.image,next.memory,next.view,next.allocation_bytes};next={};final_owner(resource);
 auto other=ActualImage(b);assert(create_image(other,20,13,1,1,usage,9)&&creates==before+2);
 presenter.gen5_format_capabilities.enabled=false;auto denied=ActualImage(b);
 assert(!create_image(denied,17,13,1,1,usage,9)); // feature gate runs before ANY recycle checkout
 assert(presenter.shared_image_allocations.Snapshot().entries==1);
 presenter.gen5_format_capabilities.enabled=true;presenter.graphics_pipeline_device_generation=2;
 auto generation=ActualImage(b);assert(create_image(generation,17,13,1,1,usage,9)&&creates==before+3);
 presenter.shared_image_allocations.Close();assert(recycled_destroys==1);
}
''',preamble=PREAMBLE)

    def test_only_predicate_changed_and_whole_ps4_preprocess_exact_baseline(self):
        raw=SOURCE.read_bytes();old=ARCHIVE.read_bytes()
        self.assertEqual(hashlib.sha256(old).hexdigest(),BASELINE_SHA)
        predicate=support.block(raw.decode(),'bool Gen5SharedSampledCreationCandidate(')
        self.assertEqual(hashlib.sha256(raw.replace(predicate.encode(),b'<EXACT_PREDICATE>',1)).hexdigest(),OUTSIDE_PREDICATE_SHA)
        compiler,env,msvc=support.compiler_command();results=[]
        with tempfile.TemporaryDirectory(prefix='lsx4-shared-shape-ps4-') as directory:
            cpp=Path(directory)/'test.cpp'
            for data in (old,raw):
                text=re.sub(r'^\s*#include[^\n]*','',data.decode(),flags=re.M).replace('__LINE__','TEST_SOURCE_LINE')
                cpp.write_text('#define __ANDROID__ 1\n'+text)
                args=['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]
                result=subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                results.append(re.findall(r'\w+|[^\s]',result.stdout))
        self.assertEqual(results[0],results[1])


if __name__=='__main__':
    unittest.main(verbosity=2)

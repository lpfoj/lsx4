"""Actual published GPU-source admission, copy commands and strong-owner lifetime."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as vk

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
PREAMBLE = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_published_attachment_copy.h"
#include "gen5_shared_sampled_cache.h"
#include "gen5_deferred_draw_admission.h"
#include <cassert>
#include <cstring>
#include <vector>
#include <algorithm>
using namespace Lsx4::Ps5Desktop;
template<class T>T h(uint64_t n){return (T)(uintptr_t)n;}
struct Resource {VkImage image{};VkDeviceMemory memory{};VkImageView view{};
 VkImageLayout retired_layout{VK_IMAGE_LAYOUT_GENERAL};VkImageUsageFlags creation_usage{};};
struct Delete {unsigned* destroyed;void operator()(Resource& r)noexcept{if(r.image)++*destroyed;r={};}};
using Cache=Gen5SharedSampledCache<Gen5PublishedSampledKey,Resource,Delete>;
struct Fixture {
 unsigned destroyed{},reads{};bool allowed=true;Cache cache{4*65536,2};
 Gen5PublishedSampledImage shape{0x10000,128,64,27,4,VK_FORMAT_R8G8B8A8_UNORM,65536,32768};
 std::vector<uint8_t> guest=std::vector<uint8_t>(65536,0xa7);
 Cache::Pin Seed(VkImageUsageFlags usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT,bool retired=true){
  Gen5PublishedSampledKey key;assert(TryMakeGen5PublishedSampledKey(shape,guest,key));
  auto source=std::make_unique<uint8_t[]>(guest.size());std::memcpy(source.get(),guest.data(),guest.size());
  Resource image{h<VkImage>(3),h<VkDeviceMemory>(4),h<VkImageView>(5),VK_IMAGE_LAYOUT_GENERAL,usage};
  return cache.AdoptRetired(key,source,guest.size(),image,65536,17,{retired,true,true},{&destroyed});
 }
 Cache::Pin Find(bool enabled=true,uint64_t generation=17){return FindGen5PublishedAttachmentCopy(
  cache,shape,generation,enabled,[&](auto expected){++reads;return allowed&&expected.size()==guest.size()&&
   std::memcmp(expected.data(),guest.data(),guest.size())==0;});}
};
'''


class PublishedAttachmentCopy(unittest.TestCase):
    execute = vk.GraphicsPipelineBundleCache.execute

    def test_protected_source_requires_current_authority_exact_shape_usage_and_live_copy_pin(self):
        self.execute(r'''
#include "gen5_protected_sampled_cache.h"
using Protected=Gen5ProtectedSampledCache<Gen5PublishedSampledKey,Resource,Delete>;
int main(){Fixture f;Protected cache;Gen5PublishedSampledKey key;
 assert(TryMakeGen5PublishedSampledShapeKey(f.shape,key));
 Gen5ProtectedOutputTicket ticket{reinterpret_cast<void*>(1),7,f.shape.address,f.shape.guest_bytes,9};
 auto seed=[&](unsigned id,VkImageUsageFlags usage){
  auto r=cache.Reserve(key,17,65536,{&f.destroyed});assert(r);
  Resource image{h<VkImage>(id),h<VkDeviceMemory>(4),h<VkImageView>(5),VK_IMAGE_LAYOUT_GENERAL,usage};
  cache.Adopt(std::move(r),image,ticket);};
 seed(3,VK_IMAGE_USAGE_TRANSFER_SRC_BIT);
 unsigned checks{};bool current=true;
 auto check=[&](auto&t){++checks;return current&&t.version==7&&t.mapping_owner==9;};
 auto pin=FindGen5ProtectedAttachmentCopy(cache,f.shape,17,true,check);assert(pin&&checks==1&&!f.reads);
 assert(!FindGen5ProtectedAttachmentCopy(cache,f.shape,17,false,check)&&checks==1);
 assert(!FindGen5ProtectedAttachmentCopy(cache,f.shape,18,true,check));
 auto wrong=f.shape;++wrong.width;assert(!FindGen5ProtectedAttachmentCopy(cache,wrong,17,true,check));
 current=false;assert(!FindGen5ProtectedAttachmentCopy(cache,f.shape,17,true,check));
 assert(!f.destroyed&&pin->ResourceValue().image==h<VkImage>(3)); // In-flight copy still owns old image.
 pin.reset();assert(f.destroyed==1);current=true;seed(6,VK_IMAGE_USAGE_SAMPLED_BIT);
 assert(!FindGen5ProtectedAttachmentCopy(cache,f.shape,17,true,check));
}
''', PREAMBLE)

    def test_complete_fresh_comparison_padding_permissions_generation_and_actual_usage(self):
        self.execute(r'''
int main(){Fixture f;auto owner=f.Seed();assert(owner);auto pin=f.Find();assert(pin==owner&&f.reads==1);
 auto reads=f.reads;assert(!f.Find(false)&&f.reads==reads);assert(!f.Find(true,18));
 f.allowed=false;assert(!f.Find());f.allowed=true;
 f.guest.back()^=1;assert(!f.Find());f.guest.back()^=1;
 f.guest[0]^=1;assert(!f.Find());f.guest[0]^=1;assert(f.Find());
 ++f.shape.width;assert(!f.Find());--f.shape.width;
 f.shape.address=UINT64_MAX-255;assert(!f.Find());
 Fixture unsupported;assert(unsupported.Seed(VK_IMAGE_USAGE_SAMPLED_BIT));assert(!unsupported.Find());
 Fixture unretired;assert(!unretired.Seed(VK_IMAGE_USAGE_TRANSFER_SRC_BIT,false));assert(!unretired.Find());
}
''', PREAMBLE)

    def test_exact_gpu_copy_barrier_layout_and_no_alias_or_fake_retirement(self):
        self.execute(r'''
int main(){auto command=h<VkCommandBuffer>(1);auto source=h<VkImage>(3),dest=h<VkImage>(9);
 unsigned events{};auto barrier=[&](auto c,auto image,auto old,auto next,auto src,auto dst,auto from,auto to){
  assert(events++==0&&c==command&&image==source&&old==VK_IMAGE_LAYOUT_GENERAL&&next==old);
  assert(src==VK_ACCESS_MEMORY_WRITE_BIT&&dst==VK_ACCESS_TRANSFER_READ_BIT&&
   from==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT&&to==VK_PIPELINE_STAGE_TRANSFER_BIT);};
 auto copy=[&](auto c,auto a,auto al,auto b,auto bl,auto n,const VkImageCopy* r){
  assert(events++==1&&c==command&&a==source&&b==dest&&al==VK_IMAGE_LAYOUT_GENERAL&&
   bl==VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL&&n==1&&r->extent.width==960&&r->extent.height==540&&r->extent.depth==1);
  assert(r->srcSubresource.aspectMask==VK_IMAGE_ASPECT_COLOR_BIT&&r->srcSubresource.layerCount==1&&
   !r->srcSubresource.mipLevel&&!r->srcSubresource.baseArrayLayer&&r->dstSubresource.layerCount==1);};
 assert(RecordGen5PublishedAttachmentCopy(command,source,dest,960,540,barrier,copy)&&events==2);
 events=0;assert(!RecordGen5PublishedAttachmentCopy(command,source,source,960,540,barrier,copy));
 assert(!RecordGen5PublishedAttachmentCopy(command,source,dest,0,540,barrier,copy));
 assert(!RecordGen5PublishedAttachmentCopy({},source,dest,960,540,barrier,copy)&&events==0);
}
''', PREAMBLE)

    def test_sampled_and_copy_borrowers_survive_eviction_until_actual_retirement(self):
        self.execute(r'''
int main(){Fixture f;auto sampled=f.Seed();auto copy=f.Find();auto weak=std::weak_ptr<const Cache::Owner>(copy);
 std::vector<Cache::Pin> queue;queue.push_back(std::move(copy));sampled.reset();f.cache.ClearLookup();
 assert(f.cache.LiveOwners()==1&&!f.destroyed&&!weak.expired());
 bool accepted=true,retired=false;assert(accepted&&!retired&&queue[0]->ResourceValue().image==h<VkImage>(3));
 // Acceptance/failure do not destroy submitted owners. The old retirement
 // coordinator must resolve completion/device loss before clearing this queue.
 accepted=false;assert(!retired&&!f.destroyed);auto concurrent=weak.lock();assert(concurrent);
 retired=true;queue.clear();assert(!f.destroyed);concurrent.reset();assert(f.destroyed==1&&f.cache.LiveBytes()==0);
}
''', PREAMBLE)

    def test_actual_packing_skips_only_proved_copy_slices_and_keeps_full_fallback(self):
        text = SOURCE.read_text()
        start = text.index('    if (prepare_linear_uploads || omit_adopted_color_staging || compare_color_source)')
        block = support.block(text[start:], 'if (prepare_linear_uploads')
        self.execute(r'''
struct Image {bool linear_upload_pin{},linear_upload_buffer{},zero_upload_pin{};
 size_t linear_size{},staging_offset{};};
''' + r'''
int main(){for(bool on:{false,true}){
 bool prepare_linear_uploads=true,omit_adopted_color_staging=false,compare_color_source=on;
 struct Buf{bool buffer{};};struct Native{bool linear_upload_pin{};Buf linear_upload_buffer;bool zero_upload_pin{};
  size_t linear_size{},staging_offset{};};
 std::vector<Native> images(2);images[0].linear_size=64;images[1].linear_size=96;images[1].zero_upload_pin=true;
 std::array<Native,8> color_images{};color_images[0].linear_size=2073600;color_images[2].linear_size=518400;
 auto& target=color_images[0];unsigned primary_slot=0,color_count=3,color_mask=5;
 std::array<bool,8> color_copy_sources{};color_copy_sources[0]=on;
 const auto has_color_copy_source=[&](unsigned slot){return color_copy_sources[slot];};
 size_t staging_size=999;std::array<std::vector<uint8_t>,2> depth_guest_snapshots{};
 std::array<size_t,2> depth_linear_sizes{},depth_offsets{};
''' + block + r'''
 assert(images[0].staging_offset==0&&images[1].staging_offset==SIZE_MAX);
 if(on){assert(target.staging_offset==0&&color_images[2].staging_offset==256&&staging_size==518656);}
 else assert(target.staging_offset==256&&color_images[2].staging_offset>=2073856&&staging_size>2500000);
}}
''', PREAMBLE)

    def test_adapter_scope_full_reader_and_retirement_transfer_are_wired(self):
        text = SOURCE.read_text()
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-published-attachment-copy-scoped")', text)
        lookup = text[text.index('const auto compare_color_source ='):text.index('// An adopted attachment')]
        for contract in ('defer_colors && !adopt_colors', '!presenter.render_capture',
                         '!presenter.permanently_failed', 'ResolveVulkanGen5CompareBytes',
                         'compare_color_source(submitted_memory_context, color.address, expected)'):
            self.assertIn(contract, lookup)
        self.assertIn('VK_IMAGE_LAYOUT_GENERAL, true, created.image.usage', text)
        self.assertLess(text.index('ReleaseGen5PendingColorsLocked(presenter,submitted_read_bytes'), text.index('const auto compare_color_source ='))
        transfer = text.index('if (pin) owned.shared_sampled_pins.push_back(std::move(pin));')
        self.assertLess(transfer, text.index('result = SubmitGen5DeferredDraw(presenter, std::move(owned));', transfer))
        self.assertIn('add_bytes(pin->AllocationBytes());', text)
        self.assertIn('add_bytes(pin->SourceBytes());', text)

    def test_actual_primary_secondary_and_mixed_fallback_recording(self):
        text = SOURCE.read_text()
        start = text.index('    const VkBufferImageCopy target_copy{')
        block = text[start:text.index('    const std::array depth_copies{', start)]
        self.execute(r'''
unsigned copies{},uploads{},barriers{};std::vector<VkImage> uploaded,copied;
template<class... T>void ImageBarrier(T...){++barriers;}
void vkCmdCopyImage(VkCommandBuffer,VkImage source,VkImageLayout src,VkImage dest,VkImageLayout dst,
 unsigned count,const VkImageCopy* r){assert(source!=dest&&src==VK_IMAGE_LAYOUT_GENERAL&&
 dst==VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL&&count==1&&r->extent.width==960);++copies;copied.push_back(dest);}
void vkCmdCopyBufferToImage(VkCommandBuffer,VkBuffer,VkImage dest,VkImageLayout layout,unsigned count,
 const VkBufferImageCopy* r){assert(layout==VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL&&count==1&&r->imageExtent.height==540);
 ++uploads;uploaded.push_back(dest);}
int main(){for(bool enabled:{false,true}){
 Fixture f;auto owner=f.Seed();std::array<Cache::Pin,8> color_copy_sources{};
 std::array<Cache::Pin,8> protected_color_copy_sources{};
 const auto has_color_copy_source=[&](unsigned slot){return bool(color_copy_sources[slot])||bool(protected_color_copy_sources[slot]);};
 if(enabled){color_copy_sources[0]=owner;protected_color_copy_sources[2]=owner;}
 struct Image {size_t staging_offset{};bool retained_hit{},pending_adopted{};VkImage image{};};
 std::array<Image,8> color_images{};for(unsigned i=0;i<3;++i)color_images[i].image=h<VkImage>(10+i);
 auto& target=color_images[0];unsigned color_count=3,color_mask=7,primary_slot=0,render_width=960,render_height=540;
 auto command_buffer=h<VkCommandBuffer>(1);struct{VkBuffer buffer=h<VkBuffer>(20);} staging;
 auto cleanup=[]{};auto reject=[](const char*){assert(false);return 1;};copies=uploads=barriers=0;uploaded.clear();copied.clear();
''' + block + r'''
 if(enabled){assert(copies==2&&uploads==1&&uploaded[0]==h<VkImage>(11));
 assert(copied[0]==h<VkImage>(10)&&copied[1]==h<VkImage>(12));}
 else assert(copies==0&&uploads==3);
}}
''', PREAMBLE)

    def test_actual_deferred_source_credit_deduplication_and_limit(self):
        text = SOURCE.read_text()
        block = support.block(text, 'for (std::size_t index = 0; index < color_copy_sources.size(); ++index)')
        self.execute(r'''
struct Gen5DeferredDrawResources {std::vector<Cache::Pin> shared_sampled_pins;};
int main(){Fixture f;auto pin=f.Seed();std::array<Cache::Pin,8> color_copy_sources{};
 color_copy_sources[0]=color_copy_sources[2]=pin;
 struct Image{Cache::Pin shared_pin;};std::vector<Image> images;
 Gen5DeferredDrawResources queued;auto queued_pin=[&](const auto& p,auto member){
 const auto& pins=queued.*member;return std::find(pins.begin(),pins.end(),p)!=pins.end();};
 for(unsigned mode=0;mode<4;++mode){images.clear();queued.shared_sampled_pins.clear();
 if(mode==1)images.push_back({pin});if(mode==2)queued.shared_sampled_pins.push_back(pin);
 size_t deferred_bytes=mode==3?Gen5DeferredDrawBytes-1:0;bool deferred_submission=true;
 auto add_bytes=[&](size_t n){if(n>Gen5DeferredDrawBytes-deferred_bytes)deferred_submission=false;else deferred_bytes+=n;};
''' + block + r'''
 if(mode==0)assert(deferred_bytes==131072&&deferred_submission);
 if(mode==1||mode==2)assert(!deferred_bytes&&deferred_submission);
 if(mode==3)assert(!deferred_submission&&deferred_bytes==Gen5DeferredDrawBytes-1);
}}
''', PREAMBLE)

    def test_protected_copy_credits_deduplicate_against_draws_and_samples_and_transfer_before_submit(self):
        text=SOURCE.read_text()
        block=support.block(text,'for (std::size_t index = 0; index < protected_color_copy_sources.size(); ++index)')
        self.execute(r'''
struct Gen5DeferredDrawResources{std::vector<Cache::Pin>protected_sampled_pins;};
int main(){Fixture f;auto pin=f.Seed();std::array<Cache::Pin,8>protected_color_copy_sources{};
 protected_color_copy_sources[0]=protected_color_copy_sources[2]=pin;
 struct Image{Cache::Pin protected_pin;};std::vector<Image>images;Gen5DeferredDrawResources queued;
 auto queued_pin=[&](auto&p,auto member){const auto&v=queued.*member;return std::find(v.begin(),v.end(),p)!=v.end();};
 for(unsigned mode=0;mode<4;++mode){images.clear();queued.protected_sampled_pins.clear();
  if(mode==1)images.push_back({pin});if(mode==2)queued.protected_sampled_pins.push_back(pin);
  size_t bytes{};bool fits=true;auto add_bytes=[&](size_t n){bytes+=n;if(mode==3&&bytes>65535)fits=false;};
''' + block + r'''
  assert(bytes==((mode==1||mode==2)?0:65536));assert(fits==(mode!=3));
 }}
''', PREAMBLE)
        transfer=text.index('for (auto& pin : protected_color_copy_sources)')
        self.assertLess(transfer,text.index('result = SubmitGen5DeferredDraw(presenter, std::move(owned));',transfer))
        lookup=text[text.index('const auto compare_color_source ='):text.index('// An adopted attachment')]
        self.assertLess(lookup.index('FindGen5ProtectedAttachmentCopy'),lookup.index('FindGen5PublishedAttachmentCopy'))
        self.assertIn('validate(submitted_memory_context, ticket)',lookup)
        self.assertIn('compare_color_source(submitted_memory_context, color.address, expected)',lookup)


if __name__ == '__main__':
    unittest.main()

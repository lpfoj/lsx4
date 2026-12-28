"""Exact-format publication -> sampled GPU copies and accepted-version lookup."""
from pathlib import Path
import unittest
from tests import test_ps5_queued_color_admission_execution as admission
from tests import test_ps5_queued_image_cache_execution as images
from tests import test_ps5_queued_whole_flow_execution as whole
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'src/executor/ps5_desktop'


class ColorInput(unittest.TestCase):
    execute=admission.QueuedColorAdmission.execute

    def test_publication_key_is_a_transfer_match_not_a_sampled_image_admission(self):
        self.execute(admission.QueuedColorAdmission().fixture()+r'''
#include "gen5_queued_color_input.h"
struct Resource {VkImage image{};VkImageLayout retired_layout=VK_IMAGE_LAYOUT_GENERAL;VkImageUsageFlags creation_usage{};};
struct Cache {using Pin=unsigned;Gen5PublishedSampledKey key{};Resource resource{};unsigned generation=17;
 template<class Match,class Validate>Pin FindCopySourceMatching(uint64_t g,Match match,Validate validate)const{
  return g==generation&&match(key,resource)&&validate(91)?1u:0u;}};
int main(){for(unsigned size:{1u,16u,32u,64u,128u}){
 Fixture f;f.shape.width=f.shape.height=size;f.shape.linear_bytes=size*size*4;
 f.image.usage=VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
 f.shape.guest_bytes=Gen5QueuedNativeColorStorageBytes(f.shape);Cache cache;
 assert(TryMakeGen5QueuedPublicationKey(f.shape,f.image.usage,cache.key));
 cache.resource={handle<VkImage>(55),VK_IMAGE_LAYOUT_GENERAL,f.image.usage};
 unsigned checks{};auto validate=[&](unsigned t){++checks;return t==91;};
 assert(FindGen5QueuedColorInput(cache,f.shape,17,validate)&&checks==1);
 if(size<32)assert(!Gen5PublishedSampledShapeEligible(f.shape));
 auto changed=f.shape;changed.format=VK_FORMAT_R32_SFLOAT;
 assert(!FindGen5QueuedColorInput(cache,changed,17,validate)); // Equal byte size is not equal format.
 changed=f.shape;++changed.address;assert(!FindGen5QueuedColorInput(cache,changed,17,validate));
 changed=f.shape;--changed.guest_bytes;assert(!FindGen5QueuedColorInput(cache,changed,17,validate));
 changed=f.shape;++changed.linear_bytes;assert(!FindGen5QueuedColorInput(cache,changed,17,validate));
 assert(!FindGen5QueuedColorInput(cache,f.shape,18,validate));
 assert(!FindGen5QueuedColorInput(cache,f.shape,17,[](auto){return false;}));
 cache.resource.retired_layout=VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
 assert(!FindGen5QueuedColorInput(cache,f.shape,17,validate));
 cache.resource.retired_layout=VK_IMAGE_LAYOUT_GENERAL;cache.resource.creation_usage&=~VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
 assert(!FindGen5QueuedColorInput(cache,f.shape,17,validate));
}}
''',preamble='')

    def test_actual_core_gpu_copy_has_no_cpu_read_and_keeps_exact_aspects_extent_and_source_layout(self):
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_queued_color_input.h"
#include <cassert>
using namespace Lsx4::Ps5Desktop;
template<class T>T H(uintptr_t n){return (T)n;}
int main(){unsigned barriers{},copies{};
 auto barrier=[&](VkCommandBuffer command,VkImage image,VkImageLayout old,VkImageLayout next,
  VkAccessFlags src,VkAccessFlags dst,VkPipelineStageFlags before,VkPipelineStageFlags after,unsigned layers,unsigned aspects){
  ++barriers;assert(command==H<VkCommandBuffer>(1)&&image==H<VkImage>(2));
  assert(old==VK_IMAGE_LAYOUT_GENERAL&&next==VK_IMAGE_LAYOUT_GENERAL&&layers==1&&aspects==VK_IMAGE_ASPECT_COLOR_BIT);
  assert(src==VK_ACCESS_MEMORY_WRITE_BIT&&dst==VK_ACCESS_TRANSFER_READ_BIT);
  assert(before==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT&&after==VK_PIPELINE_STAGE_TRANSFER_BIT);
 };
 auto copy=[&](VkCommandBuffer command,VkImage src,VkImageLayout sl,VkImage dst,VkImageLayout dl,unsigned count,const VkImageCopy*region){
  ++copies;assert(command==H<VkCommandBuffer>(1)&&src==H<VkImage>(2)&&dst==H<VkImage>(3)&&count==1);
  assert(sl==VK_IMAGE_LAYOUT_GENERAL&&dl==VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL);
  assert(region->srcSubresource.aspectMask==VK_IMAGE_ASPECT_COLOR_BIT&&region->dstSubresource.aspectMask==VK_IMAGE_ASPECT_COLOR_BIT);
  assert(region->srcSubresource.layerCount==1&&region->dstSubresource.layerCount==1);
  assert(region->extent.width==16&&region->extent.height==8&&region->extent.depth==1);
 };
 assert(RecordGen5QueuedColorInput(H<VkCommandBuffer>(1),H<VkImage>(2),H<VkImage>(3),16,8,barrier,copy));
 assert(barriers==1&&copies==1);
 for(unsigned n=0;n<5;++n)assert(!RecordGen5QueuedColorInput(n?H<VkCommandBuffer>(1):VkCommandBuffer{},
  n==1?VkImage{}:H<VkImage>(2),n==2?H<VkImage>(2):H<VkImage>(3),n==3?0u:16u,n==4?8193u:8u,barrier,copy));
 assert(barriers==1&&copies==1);
}
''',preamble='')

    def test_stable_weak_index_preserves_other_live_keys_without_changing_original_capacity_or_budget(self):
        cpp=images.QueuedImages().fixture()+r'''
using Two=Gen5QueuedImageCache<unsigned,Resource,Deleter,Retired,Native,2>;
int main(){for(bool stable:{false,true}){
 images_destroyed=0;auto s=std::make_shared<State>();std::mutex queue;Retired retired;Two cache;
 cache.SelectCopyLookup(true);cache.SelectStableCopyLookup(stable);
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 std::vector<Two::Reservation>owners;
 for(unsigned i=0;i<20;++i){auto owner=cache.Reserve(retired,i?2:1,17,1024,Deleter{s},p,false);assert(owner);
  Resource resource{50+i};owner->TransferCommitted(resource,ticket);owners.push_back(owner);}
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 for(auto&o:owners)cache.PublishAcceptedCopySource(o);
 auto one=cache.FindCopySource(1,17,[](auto){return true;});assert(bool(one)==stable);
 auto two=cache.FindCopySource(2,17,[](auto){return true;});assert(two);
 if(stable)assert(two->ResourceValue().image==69);
 assert(!s->waits);one.reset();two.reset();owners.clear();assert(images_destroyed==20&&s->waits==1);
 p.native.reset();s->dead=true;
}}
'''
        images.QueuedImages.execute(self,cpp)

    def test_preparing_and_failed_same_key_replacement_never_hides_accepted_gpu_source(self):
        images.QueuedImages.execute(self,images.QueuedImages().fixture()+r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache cache;
 cache.SelectCopyLookup(true);cache.SelectStableCopyLookup(true);
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);
 auto old=cache.Reserve(retired,3,17,1024,Deleter{s},p,false);Resource r{77};old->TransferCommitted(r,ticket);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);cache.PublishAcceptedCopySource(old);
 auto other=std::make_shared<State>();auto next=Native::Prepare(Api{other},queue,H<VkDevice>(1),H<VkQueue>(2),0);
 auto pending=cache.Reserve(retired,3,17,1024,Deleter{other},next,false);assert(pending);
 Resource q{88};pending->TransferCommitted(q,ticket);cache.PublishAcceptedCopySource(pending);
 assert(cache.FindCopySource(3,17,[](auto){return true;})->ResourceValue().image==77);
 next.resolution.Reject();cache.PublishAcceptedCopySource(pending);
 assert(cache.FindCopySource(3,17,[](auto){return true;})->ResourceValue().image==77);
 pending.reset();next.native.reset();other->dead=true;assert(!s->waits);
 old.reset();p.native.reset();s->dead=true;
}
''')

    def test_renderer_gpu_input_is_resolved_before_canonical_reads_and_uses_original_retirement_pin(self):
        text=(BASE/'vulkan_presenter.cpp').read_text()
        begin=text.index('if (presenter.queued_color_input_copy && draw.native_raster_domain')
        self.assertLess(begin,text.index('if (prepare_linear_uploads) for'))
        body=extract.block(text,'if (presenter.queued_color_input_copy && draw.native_raster_domain')
        self.assertNotIn('read_bytes(',body)
        self.assertIn('FindGen5QueuedColorInput',body)
        self.assertIn('Gen5PendingColorsOverlap',body)
        self.assertIn('AgcDepthRangesOverlap',body)
        self.assertIn('owned.queued_sampled_pins.push_back(std::move(image.depth_sample_pin));',text)
        self.assertIn('add_bytes(image.depth_sample_pin->AllocationBytes());',text)
        self.assertIn('if (native.depth_sample_pin) return true;',text)
        record=extract.block(text,'if (native.color_input_copy) {')
        self.assertNotIn('continue;',record)
        self.assertIn('RecordGen5QueuedColorInput',record)
        self.assertIn('if (!native.color_input_copy)\n#endif\n        vkCmdCopyBufferToImage(',text)

    def test_ps4_header_is_empty(self):
        from tests import test_ps5_gpu_content_ps4_isolation_execution as isolation
        self.assertEqual(isolation.GpuContentPs4Isolation().preprocess((BASE/'gen5_queued_color_input.h').read_text()),[])

    def test_actual_upload_recording_preserves_both_final_barrier_routes_and_old_cpu_uploads(self):
        text=(BASE/'vulkan_presenter.cpp').read_text()
        start=text.index('    DriverCommandState driver_state{};',text.index('"fresh-cpu-upload-contract"') if '"fresh-cpu-upload-contract"' in text else text.index('bool color_input_copy{};'))
        begin=extract.block(text[start:],'if (g_driver_optimization_enabled) {')
        loop=extract.block(text[start:],'for (std::size_t index = 0; index < images.size(); ++index) {')
        finish=extract.block(text[start:],'if (g_driver_optimization_enabled) {\n        std::vector<DriverImageBarrier> upload_finish;')
        finish=('if(g_driver_optimization_enabled){std::vector<DriverImageBarrier>upload_finish;'+
                extract.block(finish,'for (const auto& native : images) {')+
                'EmitDriverImageBarriers(command_buffer,upload_finish);}')
        dependency=extract.block(text,'bool RecordGen5QueuedSampledDependency(')
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_queued_color_input.h"
#include "gen5_queued_depth_binding.h"
#include <cassert>
#include <memory>
#include <vector>
using namespace Lsx4::Ps5Desktop;
template<class T>T H(uintptr_t n){return (T)n;}
constexpr int ANDROID_LOG_INFO=4;template<class...T>void __android_log_print(T...){}
struct Resource{VkImage image{};VkBuffer buffer{};};
struct Pin{Resource r{};const Resource&ResourceValue()const{return r;}unsigned BufferOffset()const{return 0;}
 std::array<uint64_t,24>KeyValue()const{return {};}};
struct Native{bool retained_sampled{},retained_hit{},color_input_copy{},direct_depth_binding{},mutable_depth_feedback{};std::shared_ptr<Pin>depth_sample_pin,queued_pin,linear_upload_pin;
 unsigned array_layers=1;VkImageAspectFlags aspect_mask=VK_IMAGE_ASPECT_COLOR_BIT,depth_sample_aspect{};
 VkImage image{};VkFormat format=VK_FORMAT_D32_SFLOAT_S8_UINT;
 Resource linear_upload_buffer{};size_t staging_offset{},linear_size=512;};
struct Binding{unsigned width=16,height=8,type=9,depth=1;};
struct DriverImageBarrier{VkImage image{};VkImageLayout old{},next{};VkAccessFlags src{},dst{};
 VkPipelineStageFlags before{},after{};unsigned layers=1;VkImageAspectFlags aspect=VK_IMAGE_ASPECT_COLOR_BIT;};
std::vector<DriverImageBarrier>barriers;unsigned gpu_copies{},cpu_copies{},cleanups{};
void ImageBarrier(VkCommandBuffer,VkImage image,VkImageLayout old,VkImageLayout next,VkAccessFlags src,VkAccessFlags dst,
 VkPipelineStageFlags before,VkPipelineStageFlags after,unsigned layers=1,VkImageAspectFlags aspect=VK_IMAGE_ASPECT_COLOR_BIT){
 barriers.push_back({image,old,next,src,dst,before,after,layers,aspect});}
void EmitDriverImageBarriers(VkCommandBuffer cb,const std::vector<DriverImageBarrier>&batch){
 for(const auto&b:batch)ImageBarrier(cb,b.image,b.old,b.next,b.src,b.dst,b.before,b.after,b.layers,b.aspect);}
'''+dependency+r'''
template<class...T>bool RecordGen5QueuedDepthSample(T...){assert(false);return false;}
void vkCmdCopyImage(VkCommandBuffer,VkImage src,VkImageLayout sl,VkImage dst,VkImageLayout dl,unsigned count,const VkImageCopy*copy){
 assert(src==H<VkImage>(2)&&dst==H<VkImage>(3)&&sl==VK_IMAGE_LAYOUT_GENERAL&&dl==VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL);
 assert(count==1&&copy->extent.width==16&&copy->extent.height==8);++gpu_copies;}
void vkCmdCopyImageToBuffer(VkCommandBuffer,VkImage,VkImageLayout,VkBuffer,unsigned,const VkBufferImageCopy*){assert(false);}
void vkCmdPipelineBarrier(VkCommandBuffer,VkPipelineStageFlags,VkPipelineStageFlags,VkDependencyFlags,
 unsigned,const VkMemoryBarrier*,unsigned,const VkBufferMemoryBarrier*,unsigned,const VkImageMemoryBarrier*){assert(false);}
void vkCmdCopyBufferToImage(VkCommandBuffer,VkBuffer,VkImage dst,VkImageLayout,unsigned,const VkBufferImageCopy*copy){
 assert(dst==H<VkImage>(3)&&copy->imageExtent.width==16&&copy->imageExtent.height==8);++cpu_copies;}
bool record(bool g_driver_optimization_enabled,unsigned mode){
 const bool gpu=mode==1,direct=mode>=2;
 barriers.clear();gpu_copies=cpu_copies=cleanups=0;VkCommandBuffer command_buffer=H<VkCommandBuffer>(1);
 auto cleanup=[](){++cleanups;};auto reject=[](auto){return false;};
 struct {struct{uint64_t attempts{},hits{},copies{},bytes{};}queued_color_input_stats;
  struct{uint64_t views{},reads{},bytes{},refusals{};}queued_depth_binding_stats;}presenter;
 struct {std::vector<Binding>images{Binding{}};}pixel_program;
 std::vector<Native>images(1);auto&n=images[0];n.image=H<VkImage>(direct?2:3);n.color_input_copy=gpu;
 if(gpu||direct){n.depth_sample_pin=std::make_shared<Pin>();n.depth_sample_pin->r.image=H<VkImage>(2);}
 if(direct){n.direct_depth_binding=n.retained_hit=n.retained_sampled=true;n.aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT;}
 if(mode==3)n.format=VK_FORMAT_D32_SFLOAT;
 bool depth_only_flow=true;struct{VkImage image{};bool retained_hit{},pending_adopted{};}target;
 struct{VkBuffer buffer=H<VkBuffer>(9);}staging;
'''+begin+'\n'+loop+'\n'+finish+r'''
 assert(!cleanups&&gpu_copies==unsigned(gpu)&&cpu_copies==unsigned(!gpu&&!direct));
 assert(presenter.queued_color_input_stats.copies==unsigned(gpu));
 assert(presenter.queued_depth_binding_stats.reads==unsigned(direct));
 if(direct){assert(barriers.size()==1);const auto&b=barriers[0];
  assert(b.image==H<VkImage>(2)&&b.old==VK_IMAGE_LAYOUT_GENERAL&&b.next==VK_IMAGE_LAYOUT_GENERAL);
  assert(b.src==VK_ACCESS_MEMORY_WRITE_BIT&&b.dst==VK_ACCESS_SHADER_READ_BIT&&
   b.aspect==(mode==3?VK_IMAGE_ASPECT_DEPTH_BIT:(VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT)));
  assert(b.before==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT&&b.after==VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT);return true;}
 unsigned destination_begin{},destination_end{},source_dep{};
 for(const auto&b:barriers){
  if(b.image==H<VkImage>(2)){++source_dep;assert(b.old==VK_IMAGE_LAYOUT_GENERAL&&b.next==VK_IMAGE_LAYOUT_GENERAL);
   assert(b.src==VK_ACCESS_MEMORY_WRITE_BIT&&b.dst==VK_ACCESS_TRANSFER_READ_BIT);}
  else{assert(b.image==H<VkImage>(3));
   if(b.old==VK_IMAGE_LAYOUT_UNDEFINED){++destination_begin;assert(b.next==VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL);}
   else{++destination_end;assert(b.old==VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL&&b.next==VK_IMAGE_LAYOUT_GENERAL);
    assert(b.src==VK_ACCESS_TRANSFER_WRITE_BIT&&(b.dst&VK_ACCESS_SHADER_READ_BIT)&&b.after==VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT);}}
 }
 assert(destination_begin==1&&destination_end==1&&source_dep==unsigned(gpu));return true;
}
int main(){for(bool driver:{false,true})for(unsigned mode=0;mode<4;++mode)assert(record(driver,mode));}
''',preamble='')

    def test_actual_renderer_input_selector_borrows_only_exact_live_raw_producers_before_cpu_materialization(self):
        text=(BASE/'vulkan_presenter.cpp').read_text()
        body=extract.block(text,'if (presenter.queued_color_input_copy && draw.native_raster_domain')
        cpp=whole.WholeQueuedFlow().fixture()
        presenter=extract.block(cpp,'struct Presenter {')
        cpp=cpp.replace(presenter,presenter[:-1]+r'''
 struct {bool selected{};bool Selects(uint64_t,uint64_t)const{return selected;}}gpu_validation_scope;
 VkPhysicalDevice physical_device=H<VkPhysicalDevice>(1);
 struct {VkFormatFeatureFlags features=VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT;
  VkFormatProperties FormatProperties(VkPhysicalDevice,VkFormat)const{VkFormatProperties p{};p.optimalTilingFeatures=features;return p;}}
  gen5_format_capabilities;
}''',1)
        cpp+='\n#include "'+(BASE/'gen5_queued_color_input.h').as_posix()+'"\n'+r'''
#include <cstdio>
unsigned input_case{},checks{};
bool validate_input(void*,const Gen5ProtectedOutputTicket&t){++checks;return input_case!=16;}
bool Gen5PendingColorsOverlap(uint64_t,size_t){return input_case==14;}
bool AgcDepthRangesOverlap(uint64_t a,size_t b,uint64_t c,size_t d){return a<c+d&&c<a+b;}
void select(Presenter&presenter,const Gen5PendingColors&prior){
 auto submitted_read_bytes=read;void*submitted_memory_context=nullptr;
 struct {uint64_t vertex_shader_address=1,pixel_shader_address=2;bool native_raster_domain=true;}draw;
 struct Binding{unsigned type=9,depth=1;bool read=true,written{},atomic{},depth_compare{};uint64_t guest_address{};
  unsigned width{},height{},tile_mode{};};
 struct Sampler{std::array<uint32_t,4>descriptor{};};
 struct {std::vector<Binding>images;std::vector<Sampler>samplers;}pixel_program;
 struct Native {Gen5QueuedGraphicsImagePin depth_sample_pin,queued_pin;bool color_input_copy{},retained_hit{},retained_sampled{},upload_prepared{};
  VkImage image{};VkDeviceMemory memory{};VkImageView view{};VkDeviceSize allocation_bytes{};
  struct {bool active{};}sampled_mip_zero;unsigned array_layers=1;VkImageAspectFlags aspect_mask=VK_IMAGE_ASPECT_COLOR_BIT,depth_sample_aspect{};
  unsigned element_width=128,element_height=128,element_bytes=4;size_t guest_size=65536,linear_size=65536;VkFormat format=VK_FORMAT_R8G8B8A8_UNORM;};
 std::vector<Native>images(1);auto&n=images[0];Binding b;
 b.guest_address=prior.slots[1].address;b.width=b.height=128;b.tile_mode=27;
 presenter.queued_color_input_copy=input_case!=1;presenter.render_capture=input_case==2;
 presenter.gpu_validation_scope.selected=input_case==3;draw.native_raster_domain=input_case!=4;
 if(input_case==5)b.type=10;if(input_case==6)b.depth=2;if(input_case==7)b.read=false;
 if(input_case==8)b.written=true;if(input_case==9)b.atomic=true;
 if(input_case==10)n.sampled_mip_zero.active=true;if(input_case==11)n.array_layers=2;
 if(input_case==12)n.aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT;if(input_case==13)++b.width;
 if(input_case==17)n.format=VK_FORMAT_R32_SFLOAT;if(input_case==18)--n.guest_size;
 if(input_case==19)++n.linear_size;if(input_case==20)b.tile_mode=30;if(input_case==21)b.guest_address+=256;
 if(input_case==22)++presenter.graphics_pipeline_device_generation;
 presenter.reference_combat_flow=input_case>=23&&input_case!=24;
 if(input_case==26)presenter.gen5_format_capabilities.features=0;
 if(input_case==27||input_case==28){Sampler s;s.descriptor[2]=1u<<20u;pixel_program.samplers.push_back(s);}
 if(input_case==28)presenter.gen5_format_capabilities.features|=VK_FORMAT_FEATURE_SAMPLED_IMAGE_FILTER_LINEAR_BIT;
 if(input_case==29)b.depth_compare=true;
 if(input_case==15)b.guest_address=prior.depth_addresses[0];
 auto depth_bytes=prior.depth_bytes;auto depth_addresses=prior.depth_addresses;auto depth_tiles=prior.depth_tiles;
 unsigned render_width=128,render_height=128;pixel_program.images.push_back(b);checks=0;validate_hook=validate_input;
 if(input_case==14)g_pending_colors.dirty=true;
'''+body+r'''
 const bool direct=input_case==23||input_case==28;
 const bool copied=input_case==0||input_case==25||input_case==26||input_case==27||input_case==29;
 if(bool(n.depth_sample_pin)!=copied||bool(n.queued_pin)!=direct){
  std::printf("case=%u copied=%u direct=%u checks=%u\n",input_case,unsigned(bool(n.depth_sample_pin)),unsigned(bool(n.queued_pin)),checks);std::fflush(stdout);}
 assert(bool(n.depth_sample_pin)==copied&&bool(n.queued_pin)==direct);assert(n.color_input_copy==copied);
 if(copied){assert(n.depth_sample_aspect==VK_IMAGE_ASPECT_COLOR_BIT&&checks==1);
  assert(n.depth_sample_pin->ResourceValue().image==H<VkImage>(101));}
 if(direct){assert(n.image==H<VkImage>(101)&&n.memory&&n.view&&n.allocation_bytes);
  assert(n.retained_hit&&n.retained_sampled&&n.upload_prepared&&checks==1);}
 assert(downloads==1); // Only the original fixture's explicit COLOR0 CPU observer.
 g_pending_colors.dirty=false;
}
int main(){for(input_case=0;input_case<=29;++input_case){Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);
 p.queued_sampled_images.SelectCopyLookup(true);p.queued_sampled_images.SelectStableCopyLookup(true);
 if(input_case<23||input_case==25)g_pending_colors.slots[1].sampled_creation.image.usage&=~VK_IMAGE_USAGE_SAMPLED_BIT;
 const auto prior=g_pending_colors;enqueue(p,200);enqueue(p,201);gate_result=Gen5DeferOutputResult::Protected;
 native_result=VK_SUCCESS;early_observer=false;
 assert(TryQueueGen5PendingOutputs(p,read,write,nullptr)==Gen5DeferOutputResult::Protected);observer.join();
 select(p,prior);if(input_case==22)--p.graphics_pipeline_device_generation;
 assert(RetireQueuedGen5BeforeBoundary(p));
 for(auto&weak:p.queued_independent_readbacks)if(auto r=weak.lock()){(void)r->FreezeForDeviceClose();assert(r->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!owners&&!inflight);
 g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
}}
'''
        whole.WholeQueuedFlow.execute(self,cpp)


if __name__=='__main__':unittest.main(verbosity=2)

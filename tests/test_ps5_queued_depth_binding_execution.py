"""Direct depth views preserve the original immutable producer and consumer pins."""
from pathlib import Path
import unittest
from tests import test_ps5_queued_color_admission_execution as admission
from tests import test_ps5_queued_whole_flow_execution as whole
from tests import test_exact_snapshot_retry_execution as extract
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'src/executor/ps5_desktop'
class DepthBinding(unittest.TestCase):
 execute=admission.QueuedColorAdmission.execute
 def test_exact_feedback_usage_tuple_requires_enabled_capability_and_preserves_old_routes(self):
  self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_mutable_depth_feedback.h"
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 constexpr VkImageUsageFlags base=VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT|
  VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
 for(bool sampled:{false,true})for(bool feedback:{false,true}){
  assert(Gen5QueuedDepthCreationUsage(base,sampled,feedback));
  assert(Gen5QueuedDepthCreationUsage(base|VK_IMAGE_USAGE_SAMPLED_BIT,sampled,feedback)==sampled);
  const auto full=base|VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_ATTACHMENT_FEEDBACK_LOOP_BIT_EXT;
  assert(Gen5QueuedDepthCreationUsage(full,sampled,feedback)==feedback);
  assert(!Gen5QueuedDepthCreationUsage(base|VK_IMAGE_USAGE_ATTACHMENT_FEEDBACK_LOOP_BIT_EXT,sampled,feedback));
  for(auto bit:{VK_IMAGE_USAGE_STORAGE_BIT,VK_IMAGE_USAGE_INPUT_ATTACHMENT_BIT,
    VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT,VK_IMAGE_USAGE_TRANSIENT_ATTACHMENT_BIT}){
   assert(!Gen5QueuedDepthCreationUsage(base|bit,sampled,feedback));
   assert(!Gen5QueuedDepthCreationUsage(full|bit,sampled,feedback));
  }
  for(auto bit:{VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT,VK_IMAGE_USAGE_TRANSFER_SRC_BIT,VK_IMAGE_USAGE_TRANSFER_DST_BIT})
   assert(!Gen5QueuedDepthCreationUsage(full&~bit,sampled,feedback));
 }
}
''')

 def test_actual_feedback_producer_keeps_all_native_gates_tickets_and_old_refusals(self):
  whole.WholeQueuedFlow.execute(self,whole.WholeQueuedFlow().fixture()+r'''
int main(){for(unsigned scenario=0;scenario<7;++scenario){Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);
 p.reference_combat_flow=scenario!=1;p.capability_profile.attachment_feedback_loop=scenario!=2;
 auto&created=g_pending_colors.depth_image.sampled_creation;
 created.image.usage|=VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_ATTACHMENT_FEEDBACK_LOOP_BIT_EXT;
 if(scenario==3)created.image.usage|=VK_IMAGE_USAGE_STORAGE_BIT;
 if(scenario==4)created.image.usage&=~VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
 if(scenario==5)created.admitted=false;
 if(scenario==6)created.generation++;
 enqueue(p,200);enqueue(p,201);gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=false;
 auto result=TryQueueGen5PendingOutputs(p,read,write,nullptr);if(observer.joinable())observer.join();
 if(scenario==0){assert(result==Gen5DeferOutputResult::Protected);
  auto pin=p.queued_depth_images.FindMatching(p.graphics_pipeline_device_generation,
    [](auto&,auto&){return true;},[](auto&){return true;});assert(pin&&pin->Tickets().size()==3);
  assert(pin->ResourceValue().creation_usage&VK_IMAGE_USAGE_ATTACHMENT_FEEDBACK_LOOP_BIT_EXT);
  assert(downloads==1&&RetireQueuedGen5BeforeBoundary(p));}
 else{assert(result==Gen5DeferOutputResult::Fallback&&!native_submits&&!downloads);
  assert(DrainGen5DeferredDraws(p)==VK_SUCCESS);}
 for(auto&weak:p.queued_independent_readbacks)if(auto r=weak.lock()){(void)r->FreezeForDeviceClose();assert(r->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!owners&&!inflight);
 g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
}}
''')

 def test_creation_receipt_producer_uses_the_same_exact_usage_policy(self):
  text=(BASE/'vulkan_presenter.cpp').read_text()
  start=text.index('const auto record_sampled_creation =')
  body=extract.block(text[start:],'const auto record_sampled_creation =')
  self.assertIn('Gen5QueuedDepthCreationUsage(usage,presenter.queued_depth_binding,',body)
  self.assertIn('presenter.reference_combat_flow&&presenter.capability_profile.attachment_feedback_loop',body)
  self.assertIn('presenter.graphics_pipeline_device_generation, true',body)
  self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_mutable_depth_feedback.h"
#include <cassert>
using namespace Lsx4::Ps5Desktop;
template<class T>T H(uintptr_t n){return (T)n;}
VkImageViewType Gen5ComputeImageViewType(unsigned n){assert(n==9);return VK_IMAGE_VIEW_TYPE_2D;}
struct Receipt{VkImageCreateInfo image{};VkImageViewCreateInfo view{};uint64_t generation{};bool admitted{};};
bool record(VkImageUsageFlags usage,bool queued,bool sampled,bool reference,bool feedback){
 struct{bool queued_output_flow{},queued_depth_binding{},reference_combat_flow{};
  struct{bool attachment_feedback_loop{};}capability_profile;uint64_t graphics_pipeline_device_generation=11;}presenter;
 presenter.queued_output_flow=queued;presenter.queued_depth_binding=sampled;
 presenter.reference_combat_flow=reference;presenter.capability_profile.attachment_feedback_loop=feedback;
 struct{VkImage image=H<VkImage>(1);VkDeviceMemory memory=H<VkDeviceMemory>(2);VkImageView view=H<VkImageView>(3);
  VkImageAspectFlags aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT;VkFormat format=VK_FORMAT_D32_SFLOAT_S8_UINT;
  Receipt published_sampled_creation;}native;
 unsigned layers=1,guest_type=9;
 VkImageCreateInfo image_info{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,nullptr,0,VK_IMAGE_TYPE_2D,native.format,
  {1920,1080,1},1,1,VK_SAMPLE_COUNT_1_BIT,VK_IMAGE_TILING_OPTIMAL,usage,VK_SHARING_MODE_EXCLUSIVE,0,nullptr,VK_IMAGE_LAYOUT_UNDEFINED};
 '''+body+r''';
 assert(record_sampled_creation());
 if(native.published_sampled_creation.admitted){auto&r=native.published_sampled_creation;
  assert(r.generation==11&&r.image.usage==usage&&r.view.image==native.image);
  assert(r.view.subresourceRange.aspectMask==native.aspect_mask&&r.view.components.r==VK_COMPONENT_SWIZZLE_IDENTITY);}
 return native.published_sampled_creation.admitted;
}
int main(){constexpr auto base=VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
 const auto full=base|VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_ATTACHMENT_FEEDBACK_LOOP_BIT_EXT;
 for(bool queued:{false,true})for(bool sampled:{false,true})for(bool reference:{false,true})for(bool cap:{false,true}){
  assert(record(base,queued,sampled,reference,cap)==queued);
  assert(record(base|VK_IMAGE_USAGE_SAMPLED_BIT,queued,sampled,reference,cap)==(queued&&sampled));
  assert(record(full,queued,sampled,reference,cap)==(queued&&reference&&cap));
  assert(!record(full|VK_IMAGE_USAGE_STORAGE_BIT,queued,sampled,reference,cap));
 }}
''')

 def test_independent_descriptor_namespaces_cannot_veto_an_image(self):
  self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_queued_depth_binding.h"
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
struct Binding{unsigned kind;std::vector<unsigned>resources;};
int main(){for(unsigned other:{0u,13u,15u,16u,17u}){
 std::vector<Binding>bindings{{1,{0}},{other,{0}}};
 assert(Gen5QueuedDepthFloatBindings(bindings,0));
 assert(!Gen5QueuedDepthFloatBindings(bindings,1));
 bindings.push_back({7,{0}});assert(!Gen5QueuedDepthFloatBindings(bindings,0));
}}
''',preamble='')
 def test_float_only_view_preserves_r32_channels_without_nonportable_depth_one_swizzle(self):
  self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_queued_depth_binding.h"
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main(){VkImageViewCreateInfo info{};auto image=(VkImage)uintptr_t(55);
 for(auto source:{VK_FORMAT_D32_SFLOAT,VK_FORMAT_D32_SFLOAT_S8_UINT}){
  assert(Gen5QueuedDepthDependencyAspect(source)==(source==VK_FORMAT_D32_SFLOAT?VK_IMAGE_ASPECT_DEPTH_BIT:
   (VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT)));
  assert(Gen5QueuedDepthViewInfo(image,source,VK_FORMAT_R32_SFLOAT,0xfac,info));
  assert(info.image==image&&info.format==source&&info.viewType==VK_IMAGE_VIEW_TYPE_2D);
  assert(info.subresourceRange.aspectMask==VK_IMAGE_ASPECT_DEPTH_BIT&&info.subresourceRange.levelCount==1&&info.subresourceRange.layerCount==1);
  assert(info.components.r==VK_COMPONENT_SWIZZLE_R&&info.components.g==VK_COMPONENT_SWIZZLE_ZERO&&
   info.components.b==VK_COMPONENT_SWIZZLE_ZERO&&info.components.a==VK_COMPONENT_SWIZZLE_A);
  for(unsigned lane=0;lane<4;++lane)for(unsigned selector=0;selector<8;++selector){
   const unsigned word=(0xfac&~(7u<<(lane*3)))|(selector<<(lane*3));
   const bool result=Gen5QueuedDepthViewInfo(image,source,VK_FORMAT_R32_SFLOAT,word,info);
   assert(result==(selector==0||selector==1||selector>=4));
   if(result)for(auto c:{info.components.r,info.components.g,info.components.b,info.components.a})
    assert(c!=VK_COMPONENT_SWIZZLE_ONE&&c!=VK_COMPONENT_SWIZZLE_IDENTITY);
  }
 }
 for(auto source:{VK_FORMAT_D16_UNORM,VK_FORMAT_S8_UINT,VK_FORMAT_R32_SFLOAT})
  assert(!Gen5QueuedDepthViewInfo(image,source,VK_FORMAT_R32_SFLOAT,0xfac,info));
 for(auto sampled:{VK_FORMAT_R32_UINT,VK_FORMAT_R32_SINT,VK_FORMAT_R16_UNORM,VK_FORMAT_R8_UINT})
  assert(!Gen5QueuedDepthViewInfo(image,VK_FORMAT_D32_SFLOAT,sampled,0xfac,info));
 assert(!Gen5QueuedDepthViewInfo(VkImage{},VK_FORMAT_D32_SFLOAT,VK_FORMAT_R32_SFLOAT,0xfac,info));
 struct B{unsigned kind;std::vector<unsigned>resources;};
 for(unsigned kind=0;kind<25;++kind){std::vector<B>bindings{{kind,{0}}};
  assert(Gen5QueuedDepthFloatBindings(bindings,0)==(kind==1));assert(!Gen5QueuedDepthFloatBindings(bindings,1));}
 std::vector<B>mixed{{1,{0}},{7,{0}}};assert(!Gen5QueuedDepthFloatBindings(mixed,0));
}
''',preamble='')

 def test_actual_producer_accepts_optional_sampled_usage_only_in_its_own_selected_mode(self):
  whole.WholeQueuedFlow.execute(self,whole.WholeQueuedFlow().fixture()+r'''
int main(){for(unsigned scenario=0;scenario<5;++scenario){Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);
 p.queued_depth_binding=scenario>=2;
 if(scenario)g_pending_colors.depth_image.sampled_creation.image.usage|=VK_IMAGE_USAGE_SAMPLED_BIT;
 if(scenario==3)g_pending_colors.depth_image.sampled_creation.image.usage|=VK_IMAGE_USAGE_STORAGE_BIT;
 if(scenario==4)g_pending_colors.depth_image.sampled_creation.image.usage&=~VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
 enqueue(p,200);enqueue(p,201);gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=false;
 auto result=TryQueueGen5PendingOutputs(p,read,write,nullptr);if(observer.joinable())observer.join();
 const bool accepted=scenario==0||scenario==2;
 assert((result==Gen5DeferOutputResult::Protected)==accepted);
 if(accepted){auto pin=p.queued_depth_images.FindMatching(p.graphics_pipeline_device_generation,
  [](auto&,auto&){return true;},[](auto&){return true;});assert(pin&&pin->Tickets().size()==3);
  assert(bool(pin->ResourceValue().creation_usage&VK_IMAGE_USAGE_SAMPLED_BIT)==(scenario==2));
  assert(downloads==1&&RetireQueuedGen5BeforeBoundary(p));}
 else{assert(result==Gen5DeferOutputResult::Fallback&&!native_submits&&!downloads);
  assert(DrainGen5DeferredDraws(p)==VK_SUCCESS);}
 for(auto&weak:p.queued_independent_readbacks)if(auto r=weak.lock()){(void)r->FreezeForDeviceClose();assert(r->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!owners&&!inflight);
 g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
}}
''')

 def test_ps4_header_empty_and_no_new_source_permission_or_fake_retirement(self):
  from tests import test_ps5_gpu_content_ps4_isolation_execution as isolation
  self.assertEqual(isolation.GpuContentPs4Isolation().preprocess((BASE/'gen5_queued_depth_binding.h').read_text()),[])
  text=(BASE/'vulkan_presenter.cpp').read_text()
  body=extract.block(text,'if (presenter.queued_depth_binding) for')
  for forbidden in ('read_bytes(', 'AwaitRetirement(', 'vkCmdCopy', 'CaptureProducer('):self.assertNotIn(forbidden,body)
  self.assertIn('native.depth_sample_pin->ResourceValue()',body)
  self.assertIn('VK_FORMAT_FEATURE_SAMPLED_IMAGE_FILTER_LINEAR_BIT',body)
  self.assertIn('sampled_views[i] = view;',body)
  self.assertIn('owned.views = std::move(sampled_views);',text)
  self.assertIn('owned.queued_sampled_pins.push_back(std::move(image.depth_sample_pin));',text)
  self.assertIn('add_bytes(image.depth_sample_pin->AllocationBytes());',text)
  self.assertIn('if (image.direct_depth_binding)',text)
  self.assertIn('RecordGen5QueuedSampledDependency(command_buffer,native.image,',text)

 def test_actual_consumer_promotion_refusals_and_original_cohort_keep_alias_and_source_until_retirement(self):
  text=(BASE/'vulkan_presenter.cpp').read_text()
  body=extract.block(text,'if (presenter.queued_depth_binding) for')
  transfer=text[text.index('            if (image.depth_sample_pin)\n                owned.queued_sampled_pins'):]
  transfer=transfer[:transfer.index('            if (image.linear_upload_pin)')]
  cpp=whole.WholeQueuedFlow().fixture()
  create=extract.block(cpp,'VkResult vkCreateImageView(')
  cpp=cpp.replace(create,r'''
bool consume_view{};unsigned alias_creates{},alias_destroys{};VkResult alias_result=VK_SUCCESS;
VkResult vkCreateImageView(VkDevice,const VkImageViewCreateInfo*ci,const void*,VkImageView*out){
 if(!consume_view){assert(ci->image==fork_destination);if(fork_fail_stage==4)return VK_ERROR_OUT_OF_DEVICE_MEMORY;
  *out=H<VkImageView>(302);return VK_SUCCESS;}
 ++alias_creates;assert(ci->image==H<VkImage>(140)&&ci->format==VK_FORMAT_D32_SFLOAT_S8_UINT);
 assert(ci->subresourceRange.aspectMask==VK_IMAGE_ASPECT_DEPTH_BIT&&ci->components.g==VK_COMPONENT_SWIZZLE_ZERO);
 if(alias_result!=VK_SUCCESS)return alias_result;*out=H<VkImageView>(444);return VK_SUCCESS;
}''',1)
  destroy=extract.block(cpp,'VKAPI_ATTR void VKAPI_CALL vkDestroyImageView(')
  cpp=cpp.replace(destroy,r'''
unsigned alias_destroys{};
VKAPI_ATTR void VKAPI_CALL vkDestroyImageView(VkDevice,VkImageView view,const VkAllocationCallbacks*){
 assert(!inflight);if(view==H<VkImageView>(444))++alias_destroys;
}''',1).replace('unsigned alias_creates{},alias_destroys{};','unsigned alias_creates{};',1)
  cpp+='\n#include "'+(BASE/'gen5_queued_depth_binding.h').as_posix()+'"\n'+r'''
unsigned input_case{};
// Native fatal adapter is a seam for this local consumer-only stand-in.
// Keep the actual failed flag and every original cleanup/retirement assertion.
#undef LSX4_MARK_PRESENTER_FAILED
#define LSX4_MARK_PRESENTER_FAILED(p) ((p).permanently_failed=true)
struct Caps {VkFormatFeatureFlags features=VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT;
 VkFormatProperties FormatProperties(VkPhysicalDevice,VkFormat format)const{
  assert(format==VK_FORMAT_D32_SFLOAT_S8_UINT);VkFormatProperties p{};p.optimalTilingFeatures=features;return p;}};
struct NativeInput{Gen5QueuedGraphicsImagePin depth_sample_pin;bool color_input_copy{},direct_depth_binding{},retained_hit{},retained_sampled{};
 unsigned array_layers=1;VkImageAspectFlags depth_sample_aspect=VK_IMAGE_ASPECT_DEPTH_BIT,aspect_mask=VK_IMAGE_ASPECT_COLOR_BIT;
 VkFormat format=VK_FORMAT_R32_SFLOAT;VkImage image{};VkDeviceMemory memory{};VkImageView view{};size_t linear_size=65536;};
bool consume(Presenter&host){
 struct{bool queued_depth_binding=true,permanently_failed{};VkDevice device=H<VkDevice>(1);VkPhysicalDevice physical_device=H<VkPhysicalDevice>(2);
  Caps gen5_format_capabilities;struct{uint64_t views{},reads{},bytes{},refusals{};}queued_depth_binding_stats;}presenter;
 unsigned cleanups{};auto cleanup=[&]{assert(presenter.permanently_failed);++cleanups;};auto reject=[&](auto){assert(cleanups==1);return false;};
 struct Binding{bool depth_compare{};unsigned descriptor_dword_count=4;std::array<unsigned,4>descriptor{0,0,0,0xfac};};
 struct Descriptor{unsigned kind=1;std::vector<unsigned>resources{0};};
 struct Sampler{std::array<unsigned,4>descriptor{};};
 struct{std::vector<Binding>images{Binding{}};std::vector<Descriptor>descriptors{Descriptor{}};
  std::vector<Sampler>samplers{Sampler{}};}pixel_program;
 std::vector<NativeInput>images(1);auto&n=images[0];
 unsigned ticket_checks{};n.depth_sample_pin=host.queued_depth_images.FindMatching(host.graphics_pipeline_device_generation,
  [](const auto&,const auto&){return true;},[&](auto&){++ticket_checks;return true;});
 assert(n.depth_sample_pin&&ticket_checks==3);alias_creates=alias_destroys=0;alias_result=VK_SUCCESS;
 if(input_case==1)presenter.queued_depth_binding=false;if(input_case==2)n.depth_sample_pin.reset();
 if(input_case==3)n.color_input_copy=true;if(input_case==4)n.depth_sample_aspect=VK_IMAGE_ASPECT_STENCIL_BIT;
 if(input_case==5)pixel_program.images[0].depth_compare=true;if(input_case==6)pixel_program.images[0].descriptor_dword_count=3;
 if(input_case==7)n.array_layers=2;if(input_case==8)pixel_program.descriptors[0].kind=7;
 if(input_case==9)pixel_program.descriptors[0].resources={1};
 if(input_case==11)presenter.gen5_format_capabilities.features=0;
 if(input_case==12||input_case==17)pixel_program.samplers[0].descriptor[2]=1u<<20;
 if(input_case==17)presenter.gen5_format_capabilities.features|=VK_FORMAT_FEATURE_SAMPLED_IMAGE_FILTER_LINEAR_BIT;
 if(input_case==13)n.format=VK_FORMAT_R32_UINT;if(input_case==14)pixel_program.images[0].descriptor[3]=0xfaa;
 if(input_case==15)alias_result=VK_ERROR_OUT_OF_HOST_MEMORY;
 if(input_case==16)alias_result=VK_ERROR_DEVICE_LOST;
 if(input_case==18)pixel_program.descriptors.push_back({22,{0}});
 if(input_case==19)for(unsigned kind:{0u,13u,15u,16u,17u})pixel_program.descriptors.push_back({kind,{0}});
 std::vector<VkImageView>sampled_views(1);consume_view=true;
'''+body+r'''
 consume_view=false;const bool accepted=input_case==0||input_case==17||input_case==19;
 assert(n.direct_depth_binding==accepted&&n.retained_hit==accepted&&n.retained_sampled==accepted);
 assert(presenter.queued_depth_binding_stats.views==unsigned(accepted));
 assert(presenter.queued_depth_binding_stats.bytes==(accepted?65536u:0u));
 if(!accepted){assert(!n.image&&!sampled_views[0]&&!alias_destroys);return true;}
 assert(alias_creates==1&&sampled_views[0]==H<VkImageView>(444));
 assert(n.image==H<VkImage>(140)&&n.memory==H<VkDeviceMemory>(140)&&n.view==sampled_views[0]);
 assert(n.aspect_mask==VK_IMAGE_ASPECT_DEPTH_BIT&&n.format==VK_FORMAT_D32_SFLOAT_S8_UINT);
 std::weak_ptr<const void>source=n.depth_sample_pin;
 Gen5DeferredDrawResources owned;
 for(auto&image:images){
'''+transfer+r'''
  assert(false);
 }
 owned.views=std::move(sampled_views);
 assert(!images[0].image&&!images[0].depth_sample_pin&&owned.queued_sampled_pins.size()==1&&owned.views.size()==1);
 enqueue(host,202);host.deferred_draws.back().queued_sampled_pins=std::move(owned.queued_sampled_pins);
 host.deferred_draws.back().views=std::move(owned.views);
 auto prepared=NativeProof::Prepare();auto*c=TakeGen5QueuedDrawCohort(host,prepared,H<VkCommandBuffer>(19),no_outputs);assert(c);
 prepared.resolution.Accept();inflight=true;retired=false;
 assert(!ReapGen5QueuedDrawCohort(host,*c,false)&&!source.expired()&&!alias_destroys);
 assert(ReapGen5QueuedDrawCohort(host,*c,true)&&alias_destroys==1&&!inflight);
 return true;
}
int main(){for(input_case=0;input_case<20;++input_case){Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);
 p.queued_depth_binding=true;
 if(input_case!=10)g_pending_colors.depth_image.sampled_creation.image.usage|=VK_IMAGE_USAGE_SAMPLED_BIT;
 enqueue(p,200);enqueue(p,201);gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=false;
 assert(TryQueueGen5PendingOutputs(p,read,write,nullptr)==Gen5DeferOutputResult::Protected);observer.join();
 assert(RetireQueuedGen5BeforeBoundary(p));assert(consume(p)==(input_case!=16));consume_view=false;assert(downloads==1);
 for(auto&weak:p.queued_independent_readbacks)if(auto r=weak.lock()){(void)r->FreezeForDeviceClose();assert(r->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!owners&&!inflight);
 g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
}}
'''
  whole.WholeQueuedFlow.execute(self,cpp)

 def test_actual_optional_depth_creation_falls_back_without_destroying_borrowed_or_losing_shape(self):
  text=(BASE/'vulkan_presenter.cpp').read_text()
  anchor=text.index('        constexpr VkImageUsageFlags old_usage = VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT |')
  start=text.rfind('    if (depth_attachment.active) {',0,anchor)
  body=extract.block(text[start:],'if (depth_attachment.active) {')
  self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_queued_depth_binding.h"
#include <cassert>
using namespace Lsx4::Ps5Desktop;
template<class T>T H(uintptr_t n){return (T)n;}
unsigned destroys{},attempts{},scenario{};
#define LSX4_MARK_PRESENTER_FAILED(p) ((p).permanently_failed=true)
void vkDestroyImageView(VkDevice,VkImageView,const void*){++destroys;}
void vkDestroyImage(VkDevice,VkImage,const void*){++destroys;}
void vkFreeMemory(VkDevice,VkDeviceMemory,const void*){++destroys;}
bool run(){
 struct{bool active=true;}depth_attachment;
 struct{bool queued_depth_binding=true,permanently_failed{},reference_combat_flow{};VkDevice device=H<VkDevice>(1);
  struct{bool attachment_feedback_loop{};}capability_profile;}presenter;
 VkResult image_create_failure=VK_SUCCESS;
 struct{bool retained_hit{},allocation_pool_eligible{};VkImage image{};VkImageView view{};VkDeviceMemory memory{};
  unsigned format=126,aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT;size_t allocation_bytes{};
  struct{VkImageCreateInfo image{};}published_sampled_creation;}depth_target;
 unsigned render_width=128,render_height=128;destroys=attempts=0;unsigned cleanups{};
 auto cleanup=[&]{++cleanups;};auto reject=[](auto){return false;};
 constexpr auto original=VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
 if(scenario==0)presenter.queued_depth_binding=false;
 if(scenario==7)presenter.queued_depth_binding=false;
 if(scenario>=4){depth_target.retained_hit=true;depth_target.image=H<VkImage>(20);
  depth_target.memory=H<VkDeviceMemory>(21);depth_target.view=H<VkImageView>(22);
  depth_target.published_sampled_creation.image.usage=original|(scenario>=5?VK_IMAGE_USAGE_SAMPLED_BIT:0);}
 if(scenario==8){depth_target={};depth_target.format=126;depth_target.aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT;}
 auto create_image=[&](auto&n,unsigned w,unsigned h,unsigned d,unsigned layers,VkImageUsageFlags usage,unsigned type){
  ++attempts;assert(w==128&&h==128&&d==1&&layers==1&&type==9&&n.format==126&&n.aspect_mask==VK_IMAGE_ASPECT_DEPTH_BIT);
  if(usage&VK_IMAGE_USAGE_SAMPLED_BIT){
   if(scenario==8){image_create_failure=VK_ERROR_DEVICE_LOST;return false;}
   if(scenario==2)return false;
   if(scenario==3){n.image=H<VkImage>(30);n.memory=H<VkDeviceMemory>(31);n.view=H<VkImageView>(32);
    n.allocation_bytes=999;n.allocation_pool_eligible=true;return false;}
   if(scenario==6)return false;
  }
  else{assert(usage==original);if(scenario==7)return false;}
  return true;
 };
'''+body+r'''
 assert(!cleanups);assert(attempts==((scenario==2||scenario==3)?2u:1u));
 assert(destroys==(scenario==3?3u:0u));
 if(scenario==3)assert(!depth_target.image&&!depth_target.memory&&!depth_target.view&&!depth_target.allocation_bytes&&
  !depth_target.allocation_pool_eligible&&!depth_target.published_sampled_creation.image.usage);
 return true;
}
int main(){for(scenario=0;scenario<9;++scenario){bool result=run();assert(result!=(scenario==6||scenario==7||scenario==8));
 if(scenario>=4)assert(!destroys);}}
''',preamble='')
if __name__=='__main__':unittest.main(verbosity=2)

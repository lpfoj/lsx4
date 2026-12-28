"""Execute WHOLE production queued producer + original cleanup/restore.

Native acceptance and runtime gate calls are explicit seams. Their real PFN and
atomic11-gate adapters have separate execution suites; this is not GPU/FPS proof.
No actual game bytes, device, file or progression are changed.
"""
import unittest
from tests import test_ps5_queued_draw_cohort_execution as cohort
from tests import test_exact_snapshot_retry_execution as extract

ROOT=cohort.ROOT
BASE=ROOT/'src/executor/ps5_desktop'


class WholeQueuedFlow(unittest.TestCase):
    execute=cohort.QueuedDrawCohort.execute

    def test_actual_selection_latches_only_with_configured_title_device_and_strict_marker(self):
        text=cohort.SOURCE.read_text()
        body=extract.block(text,'if (!presenter.queued_output_flow_checked && !g_pipeline_cache_title.empty() && presenter.device) {')


        body=body.replace('Gen5FrameResourceBudget::Read(', 'FrameBudgetRead(')
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(BASE/'gen5_frame_resource_budget.h').as_posix()+'"\n'+r'''
#include <string>
#include <cassert>
#include <memory>
constexpr int ANDROID_LOG_INFO=4;template<class...T>void __android_log_print(T...){}
#include <atomic>
struct ScheduledDomain {void SelectScheduledDomain(uintptr_t){}};
struct SelectionBatch{uintptr_t Domain(){return 8;}};using Gen5NativeBatch=SelectionBatch;
struct Ps5ParallelWork{static inline bool selected{};static void SelectTitleParallelPolicy(bool value){selected=value;}};
std::unique_ptr<SelectionBatch>g_gen5_native_batch;
using Lsx4::Ps5Desktop::Gen5FrameResourceBudget;
bool memory_selected{},memory_probe_high=true,allocation_selected{};
auto FrameBudgetRead(bool selected){return Gen5FrameResourceBudget::Select(selected,
 24ull*1024*1024*1024,(memory_probe_high?16ull:4ull)*1024*1024*1024);}
struct Gen5IndependentReadback{struct Pool{size_t bytes;explicit Pool(const Gen5FrameResourceBudget&p):bytes(p.ReadbackBytes()){}size_t BudgetLimit()const{return bytes;}};};
struct SelectionBudget {static constexpr size_t MaxConfigurableBytes=128u*1024u*1024u;size_t bytes=64u*1024u*1024u;
 bool SetEmptyBudgetLimit(size_t n){bytes=n;return true;}bool SetEmptyFrameBudget(const Gen5FrameResourceBudget&p){if(!p.Qualified())return false;bytes=p.ImageBytes();return true;}size_t BudgetLimit(){return bytes;}size_t LiveOwners(){return 0;}size_t LiveBytes(){return 0;}};
using Gen5ProtectedGraphicsSampledCache=SelectionBudget;
struct Presenter{Gen5FrameResourceBudget frame_resource_budget{};std::shared_ptr<Gen5IndependentReadback::Pool>independent_readback_pool;bool draw_resource_recycling{};SelectionBudget protected_sampled_images;ScheduledDomain queued_sampled_images,queued_depth_images;bool gpu_input_zero_source{},wide_draws{},wide_draw_selection_checked{},readonly_depth_tile_pass{},reference_combat_flow{},queued_output_flow{},queued_output_flow_checked{},queued_depth_sample{},queued_depth_clear{},resident_depth_planes{},resident_depth_feedback{},readonly_depth_attachment{},resident_scanout{},queued_completion_recycling{},resident_buffer_flow{},resident_attachment_flow{},fresh_cpu_upload_flow{},queued_color_input_copy{},queued_depth_binding{},tile_pass_batch{},protected_output=true,pending_retile_diagnostic{};unsigned device=1;struct{bool attachment_store_none{},attachment_feedback_loop{};}capability_profile;};
std::string g_pipeline_cache_title;bool strict_selected{},depth_selected{},clear_selected{},resident_selected{},feedback_selected{},readonly_selected{},scanout_selected{},recycling_selected{},buffers_selected{},attachments_selected{},fresh_selected{},color_input_selected{},depth_binding_selected{};unsigned selector_calls{};
bool budget_selected{};
std::atomic<bool>g_resident_scanout_selected{};
std::atomic<bool>g_resident_buffer_selected{};
bool Ps5TitleScopedDiagnosticEnabled(const char*name){++selector_calls;
 if(std::string(name)=="diag-ps5-reference-memory-combination-scoped")return memory_selected;
 if(std::string(name)=="diag-ps5-protected-images128-scoped")return budget_selected;
 if(std::string(name)=="diag-ps5-wide-draws-scoped")return false;
 if(std::string(name)=="diag-ps5-readonly-depth-tile-pass-scoped")return false;
 if(std::string(name)=="diag-ps5-reference-combat-flow-scoped")return true;
 if(std::string(name)=="diag-ps5-reference-allocation-capacity-scoped")return allocation_selected;
 if(std::string(name)=="diag-ps5-gpu-input-zero-source-scoped")return true;
 if(std::string(name)=="diag-ps5-queued-depth-sampled-scoped")return depth_selected;
 if(std::string(name)=="diag-ps5-queued-depth-clear-scoped")return clear_selected;
 if(std::string(name)=="diag-ps5-resident-depth-planes-scoped")return resident_selected;
 if(std::string(name)=="diag-ps5-resident-depth-feedback-scoped")return feedback_selected;
 if(std::string(name)=="diag-ps5-readonly-depth-attachment-scoped")return readonly_selected;
 if(std::string(name)=="diag-ps5-resident-scanout-scoped")return scanout_selected;
 if(std::string(name)=="diag-ps5-completion-recycling-scoped")return recycling_selected;
 if(std::string(name)=="diag-ps5-resident-buffer-flow-scoped")return buffers_selected;
 if(std::string(name)=="diag-ps5-resident-attachment-flow-scoped")return attachments_selected;
 if(std::string(name)=="diag-ps5-fresh-gpu-input-scoped")return fresh_selected;
 if(std::string(name)=="diag-ps5-queued-color-input-copy-scoped")return color_input_selected;
 if(std::string(name)=="diag-ps5-queued-depth-binding-scoped")return depth_binding_selected;
 assert(std::string(name)=="diag-ps5-queued-output-flow-scoped");return strict_selected;}
constexpr size_t Gen5DeferredDrawLimit=64,Gen5DeferredDrawBytes=128u*1024u*1024u;
size_t Gen5ActiveDrawLimit(const Presenter&p){return p.wide_draws?64u:16u;}
void select(Presenter&presenter){'''+body+r'''}
int main(){for(unsigned mode=0;mode<16384;++mode)for(unsigned scenario=0;scenario<6;++scenario){Presenter p;selector_calls=0;strict_selected=true;depth_selected=bool(mode&1);clear_selected=bool(mode&2);resident_selected=bool(mode&4);feedback_selected=bool(mode&8);readonly_selected=bool(mode&16);p.capability_profile.attachment_store_none=bool(mode&32);scanout_selected=bool(mode&64);recycling_selected=bool(mode&128);buffers_selected=bool(mode&256);attachments_selected=bool(mode&512);fresh_selected=bool(mode&1024);color_input_selected=bool(mode&2048);depth_binding_selected=bool(mode&4096);budget_selected=bool(mode&8192);g_resident_scanout_selected=false;
 g_pipeline_cache_title="PPSA28997";
 if(scenario==1)g_pipeline_cache_title="PPSA03061";
 if(scenario==2)strict_selected=false;
 if(scenario==3)p.protected_output=false;
 if(scenario==4)p.pending_retile_diagnostic=true;
 if(scenario==5){g_pipeline_cache_title.clear();select(p);assert(!p.queued_output_flow_checked&&!selector_calls);
  g_pipeline_cache_title="PPSA28997";p.device=0;select(p);assert(!p.queued_output_flow_checked&&!selector_calls);p.device=1;}
 select(p);assert(p.queued_output_flow_checked&&p.queued_output_flow==(scenario==0||scenario==5));
 assert(p.queued_depth_sample==(p.queued_output_flow&&depth_selected));
 assert(p.queued_depth_clear==(p.queued_output_flow&&clear_selected));
 assert(p.resident_depth_planes==(p.queued_depth_clear&&resident_selected));
 assert(p.resident_depth_feedback==(p.resident_depth_planes&&p.queued_depth_sample&&feedback_selected));
 assert(p.readonly_depth_attachment==(p.queued_output_flow&&readonly_selected&&p.capability_profile.attachment_store_none));
 assert(p.resident_scanout==(p.queued_output_flow&&scanout_selected));
 assert(p.queued_completion_recycling==(p.queued_output_flow&&(recycling_selected||attachments_selected)));
 assert(p.resident_buffer_flow==(p.queued_output_flow&&buffers_selected));
 assert(p.resident_attachment_flow==(p.queued_output_flow&&attachments_selected));
 assert(p.reference_combat_flow==(p.resident_attachment_flow&&g_pipeline_cache_title=="PPSA28997"));
 assert(Ps5ParallelWork::selected==p.reference_combat_flow);
 assert(p.gpu_input_zero_source==p.reference_combat_flow);
 assert(p.protected_sampled_images.BudgetLimit()==(p.reference_combat_flow&&budget_selected?128u:64u)*1024u*1024u);
 assert(p.fresh_cpu_upload_flow==(p.resident_attachment_flow&&fresh_selected));
 assert(p.queued_color_input_copy==(p.resident_attachment_flow&&color_input_selected));
 assert(p.queued_depth_binding==(p.resident_attachment_flow&&p.queued_depth_sample&&depth_binding_selected));
 assert(p.tile_pass_batch==p.resident_attachment_flow);
 assert(g_resident_scanout_selected.load()==p.resident_scanout);
 assert(g_resident_buffer_selected.load()==p.resident_buffer_flow);
 auto previous=p.queued_output_flow;auto calls=selector_calls;strict_selected=!strict_selected;select(p);
 assert(p.queued_output_flow==previous&&selector_calls==calls);
}
 for(bool qualified:{false,true})for(bool enlarged:{false,true}){Presenter p;
  strict_selected=attachments_selected=budget_selected=memory_selected=true;
  p.draw_resource_recycling=true;memory_probe_high=qualified;allocation_selected=enlarged;g_pipeline_cache_title="PPSA28997";
  select(p);assert(p.reference_combat_flow);
  assert(p.protected_sampled_images.BudgetLimit()==(qualified?512u:128u)*1024u*1024u);
  assert(bool(p.independent_readback_pool)==qualified);
  if(qualified)assert(p.independent_readback_pool->BudgetLimit()==768u*1024u*1024u);
  assert(p.frame_resource_budget.Qualified()==(qualified&&enlarged));
 }
}
''')

    def fixture(self):
        text=cohort.SOURCE.read_text()
        cpp=cohort.QueuedDrawCohort().fixture()
        preamble='\n'.join('#include "'+(BASE/name).as_posix()+'"' for name in (
            'gen5_private_output_mappings.h','gen5_queued_image_cache.h','gen5_image_lookup_pressure.h','gen5_queued_output_job.h',
            'gen5_queued_color_admission.h','gen5_resident_depth_planes.h','gen5_resident_scanout_pipeline.h',
            'gen5_resident_buffer_versions.h','gen5_fresh_upload.h','gen5_mutable_depth_feedback.h','gen5_queued_depth_clear.h'))
        cpp='#define LSX4_PS5_DESKTOP_PATH 1\n#define VK_NO_PROTOTYPES 1\n#define VK_USE_PLATFORM_ANDROID_KHR 1\n'+preamble+'\n'+cpp
        cpp=cpp.replace('struct NativeProof final:',r'''
std::shared_ptr<Gen5QueuedProducer> expected_producer;
std::atomic<bool> observer_done{};bool early_observer{};
unsigned commits{},native_submits{},downloads{},preparations{};
bool gates_returned{};VkResult native_result=VK_SUCCESS;
struct NativeProof final:''',1)
        cpp=cpp.replace('Q::Preparation resolution;','Q::Preparation resolution;VkResult setup_result=VK_SUCCESS;',1)
        cpp=cpp.replace('unsigned waits{},closes{};',r'''
 template<class Api>static Prepared Prepare(const Api&,std::mutex&,VkDevice,VkQueue,size_t prefix){
  auto prepared=Prepare(prefix);expected_producer=prepared.resolution.Producer();return prepared;}
 VkResult submission=VK_NOT_READY;
 VkResult Submit(Q::Preparation& resolution,std::span<const VkCommandBuffer>commands)noexcept{
  assert(commits==1&&gates_returned&&!commands.empty()&&!observer_done);++native_submits;
  submission=native_result;
  if(submission==VK_SUCCESS){inflight=true;retired=false;resolution.Accept();}
  else if(submission==VK_ERROR_DEVICE_LOST){inflight=false;lost=true;resolution.DeviceLost();}
  else resolution.Reject();
  if(early_observer&&submission==VK_SUCCESS){auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
   while(!observer_done){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}}
  return submission;
 }
 unsigned waits{},closes{};''',1)
        cpp=cpp.replace('return {VK_NOT_READY,lost?', 'return {submission,lost?',1)
        pos=cpp.index('struct Gen5QueuedDrawCohort {')
        types=r'''
using Gen5QueuedGraphicsImageCache=Gen5QueuedImageCache<Gen5RetainedImageKey,Gen5RetainedImage,
 Gen5SharedSampledDeleter,Gen5ProtectedGraphicsSampledCache,Gen5QueuedNativeFence>;
using Gen5QueuedGraphicsImagePin=Gen5QueuedGraphicsImageCache::Pin;
struct ModelReadback {
 struct Pool{};
 std::vector<uint8_t>bytes;std::shared_ptr<const void>image_pin;std::shared_ptr<Gen5QueuedProducer>producer;
 bool activated{},closed{},batch{},recorded{};
 template<class Api>static std::shared_ptr<ModelReadback> PrepareForRetiredProducer(const Api&,std::mutex&,
  VkDevice,VkQueue,unsigned,const VkPhysicalDeviceMemoryProperties&,std::shared_ptr<const void>pin,
  VkImage,unsigned,unsigned,size_t count,size_t budget,std::shared_ptr<Pool>,VkImageAspectFlags aspect,bool batch=false,VkImageAspectFlags barrier_aspect=0,bool demand=false){
  assert(!batch||!demand);
  if(!barrier_aspect)barrier_aspect=aspect;
  assert((barrier_aspect&aspect)==aspect&&
   (barrier_aspect==aspect||barrier_aspect==(VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT)));
  assert(pin&&(aspect==VK_IMAGE_ASPECT_COLOR_BIT||aspect==VK_IMAGE_ASPECT_DEPTH_BIT||aspect==VK_IMAGE_ASPECT_STENCIL_BIT));
  if(count*2+sizeof(ModelReadback)>budget)return {};
  auto result=std::make_shared<ModelReadback>();result->bytes.assign(count,0x39);result->image_pin=std::move(pin);
  result->producer=expected_producer;result->batch=batch;++preparations;return result;
 }
 bool RecordInProducer(VkCommandBuffer command){assert(command&&batch&&!recorded);recorded=true;return true;}
 size_t LinearBytes()const noexcept{return bytes.size();}
 size_t OwnedBytes()const noexcept{return sizeof(*this)+2*bytes.size();}
 bool ActivateAfterRetirement(bool proof)noexcept{
  assert(proof&&!closed&&(!batch||recorded)&&producer->CurrentStatus()==Gen5QueuedProducer::Status::Retired);activated=true;return true;}
 bool ConsumeRetired(void*context,Gen5QueuedOutputSource::Consumer consume)noexcept{
  assert(activated&&!inflight);++downloads;return consume(context,bytes);}
 bool FreezeForDeviceClose()noexcept{closed=true;image_pin.reset();return activated;}
};
using Gen5IndependentReadback=ModelReadback;
using Gen5QueuedIndependentReadback=ModelReadback;
using Gen5QueuedColorSource=Gen5QueuedReadback<ModelReadback>;
using Gen5ResidentBuffers=Gen5ResidentBufferVersions<Gen5ReusableHostBuffer,Gen5CpuLinearUploadDeleter,Gen5QueuedNativeFence>;
std::mutex g_gen5_queue_mutex;
struct UnselectedBatch {
 template<class...T>bool Enqueue(T&&...){assert(false);return false;}
 struct Statistics{unsigned submissions{},cohorts{},commands{},failures{};};
 Statistics Stats(){return {};}
 unsigned LastAdmission(){return 0;}
 VkResult TerminalResult(){return VK_SUCCESS;}
};
UnselectedBatch* g_gen5_native_batch{};
void FlushGen5NativeSubmissionBatch(){}
'''
        cpp=cpp[:pos]+types+cpp[pos:]
        presenter=extract.block(cpp,'struct Presenter {')
        start=text.index('    bool queued_output_flow{};')
        end=text.index('    std::vector<std::weak_ptr<Gen5IndependentReadback>> independent_readbacks;',start)
        fields=text[start:end]+'\nstd::shared_ptr<Gen5IndependentReadback::Pool>independent_readback_pool;\n'
        fields=fields.replace('    Gen5ProtectedGraphicsSampledCache protected_sampled_images;','')


        fields=fields.replace('    Gen5PendingShaderOrder pending_shader_order;','')
        fields=fields.replace('    std::uint64_t shader_order_prefixes{};','')
        fields=fields.replace('    bool wide_draws{};','')
        fields+='VkPhysicalDeviceMemoryProperties memory_properties{};unsigned queue_family{};bool pending_image_pool_diagnostic{};Pool retired_graphics_images;struct{bool attachment_feedback_loop{};}capability_profile;\n'
        cpp=cpp.replace(presenter,presenter[:-1]+fields+'\n}',1)
        cpp+=r'''
std::array<Gen5PrivateOutputMappings::ProducerReceipt,8>g_pending_color_producers;
std::array<Gen5PrivateOutputMappings::ProducerReceipt,3>g_pending_depth_producers;
std::array<std::shared_ptr<const void>,3>g_pending_depth_mapping_pins;
std::array<Gen5ProtectedOutputTicket,3>g_pending_depth_epoch_tickets;
bool g_pending_depth_epoch_reentered{};
std::atomic<bool>g_pending_colors_active{};
using Inherit=bool(*)(void*,const Gen5ProtectedOutputTicket&,Gen5PrivateOutputMappings::ProducerReceipt&);
Inherit inherit_hook{};
Inherit ResolveVulkanGen5InheritPrivateProducer(VulkanGen5ReadBytes,VulkanGen5WriteBytes){return inherit_hook;}
struct Gen5QueuedOutputRequest {
 Gen5PrivateOutputMappings::ProducerReceipt producer;
 std::shared_ptr<const Gen5CanonicalImageUpdate>plan;
 std::shared_ptr<Gen5QueuedOutputSource>source;
 void(*split)(unsigned,unsigned,void*,void(*)(void*,unsigned,unsigned)){};
};
using Commit=Gen5DeferOutputResult(*)(void*,std::span<const Gen5QueuedOutputRequest>,std::span<Gen5ProtectedOutputTicket>);
Commit commit_hook{};
Commit ResolveVulkanGen5CommitQueuedOutputs(VulkanGen5ReadBytes,VulkanGen5WriteBytes){return commit_hook;}
enum class Gen5ImageCreditReliefResult{NoWork,Published,Failed};
using VulkanGen5RelieveImageCreditPressure=Gen5ImageCreditReliefResult(*)(void*);
VulkanGen5RelieveImageCreditPressure ResolveVulkanGen5RelieveImageCreditPressure(VulkanGen5ReadBytes,VulkanGen5WriteBytes){return nullptr;} // Pressure adapter tested with the actual coordinator separately.
Gen5CanonicalImageUpdate::Split PrepareGen5CanonicalPublicationSplit(bool){return nullptr;} // Explicit CPU-pool seam, tested separately.
'''


        cpp+=r'''
unsigned fork_creates{},fork_copies{},fork_fail_stage{};VkImage fork_destination{};
VkResult vkCreateImage(VkDevice,const VkImageCreateInfo*ci,const void*,VkImage*out){
 ++fork_creates;assert(ci->initialLayout==VK_IMAGE_LAYOUT_UNDEFINED&&ci->extent.width==128&&ci->extent.height==128);
 if(fork_fail_stage==1)return VK_ERROR_OUT_OF_DEVICE_MEMORY;*out=H<VkImage>(300);fork_destination=*out;return VK_SUCCESS;}
void vkGetImageMemoryRequirements(VkDevice,VkImage,VkMemoryRequirements*out){*out={131072,256,1};}
VkResult vkAllocateMemory(VkDevice,const VkMemoryAllocateInfo*,const void*,VkDeviceMemory*out){
 if(fork_fail_stage==2)return VK_ERROR_OUT_OF_DEVICE_MEMORY;*out=H<VkDeviceMemory>(301);return VK_SUCCESS;}
VkResult vkBindImageMemory(VkDevice,VkImage,VkDeviceMemory,VkDeviceSize){return fork_fail_stage==3?VK_ERROR_OUT_OF_DEVICE_MEMORY:VK_SUCCESS;}
VkResult vkCreateImageView(VkDevice,const VkImageViewCreateInfo*ci,const void*,VkImageView*out){
 assert(ci->image==fork_destination);if(fork_fail_stage==4)return VK_ERROR_OUT_OF_DEVICE_MEMORY;
 *out=H<VkImageView>(302);return VK_SUCCESS;}
void vkCmdCopyImage(VkCommandBuffer,VkImage source,VkImageLayout sl,VkImage destination,VkImageLayout dl,
 uint32_t count,const VkImageCopy*region){assert(source==H<VkImage>(140)&&destination==fork_destination&&source!=destination);
 assert(sl==VK_IMAGE_LAYOUT_GENERAL&&dl==VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL&&count==1);
 assert(region->extent.width==128&&region->extent.height==128&&region->extent.depth==1);
 assert(region->srcSubresource.aspectMask==region->dstSubresource.aspectMask);
 assert(region->srcSubresource.aspectMask==VK_IMAGE_ASPECT_DEPTH_BIT||region->srcSubresource.aspectMask==VK_IMAGE_ASPECT_STENCIL_BIT);
 ++fork_copies;}
'''
        cpp+=extract.block(text,'bool Gen5PendingDepthEpochCurrent(')+'\n'
        cpp+=extract.block(text,'struct Gen5PendingDepthFork {')+';\n'
        cpp+=extract.block(text,'bool RecordGen5PendingDepthFork(')+'\n'
        cpp+=extract.block(text,'void DropGen5PendingColorsLocked(')+'\n'
        cpp+=extract.block(text,'Gen5RetainedImageKey MakeGen5QueuedDepthKey(')+'\n'
        cpp+=extract.block(text,'Gen5DeferOutputResult TryQueueGen5PendingOutputs(')+'\n'
        return cpp+r'''
std::vector<std::shared_ptr<Gen5QueuedOutputSource>>held_sources;
std::thread observer;std::atomic<bool>observer_started{};
Gen5DeferOutputResult gate_result=Gen5DeferOutputResult::Protected;
bool validate_every(void*,const Gen5ProtectedOutputTicket&){return true;}
Gen5DeferOutputResult gate(void*,std::span<const Gen5QueuedOutputRequest>requests,std::span<Gen5ProtectedOutputTicket>tickets){
 assert(!native_submits&&requests.size()==11&&tickets.size()==11);++commits;
 for(size_t i=0;i<requests.size();++i){const auto&r=requests[i];assert(r.producer&&r.plan&&r.source);
  assert(r.plan->Geometry().guest_bytes==r.producer.Range().bytes&&r.source->LinearBytes()==r.plan->Geometry().linear_bytes);
  if(gate_result==Gen5DeferOutputResult::Protected||i==0){const auto&a=r.producer.Range();
   tickets[i]={reinterpret_cast<const void*>(uintptr_t(99+i)),i+1,a.address,a.bytes,7};}
 }
 if(gate_result!=Gen5DeferOutputResult::Fallback){for(auto&r:requests)held_sources.push_back(r.source);}
 if(gate_result==Gen5DeferOutputResult::Protected&&native_result==VK_SUCCESS){
  auto source=held_sources.front();observer=std::thread([source]{observer_started=true;
   assert(source->ConsumeAfterRetirement(nullptr,[](void*,auto bytes)noexcept{
    for(auto value:bytes)assert(value==0x39);return true;}));observer_done=true;});
  auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
  while(!observer_started){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
 }
 gates_returned=true;return gate_result;
}
void initialize(Presenter&p,Gen5PrivateOutputMappings&maps){
 p.queued_output_flow=p.protected_output=true;p.joint_publication_diagnostic=p.pending_retile_diagnostic=false;
 g_driver_dispatch.vkDestroyImageView=vkDestroyImageView;g_driver_dispatch.vkDestroyImage=vkDestroyImage;g_driver_dispatch.vkFreeMemory=vkFreeMemory;
 commit_hook=gate;validate_hook=validate_every;assert(maps.AddNewPrivate(0x10000,0x100000,7,4096));
 auto&g=g_pending_colors;g={};g.active=g.dirty=true;g.device=p.device;g.width=g.height=128;g.mask=255;g.depth=true;
 const auto creation=[&](Gen5PendingColor&c,VkFormat format,VkImageUsageFlags usage,unsigned aspect){
  auto&created=c.sampled_creation;created.admitted=true;created.generation=p.graphics_pipeline_device_generation;
  created.image={VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,nullptr,0,VK_IMAGE_TYPE_2D,format,{128,128,1},1,1,
   VK_SAMPLE_COUNT_1_BIT,VK_IMAGE_TILING_OPTIMAL,usage,VK_SHARING_MODE_EXCLUSIVE,0,nullptr,VK_IMAGE_LAYOUT_UNDEFINED};
  created.view={VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,nullptr,0,c.image,VK_IMAGE_VIEW_TYPE_2D,format,
   {VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY},
   {aspect,0,1,0,1}};
 };
 for(unsigned i=0;i<8;++i){auto&c=g.slots[i];c.address=0x10000+i*65536;c.image=H<VkImage>(100+i);
  c.memory=H<VkDeviceMemory>(100+i);c.view=H<VkImageView>(100+i);c.allocation_bytes=c.guest_size=c.linear_size=65536;
  c.tile=27;c.element_bytes=4;g_pending_color_producers[i]=maps.CaptureProducer(c.address,c.guest_size,7,4096);
  creation(c,VK_FORMAT_R8G8B8A8_UNORM,VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_SAMPLED_BIT|
   VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT,VK_IMAGE_ASPECT_COLOR_BIT);
 }
 auto&d=g.depth_image;d.image=H<VkImage>(140);d.memory=H<VkDeviceMemory>(140);d.view=H<VkImageView>(140);d.allocation_bytes=131072;
 g.depth_aspect=VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT;g.depth_addresses={0x90000,0xa0000};
 g.depth_tiles={24,24};g.depth_bytes={4,1};g.depth_guest_sizes={65536,65536};g.depth_linear_sizes={65536,16384};
 g.depth_publish={true,true};g.htile_address=0xb0000;g.htile_bytes=32768;g.htile_word=0xfffff3ff;
 for(unsigned i=0;i<3;++i)g_pending_depth_producers[i]=maps.CaptureProducer(i<2?g.depth_addresses[i]:g.htile_address,
  i<2?g.depth_guest_sizes[i]:g.htile_bytes,7,4096);
 creation(d,VK_FORMAT_D32_SFLOAT_S8_UINT,VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT|
  VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT,g.depth_aspect);
 g_pending_colors_active=true;next_id=19;commits=native_submits=downloads=preparations=0;
 observer_done=observer_started=false;gates_returned=false;expected_owners=2;
}
'''

    def test_actual_whole_producer_all_outputs_early_cpu_observer_and_refusal_error_tails(self):
        self.execute(self.fixture()+r'''
int main(){for(bool prefix:{false,true})for(unsigned scenario=0;scenario<5;++scenario){
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);
 gate_result=scenario==1?Gen5DeferOutputResult::Fallback:scenario==2?Gen5DeferOutputResult::Fatal:Gen5DeferOutputResult::Protected;
 native_result=scenario==3?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;early_observer=prefix&&scenario==0;
 enqueue(p,200);if(prefix)accept(p);enqueue(p,201);
 if(scenario==4)g_pending_color_producers[7]={};
 auto result=TryQueueGen5PendingOutputs(p,read,write,nullptr);
 if(observer.joinable())observer.join();
 if(scenario==0){
  if(result!=Gen5DeferOutputResult::Protected||commits!=1||native_submits!=1||downloads!=1||!observer_done)
   std::fprintf(stderr,"whole-flow prefix=%u result=%u commits=%u submits=%u downloads=%u done=%u prep=%u color-refused=%llu depth-refused=%llu budget-refused=%llu\n",
    unsigned(prefix),unsigned(result),commits,native_submits,downloads,unsigned(bool(observer_done)),preparations,
    (unsigned long long)p.queued_output_stats.color_receipt_refusals,
    (unsigned long long)p.queued_output_stats.depth_receipt_refusals,(unsigned long long)p.queued_output_stats.budget_refusals);
  assert(result==Gen5DeferOutputResult::Protected&&commits==1&&native_submits==1&&downloads==1&&observer_done);
  assert(preparations==10&&!g_pending_colors.active&&!g_pending_colors_active&&g_queued_native_work_active);
  assert(p.queued_draw_count==2&&owners==2&&p.queued_output_stats.groups==1&&p.queued_output_stats.colors==8&&p.queued_output_stats.depth_groups==1);
  assert(RetireQueuedGen5BeforeBoundary(p)&&!p.queued_draw_count&&!owners&&!g_queued_native_work_active);
 }else if(scenario==1||scenario==4){
  assert(result==Gen5DeferOutputResult::Fallback&&!native_submits&&commits==unsigned(scenario==1));
  assert(p.deferred_draws.size()==2&&p.early_draw_submission.AcceptedPrefix()==unsigned(prefix));
  assert(!p.queued_draw_count&&owners==2&&g_pending_colors.slots[0].image&&!downloads);
  assert(DrainGen5DeferredDraws(p)==VK_SUCCESS&&!owners);
 }else{
  assert(result==Gen5DeferOutputResult::Fatal&&p.permanently_failed&&!downloads);
  assert(commits==1&&native_submits==unsigned(scenario==3));
  assert(!p.queued_draw_count&&!owners&&g_pending_colors.slots[0].image);
 }
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();assert(source->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();
 assert(!owners&&!inflight);g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
 submitted_order.clear();drain_results.clear();drain_index=0;
 }
}
''')

    def test_empty_current_tail_still_records_pipeline_event_after_queued_work(self):
        text=cohort.SOURCE.read_text()
        cpp=self.fixture()
        cpp+=extract.block(text,'VkResult SubmitGen5DeferredDrawPrefix(')+'\n'
        cpp+=extract.block(text,'VkResult SubmitGen5DeferredDraw(')+'\n'
        cpp+=extract.block(text,'bool RetireVulkanGen5PipelineEventLocked(')+'\n'
        cpp+=extract.block(text,'bool OrderVulkanGen5PipelineEventLocked(')+'\n'
        self.execute(cpp+r'''
int main(){Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);
 enqueue(p,200);enqueue(p,201);gate_result=Gen5DeferOutputResult::Protected;
 native_result=VK_SUCCESS;early_observer=false;
 assert(TryQueueGen5PendingOutputs(p,read,write,nullptr)==Gen5DeferOutputResult::Protected);
 observer.join();assert(p.deferred_draws.empty()&&p.queued_draw_count==2&&g_queued_native_work_active);
 assert(OrderVulkanGen5PipelineEventLocked(p)&&p.deferred_draws.size()==1);
 assert(p.deferred_draws.back().pipeline_event_barrier&&p.queued_draw_count==2);
 assert(OrderVulkanGen5PipelineEventLocked(p)&&p.deferred_draws.size()==1);
 assert(RetireVulkanGen5PipelineEventLocked(p)&&!p.queued_draw_count&&p.deferred_draws.empty()&&!owners&&!inflight);
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();assert(source->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!owners&&!inflight);
}
''')

    def test_actual_depth_lookup_inherits_all_tickets_and_refuses_every_cpu_alias(self):
        text=cohort.SOURCE.read_text()
        body=extract.block(text,'if (!adopt_depth && defer_depth && presenter.queued_output_flow && !presenter.depth_upload_diagnostic) {')
        cpp=self.fixture()+'\n#include "'+(BASE/'agc_htile_uniform.h').as_posix()+'"\n'
        cpp=cpp.replace('queue_family{};bool pending_image_pool_diagnostic{};',
            'queue_family{};bool depth_upload_diagnostic{},pending_image_pool_diagnostic{};')
        cpp+=r'''
unsigned inheritance_calls{},check_calls{},depth_case{};
bool checked_depth(void*,const Gen5ProtectedOutputTicket&t){++check_calls;return depth_case!=7||t.address!=0xb0000;}
bool inherit_depth(void*opaque,const Gen5ProtectedOutputTicket&t,Gen5PrivateOutputMappings::ProducerReceipt&out){
 ++inheritance_calls;if(depth_case==8&&inheritance_calls==2)return false;
 out=static_cast<Gen5PrivateOutputMappings*>(opaque)->CaptureProtectedProducer(t,4096);return bool(out);}
void next_depth(Presenter&presenter,Gen5PrivateOutputMappings&maps,const Gen5PendingColors&prior){
 inherit_hook=inherit_depth;
 bool adopt_depth=false,defer_depth=true,depth_clear_overwrite=false;auto submitted_read_bytes=read;auto submitted_write_bytes=write;
 void*submitted_memory_context=&maps;
 auto render_width=prior.width,render_height=prior.height;if(depth_case==9)++render_width;
 struct {VkFormat format;unsigned aspect_mask;}depth_target{prior.depth_image.sampled_creation.image.format,prior.depth_aspect};
 auto depth_addresses=prior.depth_addresses;auto depth_bytes=prior.depth_bytes;auto depth_tiles=prior.depth_tiles;
 auto copied_depth_guest_sizes=prior.depth_guest_sizes;std::array<size_t,2>depth_linear_sizes{};
 struct {uint64_t htile_address,stencil_address;}depth_attachment{prior.htile_address,depth_addresses[1]};
 struct Buffer{uint64_t guest_address;size_t byte_count;};struct Address{uint64_t binding_base;};
 struct Image{uint64_t guest_address;};struct Program{std::vector<Buffer>buffers;std::vector<Address>addresses;std::vector<Image>images;};
 Program vertex_program,pixel_program;
 struct {struct {std::array<uint32_t,10>words{};}depth_registers;
  struct {std::array<Image,8>slots{};}color_targets;bool indexed{};uint64_t index_address{};unsigned vertex_count=3,index_size=4;}draw;
 // The native program's color slot stores address; model that field explicitly.
 unsigned color_count=1,color_mask{};struct Range{uint64_t address;size_t bytes;};
 struct Color{size_t guest_size=4096;bool depth_sample_pin{};};std::array<Color,8>color_images;
 std::vector<Range>color_memory;std::vector<Color>images;
 if(depth_case==1){color_mask=1;draw.color_targets.slots[0].guest_address=depth_addresses[0];}
 if(depth_case==2)color_memory.push_back({depth_addresses[1],4096});
 if(depth_case==3)vertex_program.buffers.push_back({depth_addresses[0],4096});
 if(depth_case==4)pixel_program.addresses.push_back({depth_attachment.htile_address});
 if(depth_case==5){pixel_program.images.push_back({depth_addresses[0]});images.push_back({4096});}
 if(depth_case==6){draw.indexed=true;draw.index_address=depth_addresses[0];}
 Gen5QueuedGraphicsImageCache::Pin depth_copy_source;
 std::array<Gen5PrivateOutputMappings::ProducerReceipt,3>new_depth_producers;
'''


        body=body.replace('draw.color_targets.slots[slot].address','draw.color_targets.slots[slot].guest_address')
        cpp+=body+r'''
 if(depth_case==0){assert(depth_copy_source&&inheritance_calls==3&&check_calls==3);
  for(auto&r:new_depth_producers)assert(r&&r.InitialGpuTicket());
  assert(depth_linear_sizes==prior.depth_linear_sizes);
 }else {assert(!depth_copy_source);for(auto&r:new_depth_producers)assert(!r);
  if(depth_case<=6)assert(!inheritance_calls&&!check_calls);}
}
int main(){for(depth_case=0;depth_case<10;++depth_case){
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);auto prior=g_pending_colors;
 enqueue(p,200);enqueue(p,201);gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=false;
 assert(TryQueueGen5PendingOutputs(p,read,write,nullptr)==Gen5DeferOutputResult::Protected);observer.join();
 inheritance_calls=check_calls=0;validate_hook=checked_depth;next_depth(p,maps,prior);
 assert(downloads==1); // Only the explicit early COLOR observer, no depth CPU materialization.
 assert(RetireQueuedGen5BeforeBoundary(p));
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();assert(source->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!owners&&!inflight);
 g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
}}
'''
        self.execute(cpp)

    def test_saved_bi_combat_960_hdr_creation_replays_through_actual_producer(self):


        cpp=self.fixture().replace('maps.AddNewPrivate(0x10000,0x100000,7,4096)',
            'maps.AddNewPrivate(0x10000,0x1000000,7,4096)').replace(
            'requests.size()==11&&tickets.size()==11','requests.size()==1&&tickets.size()==1')
        self.execute(cpp+r'''
int main(){Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);auto&g=g_pending_colors;
 g.width=960;g.height=540;g.mask=1;g.depth=false;
 auto&c=g.slots[0];c.tile=27;c.element_bytes=4;c.linear_size=2073600;c.guest_size=2621440;c.allocation_bytes=2621440;
 c.sampled_creation.image.format=VkFormat(122);c.sampled_creation.image.extent={960,540,1};
 c.sampled_creation.view.format=VkFormat(122);g_pending_color_producers[0]=maps.CaptureProducer(c.address,c.guest_size,7,4096);
 gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=false;
 // Inconsistent empty-tail ownership must STILL refuse before evaluating CI.
 p.deferred_draw_bytes=1;
 assert(TryQueueGen5PendingOutputs(p,read,write,nullptr)==Gen5DeferOutputResult::Fallback&&!commits);p.deferred_draw_bytes=0;
 enqueue(p,200);enqueue(p,201);
 auto result=TryQueueGen5PendingOutputs(p,read,write,nullptr);if(observer.joinable())observer.join();
 if(result!=Gen5DeferOutputResult::Protected)std::fprintf(stderr,"live-HDR result=%u creation=%llu budget=%llu receipt=%llu\n",
  unsigned(result),(unsigned long long)p.queued_output_stats.creation_refusals,
  (unsigned long long)p.queued_output_stats.budget_refusals,(unsigned long long)p.queued_output_stats.color_receipt_refusals);
 assert(result==Gen5DeferOutputResult::Protected&&commits==1&&downloads==1);
 assert(RetireQueuedGen5BeforeBoundary(p));
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();assert(source->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();DropGen5PendingColorsLocked(p);expected_producer.reset();
 assert(!owners&&!inflight);
}
''')

    def test_standalone_publication_has_real_native_retirement_one_credit_and_no_fake_draw(self):
        cpp=self.fixture().replace(
            'void RecordDriverQueueSubmit(uint64_t logical,size_t buffers,bool){assert(logical>=1&&buffers);}',
            'unsigned standalone_records{};void RecordDriverQueueSubmit(uint64_t logical,size_t buffers,bool){assert(!logical&&buffers==1);++standalone_records;}')
        self.execute(cpp+r'''
int main(){for(unsigned scenario=0;scenario<5;++scenario){Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);
 expected_owners=0;standalone_records=0;
 gate_result=scenario==1?Gen5DeferOutputResult::Fallback:scenario==2?Gen5DeferOutputResult::Fatal:Gen5DeferOutputResult::Protected;
 native_result=scenario==3?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;early_observer=scenario==0;
 if(scenario==4)g_pending_color_producers[7]={};
 auto result=TryQueueGen5PendingOutputs(p,read,write,nullptr);if(observer.joinable())observer.join();
 assert(!owners&&p.deferred_draws.empty()&&!p.deferred_draw_submits&&!p.early_draw_submission.AcceptedPrefix());
 if(scenario==0){assert(result==Gen5DeferOutputResult::Protected&&commits==1&&native_submits==1&&downloads==1);
  assert(observer_done&&standalone_records==1&&p.queued_draw_count==1&&g_queued_native_work_active);
  assert(!Gen5QueuedDrawCreditFits(p,Gen5DeferredDrawLimit,0));
  assert(RetireQueuedGen5BeforeBoundary(p)&&!p.queued_draw_count&&!g_queued_native_work_active);
 }else if(scenario==1||scenario==4){assert(result==Gen5DeferOutputResult::Fallback&&!native_submits&&!downloads&&!p.queued_draw_count);
  assert(commits==unsigned(scenario==1)&&!p.permanently_failed&&g_pending_colors.active);
 }else{assert(result==Gen5DeferOutputResult::Fatal&&p.permanently_failed&&!downloads&&!p.queued_draw_count);
  assert(native_submits==unsigned(scenario==3)&&!standalone_records);}
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();assert(source->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!inflight);
 g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
}}
''')

    def test_tiny_transfer_only_color_keeps_canonical_ownership_without_sampled_cache_publication(self):
        cpp=self.fixture().replace('requests.size()==11&&tickets.size()==11','requests.size()==1&&tickets.size()==1')
        self.execute(cpp+r'''
int main(){Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);auto&g=g_pending_colors;
 g.width=g.height=1;g.mask=1;g.depth=false;auto&c=g.slots[0];c.linear_size=4;
 c.sampled_creation.image.extent={1,1,1};c.sampled_creation.image.usage&=~VK_IMAGE_USAGE_SAMPLED_BIT;
 Gen5PublishedSampledReceipt receipt;receipt.enabled=receipt.final_release=receipt.native_color=receipt.exclusive_owner=true;
 receipt.sampled_creation_admitted=true;receipt.device=receipt.producer_device=p.device;
 receipt.device_generation=receipt.producer_generation=p.graphics_pipeline_device_generation;
 receipt.image=c.image;receipt.memory=c.memory;receipt.identity_view=c.view;receipt.allocation_bytes=c.allocation_bytes;
 receipt.retired_layout=VK_IMAGE_LAYOUT_GENERAL;Gen5RetainedImageKey key;bool sampleable=true;
 assert(Gen5QueuedColorCreationCompatible(receipt,{c.address,1,1,c.tile,c.element_bytes,c.sampled_creation.image.format,
  c.guest_size,c.linear_size},c.sampled_creation.image,c.sampled_creation.view,key,sampleable)&&!sampleable);
 enqueue(p,200);enqueue(p,201);gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=false;
 assert(TryQueueGen5PendingOutputs(p,read,write,nullptr)==Gen5DeferOutputResult::Protected);observer.join();
 assert(p.queued_output_stats.publication_only_colors==1&&p.queued_output_stats.groups==1&&downloads==1);
 assert(!p.queued_sampled_images.Find(key,p.graphics_pipeline_device_generation,[](auto){return true;}));
 assert(RetireQueuedGen5BeforeBoundary(p));
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();assert(source->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();DropGen5PendingColorsLocked(p);expected_producer.reset();
 assert(!owners&&!inflight);
}
''')

    def test_full_960_hdr_depth_stencil_and_htile_use_actual_native_footprints(self):
        generated=[];fixture=WholeQueuedFlow();fixture.execute=generated.append
        fixture.test_saved_bi_combat_960_hdr_creation_replays_through_actual_producer()
        cpp=generated[0].replace('requests.size()==1&&tickets.size()==1','requests.size()==4&&tickets.size()==4')
        cpp=cpp.replace('g.mask=1;g.depth=false;','g.mask=1;g.depth=true;')
        at='gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=false;'
        setup=r'''
 g.depth_image.sampled_creation.image.extent={960,540,1};g.depth_image.allocation_bytes=5242880;
 g.depth_addresses={0x800000,0xc00000};g.htile_address=0xe00000;g.htile_bytes=65536;
 for(unsigned i=0;i<2;++i){g.depth_guest_sizes[i]=Gen5GuestImageStorageBytes(960,540,g.depth_tiles[i],g.depth_bytes[i]);
  g.depth_linear_sizes[i]=size_t(960)*540*g.depth_bytes[i];
  g_pending_depth_producers[i]=maps.CaptureProducer(g.depth_addresses[i],g.depth_guest_sizes[i],7,4096);}
 g_pending_depth_producers[2]=maps.CaptureProducer(g.htile_address,g.htile_bytes,7,4096);
'''

        pos=cpp.rindex(at);cpp=cpp[:pos]+setup+cpp[pos:]
        cpp=cpp.replace('unsigned(result),(unsigned long long)p.queued_output_stats.creation_refusals,',
            'unsigned(result),(unsigned long long)p.queued_output_stats.creation_refusals,')
        self.execute(cpp)


if __name__=='__main__':unittest.main()

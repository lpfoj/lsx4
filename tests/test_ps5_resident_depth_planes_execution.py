"""Distinct per-aspect GPU authority and verbatim renderer routing, not FPS proof."""
import unittest
from tests import test_ps5_queued_image_cache_execution as images
from tests import test_ps5_queued_output_execution as queued
from tests import test_ps5_queued_depth_clear_execution as clear
from tests import test_ps5_queued_depth_sample_execution as sampled
from tests import test_exact_snapshot_retry_execution as extract

BASE=queued.BASE


class ResidentDepthPlanes(unittest.TestCase):
    execute=images.QueuedImages.execute

    def fixture(self):
        cpp=images.QueuedImages().fixture()
        cpp=cpp.replace('using Retired=Gen5ProtectedSampledCache<unsigned,',
            'using Key=std::array<uint64_t,18>;using Retired=Gen5ProtectedSampledCache<Key,')
        cpp=cpp.replace('using Cache=Gen5QueuedImageCache<unsigned,','using Cache=Gen5QueuedImageCache<Key,')
        return cpp+queued.include('gen5_resident_depth_planes.h')+r'''
using Planes=Gen5ResidentDepthPlanes<Cache>;
Key key{0x4450544851554555,960,540,VK_FORMAT_D32_SFLOAT_S8_UINT,6,
 0x100000,24,4,2621440,2073600,0x500000,24,1,786432,518400,0x800000,65536,0xfffff3ff};
std::array<Gen5ProtectedOutputTicket,3>tickets{{
 {H<const void*>(44),9,0x100000,2621440,7},
 {H<const void*>(45),10,0x500000,786432,7},
 {H<const void*>(46),11,0x800000,65536,7}}};
'''

    def test_actual_immutable_owner_preserves_stencil_when_metadata_or_depth_is_cpu_observed(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache composite;Planes planes;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 auto owner=composite.Reserve(retired,key,17,1024,Deleter{s},p,false);assert(owner);
 Resource resource{77};owner->TransferCommitted(resource,tickets);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 composite.PublishAccepted(owner);planes.Publish(owner,17);
 unsigned released=4;auto validate=[&](const auto&t){return !(released&(t.version==9?1: t.version==10?2:4));};
 // ORIGINAL composite route still requires ALL THREE tickets and refuses.
 assert(!composite.Find(key,17,validate));
 auto stencil=planes.FindPlane(key,1,17,validate);assert(stencil&&stencil->ResourceValue().image==77);
 assert(planes.FindSampledPlane(17,[](auto&,auto&){return 1u;},validate));
 assert(!planes.FindSampledPlane(17,[](auto&,auto&){return 2u;},validate));
 assert(!planes.FindExpandedMetadata(key,17,validate)&&!s->waits&&!images_destroyed);
 released=1;assert(!planes.FindPlane(key,0,17,validate));
 assert(planes.FindPlane(key,1,17,validate)&&planes.FindExpandedMetadata(key,17,validate));
 planes.Prune(validate);assert(planes.FindPlane(key,1,17,validate));
 for(unsigned field:{1,2,3,4,10,11,12,13,14}){
  auto wrong=key;++wrong[field];assert(!planes.FindPlane(wrong,1,17,validate));}
 auto wrong=key;++wrong[17];assert(!planes.FindExpandedMetadata(wrong,17,validate));
 assert(!planes.FindPlane(key,1,18,validate));assert(!planes.FindPlane(key,2,17,validate));
 // Shared ORIGINAL allocation credit is retained even after lookup eviction.
 composite.ClearLookup();owner.reset();assert(!s->waits&&!images_destroyed);
 planes.Clear();assert(!images_destroyed);stencil.reset();assert(images_destroyed==1&&s->waits==1);
 p.native.reset();s->dead=true;
}
''')

    def test_failed_or_rejected_native_producer_never_grants_plane_authority(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->submit=VK_ERROR_OUT_OF_HOST_MEMORY;
 std::mutex queue;Retired retired;Cache composite;Planes planes;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 auto owner=composite.Reserve(retired,key,17,1024,Deleter{s},p,false);Resource r{77};owner->TransferCommitted(r,tickets);
 assert(p.native->Submit(p.resolution,commands)==VK_ERROR_OUT_OF_HOST_MEMORY);
 planes.Publish(owner,17);assert(!planes.FindPlane(key,1,17,[](auto){return true;}));
 owner.reset();assert(images_destroyed==1);p.native.reset();s->dead=true;
}
''')

    def test_verbatim_renderer_mixed_gpu_plane_and_clear_omit_all_old_plane_cpu_reads(self):


        generated=[];old=clear.QueuedDepthClear();old.execute=generated.append
        old.test_actual_renderer_selection_never_reads_old_planes_or_admits_an_observer_alias()
        cpp=generated[0]
        body=extract.block((BASE/'vulkan_presenter.cpp').read_text(),
            'if (!adopt_depth && !depth_copy_source && presenter.resident_depth_planes &&')
        original=extract.block(cpp,'const auto try_depth_clear_overwrite = [&]() -> bool {')
        before,tail=cpp.split(original,1)

        cpp=before.replace('for(scenario=0;scenario<27;++scenario)',
            'for(scenario=0;scenario<32;++scenario)')
        cpp=cpp.replace('struct {bool queued_depth_clear=true,queued_output_flow=true,render_capture{},depth_upload_diagnostic{};',
            'struct {bool queued_depth_clear=true,queued_output_flow=true,resident_depth_planes=true,render_capture{},depth_upload_diagnostic{};unsigned graphics_pipeline_device_generation=17;PlaneCache resident_depth;')


        cpp+=r'''
 if(scenario==1)presenter.resident_depth_planes=false;
 if(scenario==2)presenter.resident_depth_planes=false;
 if(scenario==13){} // metadata describes depth unchanged, stencil clear
 bool depth_copy_source=false,resident_depth_metadata=false,depth_clear_overwrite=false;
 std::array<std::shared_ptr<PlaneOwner>,2>depth_plane_sources;
 struct {VkFormat format=VK_FORMAT_D32_SFLOAT_S8_UINT;unsigned aspect_mask=6;}depth_target;
 auto key=MakeGen5QueuedDepthKey(960,540,depth_target.format,6,depth_addresses,depth_tiles,depth_bytes,
  std::array<size_t,2>{2621440,786432},std::array<size_t,2>{2073600,518400},a.htile_address,65536,0xfffff3ff);
 if(scenario!=28)presenter.resident_depth.owner=std::make_shared<PlaneOwner>(key);
 if(scenario==27)presenter.resident_depth.owner->expanded=true;
 if(scenario==29)presenter.resident_depth.owner->stale=true;
 if(scenario==30)presenter.resident_depth.owner->resource.retired_layout=VK_IMAGE_LAYOUT_UNDEFINED;
 if(scenario==31)presenter.resident_depth.owner->resource.creation_usage=0;
'''+body+r'''
 bool disabled=scenario==1||scenario==2||scenario==3||scenario==4||scenario==5||scenario==6||scenario==7||scenario==8;
 bool alias=scenario>=14&&scenario<=17||scenario>=19&&scenario<=23;
 if(disabled||alias||scenario==9){assert(!reads&&!captures&&!plane_reads);continue;}
 if(scenario==11||scenario==12)continue; // original metadata failure/unknown encoding
 const auto snapshot=[&]()->bool{
 size_t staging_size=32;std::array<size_t,2>depth_offsets{};
 void*attachment_pool=nullptr;void*memory_context=nullptr;
 auto read_bytes=[](void*,uint64_t,void*,size_t){assert(false);return false;};
 auto cleanup=[](){};auto reject=[](const char*){return false;};
 struct Snap {std::vector<uint8_t> data;
  bool Read(void*,size_t n,const std::function<bool(void*,size_t)>&read){data.resize(n);return read(data.data(),n);}};
 std::array<Snap,2>depth_guest_snapshots;
'''+extract.block((BASE/'vulkan_presenter.cpp').read_text(),
            'for (unsigned plane=0;!adopt_depth&&plane<2;++plane) {')+r'''
 return true;};assert(snapshot());
 if(scenario==25){assert(depth_clear_planes[0]&&depth_plane_sources[1]&&!plane_reads&&reads==1);}
 if(scenario==27){assert(!reads&&!plane_reads&&depth_plane_sources[0]&&depth_plane_sources[1]);}
 if(scenario==28||scenario==29||scenario==30||scenario==31){assert(!depth_plane_sources[0]&&!depth_plane_sources[1]);}
 for(unsigned plane=0;plane<2;++plane)if(depth_plane_sources[plane])assert(new_depth_producers[plane].InitialGpuTicket());
}}
'''
        seams=r'''
#include <vulkan/vulkan.h>
using Key=std::array<uint64_t,18>;
struct PlaneOwner{Key key;bool expanded{},stale{};
 struct {VkImage image=reinterpret_cast<VkImage>(77);VkImageLayout retired_layout=VK_IMAGE_LAYOUT_GENERAL;
  unsigned creation_usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT;}resource;
 explicit PlaneOwner(Key k):key(k){}const auto&ResourceValue(){return resource;}};
struct PlaneCache{std::shared_ptr<PlaneOwner>owner;
 template<class V>auto FindExpandedMetadata(const Key&,unsigned,V){return owner&&owner->expanded?owner:nullptr;}
 template<class V>auto FindPlane(const Key&,unsigned,unsigned,V){return owner&&!owner->stale?owner:nullptr;}
 static const Gen5ProtectedOutputTicket*Ticket(const std::shared_ptr<PlaneOwner>&p,const Key&k,unsigned plane){
  static Gen5ProtectedOutputTicket t;t={reinterpret_cast<const void*>(44),9,k[plane==0?5:plane==1?10:15],k[plane==0?8:plane==1?13:16],7};return &t;}
};
bool validate(void*,const Gen5ProtectedOutputTicket&){return true;}
auto ResolveVulkanGen5CheckProtectedOutput(int){return &validate;}
bool inherit(void*,const Gen5ProtectedOutputTicket&t,Gen5PrivateOutputMappings::ProducerReceipt&out){
 out=mappings.CaptureProtectedProducer(t,4096);return bool(out);}
auto ResolveVulkanGen5InheritPrivateProducer(int,int){return &inherit;}
Key MakeGen5QueuedDepthKey(unsigned w,unsigned h,VkFormat f,unsigned aspects,const std::array<uint64_t,2>&a,
 const std::array<uint32_t,2>&t,const std::array<uint32_t,2>&b,const std::array<size_t,2>&g,
 const std::array<size_t,2>&l,uint64_t ht,size_t hb,uint32_t hw){return {0x4450544851554555,w,h,uint64_t(f),aspects,
 a[0],t[0],b[0],g[0],l[0],a[1],t[1],b[1],g[1],l[1],ht,hb,hw};}
'''
        cpp=cpp.replace('int main(){',seams+'\nint main(){',1)
        self.execute(cpp)

    def test_real_atomic_runtime_commit_replaces_unobserved_stencil_without_downloading_it(self):
        runtime=(BASE/'runtime_api.cpp').read_text()
        cpp=queued.QueuedOutput().runtime_fixture().replace('class GpuGuestMemoryContext{public:',
            'class GpuGuestMemoryContext{public:\n'+extract.block(runtime,'    static bool CaptureOverwriteProducer('),1)
        self.execute(cpp+r'''
int main(){Model model;start(model);GpuGuestMemoryContext context;
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 auto w1=std::make_shared<Waiter>(),w2=std::make_shared<Waiter>();
 auto p1=Q::Prepare(w1),p2=Q::Prepare(w2);auto producer1=p1.Producer();
 std::array<Gen5QueuedOutputRequest,2>first,next;
 std::array<Gen5ProtectedOutputTicket,2>tickets,replacements;
 std::array<std::shared_ptr<InactiveReadback>,2>old_rb,new_rb;
 std::array<uint8_t,4096>snapshot;
 for(unsigned plane=0;plane<2;++plane){
  assert(context.CapturePrivateProducer(&context,base+plane*4096,snapshot,first[plane].producer));
  first[plane].plan=next[plane].plan=plan;
  old_rb[plane]=std::make_shared<InactiveReadback>();new_rb[plane]=std::make_shared<InactiveReadback>();
  new_rb[plane]->data.fill(plane?0x77:0x55);
  first[plane].source=QSource::Create(p1.Producer(),old_rb[plane],std::make_shared<int>(plane));
  next[plane].source=QSource::Create(p2.Producer(),new_rb[plane],std::make_shared<int>(plane));
 }
 assert(context.CommitQueuedOutputs(&context,first,tickets)==Gen5DeferOutputResult::Protected);p1.Accept();
 w1->release=true;assert(g_ps5_gpu_outputs.ObserveVirtual(base,4096));
 assert(old_rb[0]->downloads==1&&!old_rb[1]->downloads&&w1->waits==1);
 // A clear of observed depth captures NO old content; stencil inherits its
 // still-live physical ticket without faulting on canonical memory.
 assert(context.CaptureOverwriteProducer(&context,base,4096,next[0].producer));
 assert(context.InheritPrivateProducer(&context,tickets[1],next[1].producer));
 assert(next[1].producer.InitialGpuTicket()&&!old_rb[1]->downloads);
 Gen5ProtectedCanonicalIo::bytes[200]=0xe3;Gen5ProtectedCanonicalIo::bytes[4096+200]=0xc2;
 assert(context.CommitQueuedOutputs(&context,next,replacements)==Gen5DeferOutputResult::Protected);
 assert(!old_rb[1]->downloads&&!w2->waits);p2.Accept();w2->release=true;
 assert(g_ps5_gpu_outputs.ObserveAll());
 assert(new_rb[0]->downloads==1&&new_rb[1]->downloads==1&&!old_rb[1]->downloads&&w2->waits==1);
 assert(Gen5ProtectedCanonicalIo::bytes[0]==0x55&&Gen5ProtectedCanonicalIo::bytes[4096]==0x77);
 assert(Gen5ProtectedCanonicalIo::bytes[200]==0xe3&&Gen5ProtectedCanonicalIo::bytes[4096+200]==0xc2);
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());g_ps5_output_mappings.ClearAfterQuiescence();
}
''')

    def test_actual_shader_input_consumer_requires_its_own_plane_not_cpu_observed_siblings(self):
        generated=[];fixture=sampled.DepthSample();fixture.execute=generated.append
        fixture.test_actual_renderer_selector_after_whole_depth_publication_checks_all_inputs_without_download()
        cpp=generated[0].replace('initialize(p,maps);const auto prior=',
            'initialize(p,maps);p.resident_depth_planes=true;const auto prior=',1)
        self.assertIn('p.resident_depth_planes=true',cpp)
        cpp=cpp.replace('accepted=input_case==0||input_case==19||input_case==20;',
            'accepted=input_case==0||input_case==15||input_case==16||input_case==19||input_case==20;',1)
        cpp=cpp.replace('assert(input_checks==3&&n.depth_sample_pin->Tickets().size()==3);',
            'assert(input_checks==(input_case==16?4u:3u)&&n.depth_sample_pin->Tickets().size()==3);',1)
        cpp=cpp.replace('p.queued_depth_images.ClearLookup();','p.queued_depth_images.ClearLookup();p.resident_depth.Clear();')
        self.execute(cpp)

    def test_verbatim_gpu_copy_records_only_requested_aspect_and_rejects_same_image(self):
        body=extract.block((BASE/'vulkan_presenter.cpp').read_text(),'if (depth_plane_sources[plane]) {')
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include <vulkan/vulkan.h>
#include <array>
#include <atomic>
#include <memory>
#include <cassert>
#include <type_traits>
template<class T>T H(unsigned n){if constexpr(std::is_pointer_v<T>)return reinterpret_cast<T>(uintptr_t(n));else return T(n);}
constexpr int ANDROID_LOG_INFO=4;template<class...T>void __android_log_print(T...){}
unsigned barriers{},copies{},last_aspect{};
void ImageBarrier(VkCommandBuffer,VkImage,VkImageLayout before,VkImageLayout after,unsigned src,unsigned dst,
 unsigned src_stage,unsigned dst_stage,unsigned levels,unsigned aspects){
 assert(before==VK_IMAGE_LAYOUT_GENERAL&&after==before&&src==VK_ACCESS_MEMORY_WRITE_BIT);
 assert(dst==VK_ACCESS_TRANSFER_READ_BIT&&src_stage==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT);
 assert(dst_stage==VK_PIPELINE_STAGE_TRANSFER_BIT&&levels==1&&aspects==6);++barriers;}
void vkCmdCopyImage(VkCommandBuffer,VkImage src,VkImageLayout sl,VkImage dst,VkImageLayout dl,unsigned n,const VkImageCopy*r){
 assert(barriers==copies+1&&src!=dst&&sl==VK_IMAGE_LAYOUT_GENERAL&&dl==VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL&&n==1);
 assert(r->srcSubresource.aspectMask==r->dstSubresource.aspectMask&&r->srcSubresource.layerCount==1);
 assert(!r->srcOffset.x&&!r->srcOffset.y&&!r->srcOffset.z&&r->extent.width==960&&r->extent.height==540&&r->extent.depth==1);
 last_aspect=r->srcSubresource.aspectMask;++copies;}
struct Owner{struct {VkImage image=H<VkImage>(77);}resource;const auto&ResourceValue(){return resource;}};
int main(){for(unsigned scenario=0;scenario<2;++scenario){barriers=copies=0;
 std::array<std::shared_ptr<Owner>,2>depth_plane_sources{};depth_plane_sources[1]=std::make_shared<Owner>();
 struct {VkImage image=H<VkImage>(88);unsigned aspect_mask=6;}depth_target;
 if(scenario)depth_target.image=H<VkImage>(77);
 VkCommandBuffer command_buffer=H<VkCommandBuffer>(1);unsigned render_width=960,render_height=540,cpu_uploads{},cleanups{};
 auto cleanup=[&]{++cleanups;};auto reject=[](const char*){return false;};
 const auto record=[&]()->bool{for(unsigned plane=0;plane<2;++plane){
'''+body+r'''
 ++cpu_uploads;
 }return true;};
 assert(record()==!bool(scenario));
 assert(cpu_uploads==1&&cleanups==scenario&&copies==1-scenario&&barriers==copies);
 if(!scenario)assert(last_aspect==VK_IMAGE_ASPECT_STENCIL_BIT);
}}
''')

    def test_actual_repack_keeps_clear_upload_separate_from_color_and_inside_allocation(self):
        body=extract.block((BASE/'vulkan_presenter.cpp').read_text(),
            'if (prepare_linear_uploads || omit_adopted_color_staging || compare_color_source) {')
        self.execute(r'''
#include <array>
#include <vector>
#include <cstddef>
#include <limits>
#include <cassert>
#include <cstdint>
struct Image{bool linear_upload_pin{},zero_upload_pin{};struct{bool buffer{};}linear_upload_buffer;
 size_t linear_size=1024,staging_offset{};};
int main(){for(unsigned scenario=0;scenario<4;++scenario){
 bool prepare_linear_uploads=true,omit_adopted_color_staging=false,compare_color_source=false;
 bool depth_clear_overwrite=false; // NEW resident path: obsolete aggregate bit is NOT authority.
 unsigned primary_slot=0,color_count=1,color_mask=1;
 auto has_color_copy_source=[](unsigned){return false;};
 std::vector<Image>images(2);images[0].linear_upload_pin=true;
 Image target;std::array<Image,8>color_images{};
 size_t staging_size=8192;std::array<size_t,2>depth_offsets{8192,8192},depth_linear_sizes{2048,512};
 std::array<unsigned,2>depth_bytes{4,1};std::array<bool,2>depth_clear_planes{true,false};
 std::array<std::vector<uint8_t>,2>depth_guest_snapshots;
 if(scenario==0)depth_guest_snapshots[1].resize(512); // partial clear + ORIGINAL stencil upload
 if(scenario==2)depth_clear_planes[1]=true; // both clear
 if(scenario==3){depth_clear_planes={};depth_guest_snapshots[1].resize(512);} // GPU depth + CPU stencil
'''+body+r'''
 assert(target.staging_offset>=images[1].staging_offset+images[1].linear_size);
 const auto color_end=target.staging_offset+target.linear_size;
 for(unsigned plane=0;plane<2;++plane){const bool upload=depth_clear_planes[plane]||!depth_guest_snapshots[plane].empty();
  if(!upload)continue;
  assert(depth_offsets[plane]>=color_end);
  assert(depth_offsets[plane]<=staging_size&&depth_linear_sizes[plane]<=staging_size-depth_offsets[plane]);
 }
 if((depth_clear_planes[0]||!depth_guest_snapshots[0].empty())&&
    (depth_clear_planes[1]||!depth_guest_snapshots[1].empty()))
  assert(depth_offsets[1]>=depth_offsets[0]+depth_linear_sizes[0]);
}}
''')


if __name__=='__main__':unittest.main()

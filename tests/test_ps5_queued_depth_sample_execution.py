"""Real queued depth owner and core Vulkan aspect-copy recording, not an FPS claim."""
import unittest
from pathlib import Path
from tests import test_ps5_pending_retile_wiring_execution as vulkan
from tests import test_ps5_queued_image_cache_execution as owners
from tests import test_ps5_queued_whole_flow_execution as whole
from tests import test_exact_snapshot_retry_execution as extract

ROOT = Path(__file__).resolve().parents[1]


class DepthSample(unittest.TestCase):
    execute = vulkan.PendingRetileWiring.execute

    def test_actual_renderer_selector_after_whole_depth_publication_checks_all_inputs_without_download(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=extract.block(source,'if (presenter.queued_depth_sample && !presenter.render_capture && !presenter.depth_upload_diagnostic &&')
        cpp=whole.WholeQueuedFlow().fixture()
        presenter=extract.block(cpp,'struct Presenter {')
        cpp=cpp.replace(presenter,presenter[:-1]+r'''
 bool depth_upload_diagnostic{};
 struct {bool selected{};bool Selects(uint64_t,uint64_t)const{return selected;}}gpu_validation_scope;
}''',1)
        header=ROOT/'src/executor/ps5_desktop/gen5_queued_depth_sample.h'
        cpp+='\n#include "'+header.as_posix()+'"\n'+r'''
unsigned input_case{},input_checks{};
bool validate_input(void*,const Gen5ProtectedOutputTicket&t){
 ++input_checks;
 return !(input_case>=14&&input_case<=16&&t.address==0x90000+(input_case-14)*0x10000);
}
void select_input(Presenter&presenter,const Gen5PendingColors&prior){
 auto submitted_read_bytes=read;void*submitted_memory_context=nullptr;
 struct {uint64_t vertex_shader_address=1,pixel_shader_address=2;}draw;
 struct Binding{unsigned type=9,depth=1;bool read=true,written{},atomic{},depth_compare{};
  uint64_t guest_address{};unsigned width{},height{},tile_mode{},descriptor_dword_count=4,format=22;
  std::array<unsigned,4>descriptor{};};
 struct Descriptor{unsigned kind{};std::vector<unsigned>resources;};
 struct {std::vector<Binding>images;std::vector<Descriptor>descriptors;}pixel_program;
 bool mutable_feedback_candidate{},adopt_depth{};
 AgcDepthAttachment depth_attachment;
 const unsigned render_width=prior.width,render_height=prior.height;
 struct Native{Gen5QueuedGraphicsImageCache::Pin depth_sample_pin;
  VkImageAspectFlags depth_sample_aspect{},aspect_mask=VK_IMAGE_ASPECT_COLOR_BIT;
  struct {bool active{};}sampled_mip_zero;
  unsigned element_bytes{};size_t guest_size{},linear_size{};VkFormat format=VK_FORMAT_R32_SFLOAT;};
 std::vector<Native>images(1);auto&n=images[0];Binding b;
 b.guest_address=prior.depth_addresses[0];b.width=prior.width;b.height=prior.height;b.tile_mode=prior.depth_tiles[0];
 n.element_bytes=prior.depth_bytes[0];n.guest_size=prior.depth_guest_sizes[0];n.linear_size=prior.depth_linear_sizes[0];
 presenter.queued_depth_sample=input_case!=1;presenter.render_capture=input_case==2;
 presenter.depth_upload_diagnostic=input_case==3;presenter.gpu_validation_scope.selected=input_case==4;
 if(input_case==5)b.type=10;if(input_case==6)b.depth=2;if(input_case==7)b.read=false;
 if(input_case==8)b.written=true;if(input_case==9)b.atomic=true;
 if(input_case==10)n.sampled_mip_zero.active=true;
 if(input_case==11)n.aspect_mask=VK_IMAGE_ASPECT_STENCIL_BIT;
 if(input_case==12)++b.width;if(input_case==13)++b.guest_address;
 if(input_case==17)n.format=VK_FORMAT_X8_D24_UNORM_PACK32;
 if(input_case==18)++presenter.graphics_pipeline_device_generation;
 if(input_case==19){n.aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT;n.format=VK_FORMAT_D32_SFLOAT;}
 if(input_case==20){b.guest_address=prior.depth_addresses[1];b.tile_mode=prior.depth_tiles[1];
  n.element_bytes=prior.depth_bytes[1];n.guest_size=prior.depth_guest_sizes[1];n.linear_size=prior.depth_linear_sizes[1];n.format=VK_FORMAT_R8_UINT;}
 pixel_program.images.push_back(b);input_checks=0;validate_hook=validate_input;
'''+body+r'''
 const bool accepted=input_case==0||input_case==19||input_case==20;
 if(bool(n.depth_sample_pin)!=accepted)std::fprintf(stderr,"input-case=%u expected=%u actual=%u aspect=%u checks=%u\n",input_case,unsigned(accepted),unsigned(bool(n.depth_sample_pin)),unsigned(n.depth_sample_aspect),input_checks);
 assert(bool(n.depth_sample_pin)==accepted);
 if(accepted){assert(input_checks==3&&n.depth_sample_pin->Tickets().size()==3);
  assert(n.depth_sample_aspect==(input_case==20?VK_IMAGE_ASPECT_STENCIL_BIT:VK_IMAGE_ASPECT_DEPTH_BIT));}
 else assert(!n.depth_sample_aspect); // no stale aspect from a refused owner
 assert(downloads==1); // Only the fixture's explicit COLOR observer, never a depth CPU download.
}
int main(){for(input_case=0;input_case<=20;++input_case){
 std::fprintf(stderr,"input-case=%u begin\n",input_case);std::fflush(stderr);
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);const auto prior=g_pending_colors;
 enqueue(p,200);enqueue(p,201);gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=false;
 assert(TryQueueGen5PendingOutputs(p,read,write,nullptr)==Gen5DeferOutputResult::Protected);observer.join();
 select_input(p,prior);
 // Case18 changes only the lookup generation. Restore the REAL producer
 // generation for normal retirement; this is not a simulated device teardown.
 if(input_case==18)--p.graphics_pipeline_device_generation;
 assert(RetireQueuedGen5BeforeBoundary(p));
 for(auto&weak:p.queued_independent_readbacks)if(auto s=weak.lock()){
  (void)s->FreezeForDeviceClose();assert(s->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!owners&&!inflight);
 g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
}}
'''
        self.execute(cpp)

    def test_exact_plane_interpretation_and_transfer_dependency(self):
        header = ROOT / 'src/executor/ps5_desktop/gen5_queued_depth_sample.h'
        self.execute('#define VK_NO_PROTOTYPES 1\n#define LSX4_PS5_DESKTOP_PATH 1\n#include "' +
                     header.as_posix() + '"\n' + r'''
#include <array>
#include <cassert>
#include <type_traits>
using namespace Lsx4::Ps5Desktop;
template<class T>T H(unsigned n){if constexpr(std::is_pointer_v<T>)return reinterpret_cast<T>(uintptr_t(n));else return T(n);}
int main(){
 std::array<uint64_t,24> key{0x4450544851554555ull,960,540,VK_FORMAT_D32_SFLOAT_S8_UINT,
  VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT,0x10000,24,4,2359296,2073600,
  0x400000,24,1,589824,518400,0x800000,65536,0xfffff3ff};
 const auto match=[&](auto k){return Gen5QueuedDepthSampleAspect(k,0x10000,960,540,24,4,
  2359296,2073600,VK_FORMAT_R32_SFLOAT);};
 assert(match(key)==VK_IMAGE_ASPECT_DEPTH_BIT);
 assert(Gen5QueuedDepthSampleAspect(key,0x10000,960,540,24,4,2359296,2073600,VK_FORMAT_D32_SFLOAT)==VK_IMAGE_ASPECT_DEPTH_BIT);
 for(unsigned field: {0u,1u,2u,3u,4u,5u,6u,7u,8u,9u}){
  auto bad=key;bad[field]=0;assert(!match(bad));}
 assert(!Gen5QueuedDepthSampleAspect(key,0x10000,960,540,24,4,2359296,2073600,VK_FORMAT_R8G8B8A8_UNORM));
 assert(Gen5QueuedDepthSampleAspect(key,0x400000,960,540,24,1,589824,518400,VK_FORMAT_R8_UINT)==VK_IMAGE_ASPECT_STENCIL_BIT);
 unsigned step=0;const auto command=H<VkCommandBuffer>(1);const auto source=H<VkImage>(2);const auto buffer=H<VkBuffer>(3);
 unsigned dependency_aspect=VK_IMAGE_ASPECT_DEPTH_BIT,read_aspect=VK_IMAGE_ASPECT_DEPTH_BIT;size_t expected_bytes=2073600;
 const auto image_barrier=[&](auto c,auto s,auto old,auto next,auto before,auto after,auto src,auto dst,auto layers,auto aspect){
  assert(step++==0&&c==command&&s==source&&old==VK_IMAGE_LAYOUT_GENERAL&&next==old);
  assert(before==VK_ACCESS_MEMORY_WRITE_BIT&&after==VK_ACCESS_TRANSFER_READ_BIT);
  assert(src==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT&&dst==VK_PIPELINE_STAGE_TRANSFER_BIT&&layers==1&&aspect==dependency_aspect);
 };
 const auto copy=[&](auto c,auto s,auto layout,auto b,auto n,const VkBufferImageCopy*r){
  assert(step++==1&&c==command&&s==source&&b==buffer&&layout==VK_IMAGE_LAYOUT_GENERAL&&n==1);
  assert(r->bufferOffset==256&&r->bufferRowLength==0&&r->bufferImageHeight==0&&r->imageSubresource.aspectMask==read_aspect);
  assert(r->imageExtent.width==960&&r->imageExtent.height==540&&r->imageExtent.depth==1&&r->imageSubresource.layerCount==1);
 };
 const auto barrier=[&](auto c,auto src,auto dst,auto flags,auto nm,const void*,auto nb,const VkBufferMemoryBarrier*b,auto ni,const void*){
  assert(step++==2&&c==command&&src==VK_PIPELINE_STAGE_TRANSFER_BIT&&dst==src&&!flags&&!nm&&nb==1&&!ni);
  assert(b->buffer==buffer&&b->offset==256&&b->size==expected_bytes);
  assert(b->srcAccessMask==VK_ACCESS_TRANSFER_WRITE_BIT&&b->dstAccessMask==VK_ACCESS_TRANSFER_READ_BIT);
  assert(b->srcQueueFamilyIndex==VK_QUEUE_FAMILY_IGNORED&&b->dstQueueFamilyIndex==VK_QUEUE_FAMILY_IGNORED);
 };
 assert(RecordGen5QueuedDepthSample(command,source,VK_IMAGE_ASPECT_DEPTH_BIT,buffer,256,2073600,960,540,image_barrier,copy,barrier));
 assert(step==3);step=0;
 for(unsigned requested:{VK_IMAGE_ASPECT_DEPTH_BIT,VK_IMAGE_ASPECT_STENCIL_BIT}){
  dependency_aspect=VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT;read_aspect=requested;
  expected_bytes=requested==VK_IMAGE_ASPECT_DEPTH_BIT?2073600:518400;step=0;
  assert(RecordGen5QueuedDepthSample(command,source,requested,buffer,256,expected_bytes,960,540,
   image_barrier,copy,barrier,dependency_aspect));assert(step==3);
 }
 step=0;
 assert(!RecordGen5QueuedDepthSample(command,source,VK_IMAGE_ASPECT_DEPTH_BIT,buffer,256,2073600,960,540,
  image_barrier,copy,barrier,VK_IMAGE_ASPECT_STENCIL_BIT));
 assert(!RecordGen5QueuedDepthSample(command,source,VK_IMAGE_ASPECT_DEPTH_BIT,buffer,256,2073600,960,540,
  image_barrier,copy,barrier,VK_IMAGE_ASPECT_COLOR_BIT));
 assert(!RecordGen5QueuedDepthSample(command,source,VK_IMAGE_ASPECT_COLOR_BIT,buffer,256,2073600,960,540,image_barrier,copy,barrier));
 assert(!RecordGen5QueuedDepthSample(command,source,VK_IMAGE_ASPECT_DEPTH_BIT,buffer,257,2073600,960,540,image_barrier,copy,barrier));
 assert(!step);
}
''')

    def test_matching_owner_checks_all_tickets_and_keeps_resource_through_retirement(self):
        self.execute(owners.QueuedImages().fixture() + r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache cache;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);
 auto owner=cache.Reserve(retired,7,17,4096,Deleter{s},p,false);assert(owner);Resource resource{77};
 std::array<Gen5ProtectedOutputTicket,3> tickets{ticket,ticket,ticket};
 for(unsigned i=0;i<3;++i){tickets[i].address+=i*4096;tickets[i].version=11+i;}
 owner->TransferCommitted(resource,tickets);cache.PublishAccepted(owner);
 assert(!cache.FindMatching(17,[](auto,const auto&){return true;},[](auto){return true;}));
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);cache.PublishAccepted(owner);
 unsigned checks=0;
 auto pin=cache.FindMatching(17,[](auto key,const auto&r){return key==7&&r.image==77;},
  [&](const auto&t){++checks;return t.version>=11&&t.version<=13;});
 assert(pin&&pin->KeyValue()==7&&checks==3&&!s->waits);
 assert(!cache.FindMatching(18,[](auto,const auto&){return true;},[](auto){return true;}));
 checks=0;assert(!cache.FindMatching(17,[](auto,const auto&){return true;},
  [&](const auto&t){++checks;return t.version!=13;}));assert(checks==3);
 assert(!cache.FindMatching(17,[](auto,const auto&){return false;},[](auto){assert(false);return true;}));
 cache.ClearLookup();owner.reset();assert(!images_destroyed&&!s->waits);
 pin.reset();assert(images_destroyed==1&&s->waits==1&&!s->live);p.native.reset();s->dead=true;
}
''')

    def test_renderer_source_is_gpu_only_and_exclusive_destination_is_not_borrowed(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertIn('if (native.depth_sample_pin) return true;',source)
        self.assertIn('if (images[index].depth_sample_pin) continue; // No CPU view exists',source)
        self.assertIn('if (!images[i].depth_sample_pin)',source)
        self.assertIn('owned.queued_sampled_pins.push_back(std::move(image.depth_sample_pin));',source)
        self.assertLess(source.index('std::move(image.depth_sample_pin)'),source.index('std::move(image.queued_pin)'))
        self.assertIn('add_bytes(image.depth_sample_pin->AllocationBytes());',source)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-queued-depth-sampled-scoped")',source)
        self.assertIn('if (image.shared_pin || image.protected_pin || image.queued_pin || image.direct_depth_binding)',source)
        self.assertNotIn('image.protected_pin || image.depth_sample_pin',source)


if __name__ == '__main__':
    unittest.main()

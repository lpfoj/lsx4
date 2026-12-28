"""Real accepted immutable owners and verbatim read-only attachment routing."""
import unittest
from tests import test_ps5_queued_image_cache_execution as images
from tests import test_exact_snapshot_retry_execution as extract

BASE = images.BASE


class ReadOnlyDepth(unittest.TestCase):
    execute = images.QueuedImages.execute

    def test_selected_keep_operations_are_read_only_even_with_nonzero_write_masks(self):
        self.execute(self.fixture()+r'''
int main(){Attachment a;a.stencil_test=true;a.front.write_mask=a.back.write_mask=255;
 Htile h;Resource r{77};
 assert(!Gen5CanBorrowReadOnlyDepth(true,true,false,false,false,a,h,r));
 assert(Gen5CanBorrowReadOnlyDepth(true,true,false,false,false,a,h,r,true));
 for(unsigned face=0;face<2;++face)for(unsigned operation=0;operation<3;++operation)
 for(unsigned op=1;op<8;++op){auto& f=face?a.back:a.front;
  auto& word=operation==0?f.fail:operation==1?f.pass:f.depth_fail;
  word=op;assert(!Gen5CanBorrowReadOnlyDepth(true,true,false,false,false,a,h,r,true));
  f.write_mask=0;assert(Gen5CanBorrowReadOnlyDepth(true,true,false,false,false,a,h,r,true));
  f.write_mask=255;word=0;
 }
 a.depth_write=true;assert(!Gen5CanBorrowReadOnlyDepth(true,true,false,false,false,a,h,r,true));a.depth_write=false;
 h.clear_stencil=true;assert(!Gen5CanBorrowReadOnlyDepth(true,true,false,false,false,a,h,r,true));h.clear_stencil=false;
 h.clear_depth=true;assert(!Gen5CanBorrowReadOnlyDepth(true,true,false,false,false,a,h,r,true));
}
''')

    def test_independent_planes_require_one_exact_immutable_allocation_and_no_clear(self):
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
'''+ '#include "' + (BASE/'gen5_readonly_depth_attachment.h').as_posix() + '"\n' + r'''
#include <memory>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
struct Image{std::array<uint64_t,18>key{};
 struct{VkImage image=(VkImage)1;VkDeviceMemory memory=(VkDeviceMemory)2;VkImageView view=(VkImageView)3;
 VkImageLayout retired_layout=VK_IMAGE_LAYOUT_GENERAL;unsigned creation_usage=VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT;}r;
 const auto&KeyValue()const{return key;}const auto&ResourceValue()const{return r;}};
int main(){using Pin=std::shared_ptr<Image>;auto p=std::make_shared<Image>();
 p->key[0]=UINT64_C(0x4450544851554555);p->key[1]=960;p->key[2]=540;
 p->key[3]=VK_FORMAT_D32_SFLOAT_S8_UINT;p->key[4]=6;
 std::array<Pin,2>planes{p,p};std::array bytes{4u,1u};std::array clears{false,false};unsigned aspects=6;
 auto get=[&]{return Gen5CoherentReadOnlyDepthSource(planes,bytes,clears,960,540,VK_FORMAT_D32_SFLOAT_S8_UINT,aspects);};
 assert(get()==p);auto different=std::make_shared<Image>(*p);
 planes[1]=different;assert(!get());planes[1]=p; // Equal handles/key are NOT equal immutable ownership.
 for(unsigned i=0;i<2;++i){planes[i].reset();assert(!get());planes[i]=p;
  clears[i]=true;assert(!get());clears[i]=false;}
 for(unsigned i=0;i<5;++i){auto value=p->key[i];p->key[i]^=1;assert(!get());p->key[i]=value;}
 p->r.view={};assert(!get());p->r.view=(VkImageView)3;
 p->r.retired_layout=VK_IMAGE_LAYOUT_UNDEFINED;assert(!get());p->r.retired_layout=VK_IMAGE_LAYOUT_GENERAL;
 p->r.creation_usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT;assert(!get());
 p->r.creation_usage=VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT;
 bytes[0]=0;planes[0].reset();assert(!get());aspects=p->key[4]=4;
 assert(get()==p);bytes[1]=0;assert(!get());
}
''')

    def test_actual_bridge_uses_independent_pixel_tickets_after_metadata_observation(self):
        from tests import test_ps5_queued_whole_flow_execution as whole
        source=(BASE/'vulkan_presenter.cpp').read_text()
        bridge=extract.block(source,'if (!depth_copy_source && presenter.readonly_depth_tile_pass && resident_depth_metadata) {')
        cpp=whole.WholeQueuedFlow().fixture()
        cpp+='\n#include "'+(BASE/'gen5_readonly_depth_attachment.h').as_posix()+'"\n'
        cpp+=r'''
int main(){Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);
 enqueue(p,200);enqueue(p,201);gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=false;
 assert(TryQueueGen5PendingOutputs(p,read,write,nullptr)==Gen5DeferOutputResult::Protected);
 if(observer.joinable())observer.join();
 {auto pin=p.queued_depth_images.FindMatching(p.graphics_pipeline_device_generation,
  [](auto&,auto&){return true;},[](auto&){return true;});assert(pin);
  Gen5ResidentDepthPlanes<decltype(p.queued_depth_images)>aspects;aspects.Publish(pin,p.graphics_pipeline_device_generation);
  const auto key=pin->KeyValue();
  // The composite metadata ticket is revoked, not either pixel-plane ticket.
  auto validate=[&](const auto&t){return t.address!=key[15];};
  assert(!p.queued_depth_images.Find(key,p.graphics_pipeline_device_generation,validate));
  std::array<Gen5QueuedGraphicsImagePin,2>depth_plane_sources{
   aspects.FindPlane(key,0,p.graphics_pipeline_device_generation,validate),
   aspects.FindPlane(key,1,p.graphics_pipeline_device_generation,validate)};
  assert(depth_plane_sources[0]==pin&&depth_plane_sources[1]==pin);
  const std::array depth_bytes{4u,1u};std::array depth_clear_planes{false,false};
  unsigned render_width=key[1],render_height=key[2];
  struct{VkFormat format;VkImageAspectFlags aspect_mask;}depth_target{VkFormat(key[3]),VkImageAspectFlags(key[4])};
  struct{bool active=true,depth_write=false,stencil_test=true;
   struct{unsigned write_mask=255,fail{},pass{},depth_fail{};}front,back;}depth_attachment;
  struct{bool clear_depth{},clear_stencil{};}depth_htile;
  struct{bool readonly_depth_tile_pass=true,readonly_depth_attachment=true,render_capture{},depth_upload_diagnostic{};
   struct{bool attachment_store_none=true;}capability_profile;
   struct{bool Selects(uint64_t,uint64_t){return false;}}gpu_validation_scope;}presenter;
  struct{uint64_t vertex_shader_address{},pixel_shader_address{};}draw;
  bool adopt_depth=false,resident_depth_metadata=true;
  for(unsigned mode=0;mode<6;++mode){Gen5QueuedGraphicsImagePin depth_copy_source;
   resident_depth_metadata=mode!=1;presenter.readonly_depth_tile_pass=mode!=2;
   depth_clear_planes[0]=mode==3;depth_attachment.front.pass=mode==4?1:0;
   presenter.capability_profile.attachment_store_none=mode!=5;
'''+bridge+r'''
   assert(bool(depth_copy_source)==(mode==0));
  }
  // No extra GPU submit/readback, lifetime remains the real original source.
  assert(pin->ResourceValue().image&&RetireQueuedGen5BeforeBoundary(p));
 }
 for(auto&weak:p.queued_independent_readbacks)if(auto r=weak.lock()){(void)r->FreezeForDeviceClose();assert(r->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!owners&&!inflight);
 g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
}
'''
        whole.WholeQueuedFlow.execute(self,cpp)

    def fixture(self):
        cpp = images.QueuedImages().fixture().replace(
            'struct Resource {unsigned image{};};',
            '''struct Resource {unsigned image{}; VkDeviceMemory memory=H<VkDeviceMemory>(7);
 VkImageView view=H<VkImageView>(8); VkImageLayout retired_layout=VK_IMAGE_LAYOUT_GENERAL;
 unsigned creation_usage=VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT|3;
 size_t allocation_bytes=4096;};''')
        return cpp + '#include "' + (BASE/'gen5_mutable_depth_feedback.h').as_posix() + '"\n' + r'''
struct Attachment{bool active=true,depth_write=false,stencil_test=false;
 struct Face{unsigned write_mask{},fail{},pass{},depth_fail{};}front,back;};
struct Htile{bool clear_depth{},clear_stencil{};};
'''

    def test_original_all_ticket_owner_and_native_fence_remain_authority_for_every_borrow(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache cache;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 auto owner=cache.Reserve(retired,3,17,4096,Deleter{s},p,false);assert(owner);
 std::array<Gen5ProtectedOutputTicket,3>tickets{{ticket,ticket,ticket}};
 for(unsigned i=0;i<3;++i){tickets[i].version+=i;tickets[i].address+=i*4096;}
 Resource r{77};owner->TransferCommitted(r,tickets);cache.PublishAccepted(owner);
 assert(!cache.Find(3,17,[](auto){return true;})); // Acceptance is NOT fabricated.
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);cache.PublishAccepted(owner);
 Attachment a;Htile h;
 auto borrow=cache.Find(3,17,[](auto){return true;});assert(borrow&&!s->waits);
 assert(Gen5CanBorrowReadOnlyDepth(true,true,false,false,false,a,h,borrow->ResourceValue()));
 for(unsigned bad=0;bad<3;++bad){cache.PublishAccepted(owner);unsigned calls{};
  auto next=cache.Find(3,17,[&](auto t){++calls;return t.version!=tickets[bad].version;});
  assert(!next&&calls==bad+1&&!s->waits&&!images_destroyed);
 }
 // CPU writes revoke FUTURE snapshots. This already captured immutable READ
 // still names the old pixels, never authority for a new writable output.
 assert(borrow->ResourceValue().image==77);
 cache.ClearLookup();owner.reset();assert(!images_destroyed&&!s->waits);
 borrow.reset();assert(images_destroyed==1&&s->waits==1&&!s->live);
 p.native.reset();s->dead=true;
}
''')

    def test_each_write_clear_scope_layout_and_handle_refusal_keeps_original_copy(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned scenario=0;scenario<17;++scenario){
 Attachment a;Htile h;Resource r{77};bool selected=true,none=true,capture=false,validation=false,adopted=false;
 if(scenario==1)selected=false;if(scenario==2)none=false;if(scenario==3)capture=true;
 if(scenario==4)validation=true;if(scenario==5)adopted=true;if(scenario==6)a.active=false;
 if(scenario==7)a.depth_write=true;
 if(scenario==8){a.stencil_test=true;a.front.write_mask=1;}
 if(scenario==9){a.stencil_test=true;a.back.write_mask=1;}
 if(scenario==10)h.clear_depth=true;if(scenario==11)h.clear_stencil=true;
 if(scenario==12)r.image=0;if(scenario==13)r.memory={};if(scenario==14)r.view={};
 if(scenario==15)r.retired_layout=VK_IMAGE_LAYOUT_UNDEFINED;
 if(scenario==16)r.creation_usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
 assert(Gen5CanBorrowReadOnlyDepth(selected,none,capture,validation,adopted,a,h,r)==(scenario==0));
 }Attachment a;a.stencil_test=true;Htile h;Resource r{77};
 assert(Gen5CanBorrowReadOnlyDepth(true,true,false,false,false,a,h,r)); // Both write masks zero.
}
''')

    def test_verbatim_admission_cleanup_and_real_draw_pin_transfer_never_own_raw_source_handles(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        admission=extract.block(source,'if (depth_copy_source && Gen5CanBorrowReadOnlyDepth(')
        cleanup=extract.block(source,'if (image.shared_pin || image.protected_pin || image.queued_pin || image.direct_depth_binding) {')
        transfer='if (depth_copy_source) owned.queued_sampled_pins.push_back(std::move(depth_copy_source));'
        self.assertIn(transfer,source)
        self.assertLess(source.index('DecodeAgcHtileUniform(draw.depth_registers,depth_attachment,'),
                        source.index('if (depth_copy_source && Gen5CanBorrowReadOnlyDepth('))
        self.execute(self.fixture()+'\n#include "'+(BASE/'gen5_mutable_depth_feedback.h').as_posix()+'"\n'+r'''
#include <vector>
constexpr int ANDROID_LOG_INFO=4;template<class...T>void __android_log_print(T...){}
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache cache;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 auto owner=cache.Reserve(retired,3,17,4096,Deleter{s},p,false);Resource r{77};owner->TransferCommitted(r,ticket);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);cache.PublishAccepted(owner);
 auto depth_copy_source=cache.Find(3,17,[](auto){return true;});assert(depth_copy_source);
 Attachment depth_attachment;Htile depth_htile;bool readonly_depth_borrow=false,adopt_depth=false;
 unsigned render_width=960,render_height=540;
 struct{bool readonly_depth_attachment=true,readonly_depth_tile_pass=false,render_capture=false,depth_upload_diagnostic=false;
 struct{bool attachment_store_none=true;}capability_profile;
 struct{bool Selects(uint64_t,uint64_t){return false;}}gpu_validation_scope;}presenter;
 struct{uint64_t vertex_shader_address{},pixel_shader_address{};}draw;
 struct Image{unsigned image{};VkDeviceMemory memory{};VkImageView view{};size_t allocation_bytes{};
 bool retained_hit{},direct_depth_binding{};Cache::Pin queued_pin,protected_pin,shared_pin;}depth_target;
'''+admission+r'''
 assert(readonly_depth_borrow&&depth_target.retained_hit&&depth_target.image==77&&depth_target.queued_pin==depth_copy_source);
 struct{std::vector<Cache::Pin>queued_sampled_pins;}owned;
'''+transfer+r'''
 assert(!depth_copy_source&&owned.queued_sampled_pins.size()==1);
 auto cleanup_image=[&](Image&image){
'''+cleanup+r'''
 assert(false); // A borrowed handle MUST NOT reach exclusive free/pool code.
 };cache.ClearLookup();owner.reset();cleanup_image(depth_target);
 assert(!depth_target.image&&!images_destroyed&&!s->waits);
 // The actual renderer's move above keeps the exact native source in the
 // existing fence-owned draw cohort after local cleanup and cache eviction.
 owned.queued_sampled_pins.clear();assert(images_destroyed==1&&s->waits==1&&!s->live);
 p.native.reset();s->dead=true;
}
''')

    def test_verbatim_native_dependency_and_render_pass_have_no_write_discard_or_copy(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        route=extract.block(source,'if (depth_attachment.active && readonly_depth_borrow) {')
        begin=source.index('    const auto depth_attachment_layout =')
        end=source.index('    const auto attachment_count=',begin)
        render=source[begin:end]
        self.execute(self.fixture()+r'''
#include <vector>
unsigned barriers{};
void ImageBarrier(VkCommandBuffer,VkImage,VkImageLayout old,VkImageLayout next,unsigned src,unsigned dst,
 unsigned ss,unsigned ds,unsigned layers,unsigned aspects){
 assert(old==VK_IMAGE_LAYOUT_GENERAL&&next==old&&src==VK_ACCESS_MEMORY_WRITE_BIT);
 assert(dst==VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_READ_BIT&&ss==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT);
 assert(ds==(VK_PIPELINE_STAGE_EARLY_FRAGMENT_TESTS_BIT|VK_PIPELINE_STAGE_LATE_FRAGMENT_TESTS_BIT));
 assert(layers==1&&aspects==6);++barriers;
}
int main(){for(bool readonly_depth_borrow:{false,true}){barriers=0;
 Attachment depth_attachment;VkCommandBuffer command_buffer=H<VkCommandBuffer>(1);
 struct{VkImage image=H<VkImage>(77);VkImageView view=H<VkImageView>(8);
 VkFormat format=VK_FORMAT_D32_SFLOAT_S8_UINT;unsigned aspect_mask=6;
 struct{struct{unsigned usage{};}image;}published_sampled_creation;}depth_target;
 unsigned mutable_feedback_aspects{};
'''+route+r'''
 std::vector<VkAttachmentDescription>attachments;std::vector<VkImageView>attachment_views;
'''+render+r'''
 assert(barriers==unsigned(readonly_depth_borrow)&&attachments.size()==1&&attachment_views.size()==1);
 const auto&desc=attachments[0];assert(desc.loadOp==VK_ATTACHMENT_LOAD_OP_LOAD&&desc.stencilLoadOp==desc.loadOp);
 assert(desc.storeOp==(readonly_depth_borrow?VK_ATTACHMENT_STORE_OP_NONE:VK_ATTACHMENT_STORE_OP_STORE));
 assert(desc.stencilStoreOp==desc.storeOp&&desc.initialLayout==depth_ref.layout&&desc.finalLayout==depth_ref.layout);
 assert(depth_ref.layout==(readonly_depth_borrow?VK_IMAGE_LAYOUT_GENERAL:VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL));
}}
''')

    def test_verbatim_color_adoption_is_independent_but_borrowed_depth_never_becomes_mutable(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        start=source.index('    bool adopt_colors=defer_colors &&')
        adoption=source[start:source.index('    if(adopt_colors)',start)]
        start=source.index('    const bool adopt_depth=adopt_colors &&')
        depth_adoption=source[start:source.index('#if defined(LSX4_PS5_DESKTOP_PATH)\n    std::array',start)]
        start=source.index('            pending_colors.depth=defer_depth')
        transfer=source[start:source.index('            if(pending_colors.depth)',start)]
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include <cassert>
#include <cstdint>
int main(){for(unsigned scenario=0;scenario<4;++scenario){
 bool defer_colors=true,defer_depth=true,readonly_depth_borrow=scenario&1;
 uint64_t defer_signature=77;
 struct{bool active=true,stale=false,depth=true,readonly_depth_input=false;
 uint64_t signature=77;unsigned mask=1;}pending_colors;
 pending_colors.readonly_depth_input=scenario&2;pending_colors.depth=!pending_colors.readonly_depth_input;
 auto can_carry_depth=[] {return false;};
'''+adoption+depth_adoption+r'''
 assert(adopt_colors&&adopt_depth==!pending_colors.readonly_depth_input);
'''+transfer+r'''
 assert(pending_colors.depth==!readonly_depth_borrow);
 assert(pending_colors.readonly_depth_input==readonly_depth_borrow);
}}
''')


if __name__=='__main__':
    unittest.main()

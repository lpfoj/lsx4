"""Execute the production queued COLOR handoff with an independent mutable depth epoch.

Native submission/runtime gates are the existing explicit fixture seams, not
phone-GPU performance evidence. The actual producer, restoration, cohort reaper
and pending drop are extracted unchanged from the current renderer.
"""
import unittest
from tests import test_ps5_queued_whole_flow_execution as whole
from tests import test_exact_snapshot_retry_execution as extract


class ResidentAttachmentFlow(unittest.TestCase):
    execute = whole.WholeQueuedFlow.execute

    def fixture(self):
        cpp = whole.WholeQueuedFlow().fixture()
        original = extract.block(cpp, 'Gen5DeferOutputResult gate(')


        gate = original.replace('requests.size()==11&&tickets.size()==11',
                                'requests.size()==8&&tickets.size()==8')
        start = gate.index(' if(gate_result==Gen5DeferOutputResult::Protected&&native_result==VK_SUCCESS){')
        end = gate.index(' gates_returned=true;', start)
        gate = gate[:start] + gate[end:]
        cpp = cpp.replace(original, gate, 1)
        destroy = extract.block(cpp, 'VKAPI_ATTR void VKAPI_CALL vkDestroyImage(')
        tracked = destroy.replace('VkImage,', 'VkImage image,').replace(
            'assert(!inflight);', 'assert(!inflight);dropped_images.push_back(I(image));')
        cpp = cpp.replace(destroy, 'std::vector<unsigned> dropped_images;\n' + tracked, 1)
        return cpp + extract.block(whole.cohort.SOURCE.read_text(), 'void ReleaseGen5PendingColorsLocked(') + '\n'

    def test_real_color_submission_keeps_exact_mutable_depth_and_all_original_owners(self):
        self.execute(self.fixture() + r'''
int main(){for(bool prefix:{false,true}){
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);p.resident_attachment_flow=true;
 const auto before=g_pending_colors;const auto receipts=g_pending_depth_producers;
 auto mapping=std::make_shared<unsigned>(42);g_pending_depth_mapping_pins={mapping,mapping,mapping};
 enqueue(p,200);if(prefix)accept(p);enqueue(p,201);
 bool carried=false;ReleaseGen5PendingColorsLocked(p,read,write,nullptr,true,&carried,true);
 assert(carried);
 const auto&g=g_pending_colors;
 assert(commits==1&&native_submits==1&&preparations==8&&!downloads&&inflight&&!retired);
 assert(g.active&&g.dirty&&!g.stale&&g.depth&&!g.mask&&!g.signature&&g_pending_colors_active);
 assert(g.depth_image.image==before.depth_image.image&&g.depth_image.memory==before.depth_image.memory&&
  g.depth_image.view==before.depth_image.view&&g.depth_image.allocation_bytes==before.depth_image.allocation_bytes);
 assert(g.depth_addresses==before.depth_addresses&&g.depth_guest_sizes==before.depth_guest_sizes&&
  g.depth_linear_sizes==before.depth_linear_sizes&&g.depth_publish==before.depth_publish&&
  g.htile_address==before.htile_address&&g.htile_bytes==before.htile_bytes&&g.htile_word==before.htile_word);
 for(unsigned i=0;i<3;++i){assert(g_pending_depth_producers[i]);
  assert(g_pending_depth_producers[i].Range().address==receipts[i].Range().address&&
   g_pending_depth_producers[i].Range().bytes==receipts[i].Range().bytes);
  assert(g_pending_depth_mapping_pins[i]==mapping);}
 for(const auto&c:g.slots)assert(!c.image&&!c.memory&&!c.view);
 assert(p.resident_attachment_handoffs==1&&p.queued_output_stats.depth_groups==0&&
  p.queued_output_stats.colors==8&&p.queued_draw_count==2&&owners==2);
 // Dropping a rejected-next-draw/close owner must execute the REAL native
 // retirement hook before destroying mutable depth, not fake a publication.
 assert(dropped_images.empty());DropGen5PendingColorsLocked(p);
 assert(!inflight&&!owners&&!p.queued_draw_count&&!g_pending_colors.active);
 assert(std::count(dropped_images.begin(),dropped_images.end(),140)==1);
 for(const auto&pin:g_pending_depth_mapping_pins)assert(!pin);
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();assert(source->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 expected_producer.reset();g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
 dropped_images.clear();submitted_order.clear();drain_results.clear();drain_index=0;
}}
''')

    def test_zero_gate_refusal_restores_entire_unexecuted_suffix_and_depth_epoch(self):
        self.execute(self.fixture() + r'''
int main(){for(bool prefix:{false,true}){
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);p.resident_attachment_flow=true;
 gate_result=Gen5DeferOutputResult::Fallback;const auto before=g_pending_colors;
 enqueue(p,200);if(prefix)accept(p);enqueue(p,201);
 assert(TryQueueGen5PendingOutputs(p,read,write,nullptr,true)==Gen5DeferOutputResult::Fallback);
 assert(commits==1&&!native_submits&&!downloads&&!p.resident_attachment_handoffs&&!p.queued_draw_count);
 assert(p.deferred_draws.size()==2&&p.early_draw_submission.AcceptedPrefix()==unsigned(prefix));
 assert(g_pending_colors.depth_image.image==before.depth_image.image&&g_pending_colors.mask==before.mask&&
  g_pending_colors.depth_publish==before.depth_publish&&g_pending_depth_producers[0]&&g_pending_depth_producers[2]);
 assert(DrainGen5DeferredDraws(p)==VK_SUCCESS);DropGen5PendingColorsLocked(p);
 expected_producer.reset();g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
 submitted_order.clear();drain_results.clear();drain_index=0;dropped_images.clear();
}}
''')

    def test_partial_gate_and_native_failure_never_turn_into_successful_carry(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned scenario=0;scenario<3;++scenario){
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);p.resident_attachment_flow=true;
 gate_result=scenario==0?Gen5DeferOutputResult::Fatal:Gen5DeferOutputResult::Protected;
 native_result=scenario==1?VK_ERROR_OUT_OF_HOST_MEMORY:scenario==2?VK_ERROR_DEVICE_LOST:VK_SUCCESS;
 enqueue(p,200);enqueue(p,201);
 assert(TryQueueGen5PendingOutputs(p,read,write,nullptr,true)==Gen5DeferOutputResult::Fatal);
 assert(p.permanently_failed&&!p.resident_attachment_handoffs&&!p.queued_draw_count&&!owners&&!downloads);
 assert(g_pending_colors.depth_image.image&&g_pending_colors.mask==255);
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();assert(source->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();g_pending_colors={};
 g_pending_color_producers={};g_pending_depth_producers={};submitted_order.clear();
 drain_results.clear();drain_index=0;dropped_images.clear();
}}
''')

    def test_actual_adapter_and_boundary_keep_original_observation_and_immutable_contract(self):
        text = whole.cohort.SOURCE.read_text()
        carry = extract.block(text, '    const auto can_carry_depth =')
        self.assertIn('presenter.queued_output_flow && !presenter.resident_attachment_flow', carry)
        self.assertIn('CanCarryGen5PendingDepth(', carry)
        self.assertIn('ResolveVulkanGen5CheckPrivateRange(', carry)
        self.assertIn('gpu_range(submitted_memory_context, address, bytes) == pin', carry)
        self.assertIn('presenter.tile_pass_batch = presenter.resident_attachment_flow ||', text)
        boundary = extract.block(text, 'void FlushVulkanGen5DeferredColorsQueuedBoundary(')
        self.assertIn('false,presenter.resident_attachment_flow', boundary)
        self.assertNotIn('memory_context,true', boundary)
        drop = extract.block(text, 'void DropGen5PendingColorsLocked(')
        self.assertLess(drop.index('RetireQueuedGen5BeforeBoundary'), drop.index('release_allocation(pending.depth_image)'))

    def test_boundary_without_physical_inheritance_keeps_complete_original_publication(self):




        text = whole.cohort.SOURCE.read_text()
        cpp = whole.WholeQueuedFlow().fixture()
        gate = extract.block(cpp, 'Gen5DeferOutputResult gate(')
        start = gate.index(' if(gate_result==Gen5DeferOutputResult::Protected&&native_result==VK_SUCCESS){')
        end = gate.index(' gates_returned=true;', start)



        cpp = cpp.replace(gate, gate[:start] + gate[end:], 1)
        cpp += '\n#include "' + (whole.BASE / 'gen5_pending_depth_carry.h').as_posix() + '"\n'
        cpp += '\nPresenter g_presenter;std::mutex g_mutex;\n'
        cpp += 'bool VulkanGen5DeferredColorsPending(){return g_pending_colors_active.load();}\n'
        cpp += extract.block(text, 'void ReleaseGen5PendingColorsLocked(') + '\n'
        cpp += extract.block(text, 'void FlushVulkanGen5DeferredColorsQueuedBoundary(') + '\n'
        self.execute(cpp + r'''
int main(){
 auto&p=g_presenter;Gen5PrivateOutputMappings maps;initialize(p,maps);
 p.resident_attachment_flow=true;
 const auto before=g_pending_colors;
 AgcDepthAttachment next{};next.active=true;next.width=before.width;next.height=before.height;
 next.depth_address=before.depth_addresses[0];next.stencil_address=before.depth_addresses[1];
 next.htile_address=before.htile_address;next.depth_tile=before.depth_tiles[0];
 next.stencil_tile=before.depth_tiles[1];next.depth_format=before.depth_bytes[0]==4?3:1;
 const auto can_carry=[&]{return CanCarryGen5PendingDepth(g_pending_colors,p.device,next,
  before.width,before.height,true,true,[](auto w,auto h,auto tile,auto bytes){
   return Gen5GuestImageStorageBytes(w,h,tile,bytes);});};
 assert(can_carry());enqueue(p,200);enqueue(p,201);
 // The actual runtime's DCB-end callback reaches THIS production function.
 // With no physical-inheritance authority a selected flag alone must NOT
 // retain an ungated mutable epoch, even for identical next-draw storage.
 FlushVulkanGen5DeferredColorsQueuedBoundary(read,write,nullptr);
 assert(p.resident_attachment_flow&&commits==1&&native_submits==1&&!downloads);
 assert(p.queued_output_stats.depth_groups==1&&p.queued_output_stats.colors==8);
 assert(!g_pending_colors.active&&!g_pending_colors.depth&&!g_pending_colors_active);
 assert(!can_carry()&&!p.resident_attachment_handoffs);
 assert(RetireQueuedGen5BeforeBoundary(p)&&!p.queued_draw_count&&!owners);
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();assert(source->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 expected_producer.reset();
}
''')

    def test_runtime_really_calls_full_boundary_before_the_next_dcb(self):
        runtime = whole.BASE / 'runtime_api.cpp'
        text = runtime.read_text()


        self.assertIn('FlushVulkanGen5DeferredColorsQueuedBoundary(',
                      extract.block(text, 'void FlushDeferredGen5ColorsAtBoundary('))
        start = text.index('    bool async_submission_completion{};')
        boundary = text[start:text.index('    cpu_render_decided =', start)]
        self.assertIn('if (!async_submission_completion) FlushDeferredGen5ColorsAtBoundary();', boundary)
        for gate in ('queue == 0u', '!has_diagnostic_flip', 'deferred_dma_writes.empty()',
                     'deferred_data_writes.empty()', 'deferred_release_writes.empty()',
                     'deferred_release_interrupts.empty()', 'Ps5AsyncSubmissionCompletionSelected()',
                     'CaptureVulkanGen5SubmissionRetirement(', '!retirement.AwaitRetirement()'):
            self.assertIn(gate, boundary)
        carry_call = text.find('FlushDeferredGen5ColorsAtBoundary();', text.find('bool claude_keeps_run'))
        packet_dispatch = text.find('const auto apply_release_mem', text.find('bool claude_keeps_run'))
        self.assertGreater(carry_call, 0)
        self.assertGreater(packet_dispatch, carry_call)

    def epoch_fixture(self):
        text = whole.cohort.SOURCE.read_text()
        cpp = whole.WholeQueuedFlow().fixture()
        gate = extract.block(cpp, 'Gen5DeferOutputResult gate(')
        start = gate.index(' if(gate_result==Gen5DeferOutputResult::Protected&&native_result==VK_SUCCESS){')
        end = gate.index(' gates_returned=true;', start)
        cpp = cpp.replace(gate, gate[:start] + gate[end:], 1)
        cpp = cpp.replace('bool validate_every(void*,const Gen5ProtectedOutputTicket&){return true;}',
            'bool epoch_valid=true;bool validate_every(void*,const Gen5ProtectedOutputTicket&){return epoch_valid;}')



        for start, parameter, replacement, identity in (
            ('VKAPI_ATTR void VKAPI_CALL vkDestroyImage(', 'VkImage,', 'VkImage image,', 'I(image)==300'),
            ('VKAPI_ATTR void VKAPI_CALL vkDestroyImageView(', 'VkImageView,', 'VkImageView view,', 'I(view)==302'),
            ('void vkFreeMemory(', 'VkDeviceMemory,', 'VkDeviceMemory memory,', 'I(memory)==301')):
            old = extract.block(cpp, start)
            new = old.replace(parameter,replacement).replace('assert(!inflight);',
                'assert(!inflight || (' + identity + ' && !native_submits));')
            cpp = cpp.replace(old, 'extern unsigned native_submits;\n' + new, 1)
        cpp += '\n#include "' + (whole.BASE / 'gen5_pending_depth_carry.h').as_posix() + '"\n'
        cpp += r'''
Presenter g_presenter;std::mutex g_mutex;
bool VulkanGen5DeferredColorsPending(){return g_pending_colors_active.load();}
bool inherit_epoch(void*opaque,const Gen5ProtectedOutputTicket&t,Gen5PrivateOutputMappings::ProducerReceipt&out){
 if(!epoch_valid)return false;
 out=static_cast<Gen5PrivateOutputMappings*>(opaque)->CaptureProtectedProducer(t,4096);return bool(out);}
bool private_epoch(void*,uint64_t,size_t){return true;}
using CheckPrivate=bool(*)(void*,uint64_t,size_t);
CheckPrivate ResolveVulkanGen5CheckPrivateRange(VulkanGen5ReadBytes,VulkanGen5WriteBytes){return private_epoch;}
using GpuOnly=std::shared_ptr<const void>(*)(void*,uint64_t,size_t);
GpuOnly ResolveVulkanGen5AcquireGpuOnlyRange(VulkanGen5ReadBytes,VulkanGen5WriteBytes){return nullptr;}
void initialize_epoch(Presenter&p,Gen5PrivateOutputMappings&maps){initialize(p,maps);
 p.resident_attachment_flow=true;p.memory_properties.memoryTypeCount=1;
 p.memory_properties.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT;
 inherit_hook=inherit_epoch;g_pending_depth_epoch_tickets={};g_pending_depth_epoch_reentered=false;}
void cleanup_epoch(Presenter&p){DropGen5PendingColorsLocked(p);
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();assert(source->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 expected_producer.reset();assert(!owners&&!inflight&&!g_pending_colors.active);
}
'''


        cpp += extract.block(text, 'void ReleaseGen5PendingColorsLocked(') + '\n'
        cpp += extract.block(text, 'void FlushVulkanGen5DeferredColorsQueuedBoundary(') + '\n'
        return cpp

    def test_real_boundary_publishes_immutable_epoch_and_actual_next_draw_predicate_accepts_distinct_copy(self):
        carry = extract.block(whole.cohort.SOURCE.read_text(), '    const auto can_carry_depth =') + ';\n'
        self.execute(self.epoch_fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;initialize_epoch(p,maps);
 const auto original=g_pending_colors;enqueue(p,200);enqueue(p,201);
 FlushVulkanGen5DeferredColorsQueuedBoundary(read,write,&maps);
 assert(commits==1&&native_submits==1&&!downloads&&fork_copies==2);
 assert(p.resident_attachment_forks==1&&!p.resident_attachment_invalidations);
 assert(g_pending_colors.active&&g_pending_colors.depth&&!g_pending_colors.dirty&&!g_pending_colors.mask);
 assert(g_pending_colors.depth_image.image!=original.depth_image.image&&g_pending_colors.depth_image.image==fork_destination);
 for(unsigned plane=0;plane<3;++plane){assert(g_pending_depth_epoch_tickets[plane]);
  assert(g_pending_depth_producers[plane].InitialGpuTicket().version==g_pending_depth_epoch_tickets[plane].version);}
 AgcDepthAttachment depth_attachment{};depth_attachment.active=true;
 depth_attachment.width=original.width;depth_attachment.height=original.height;depth_attachment.depth_format=3;
 depth_attachment.depth_address=original.depth_addresses[0];depth_attachment.stencil_address=original.depth_addresses[1];
 depth_attachment.htile_address=original.htile_address;depth_attachment.depth_tile=original.depth_tiles[0];
 depth_attachment.stencil_tile=original.depth_tiles[1];
 auto&presenter=p;auto&pending_colors=g_pending_colors;const auto render_width=original.width,render_height=original.height;
 const bool defer_depth=true;auto submitted_read_bytes=read;auto submitted_write_bytes=write;void*submitted_memory_context=&maps;
''' + carry + r'''
 assert(can_carry_depth());
 const auto key=MakeGen5QueuedDepthKey(original.width,original.height,original.depth_image.sampled_creation.image.format,
  original.depth_aspect,original.depth_addresses,original.depth_tiles,original.depth_bytes,original.depth_guest_sizes,
  original.depth_linear_sizes,original.htile_address,original.htile_bytes,original.htile_word);
 auto pin=p.queued_depth_images.Find(key,p.graphics_pipeline_device_generation,[](const auto&t){return validate_every(nullptr,t);});
 assert(pin&&pin->ResourceValue().image==original.depth_image.image&&pin->ResourceValue().image!=g_pending_colors.depth_image.image);
 FlushVulkanGen5DeferredColorsQueuedBoundary(read,write,&maps);
 assert(commits==1&&native_submits==1&&p.resident_attachment_forks==1&&g_pending_colors.active);
 // The exact physical validation seam now models a CPU store/remap. A
 // selector, old image address or still-live native allocation cannot override it.
 epoch_valid=false;assert(!can_carry_depth()&&p.resident_attachment_invalidations==1);
 ReleaseGen5PendingColorsLocked(p,read,write,&maps,false,nullptr,true);
 assert(!g_pending_colors.active&&!g_pending_colors.depth&&!g_pending_colors_active);
 pin.reset();cleanup_epoch(p);
}
''')

    def test_fork_setup_refusal_and_real_failed_native_retirement_leave_no_unproved_mutable_copy(self):
        self.execute(self.epoch_fixture() + r'''
int main(){for(bool prefix:{false,true})for(unsigned scenario=0;scenario<8;++scenario){
 auto&p=g_presenter;Gen5PrivateOutputMappings maps;initialize_epoch(p,maps);
 fork_fail_stage=scenario<4?scenario+1:0;native_result=VK_SUCCESS;gate_result=Gen5DeferOutputResult::Protected;
 if(scenario==4)gate_result=Gen5DeferOutputResult::Fallback;
 if(scenario==5)gate_result=Gen5DeferOutputResult::Fatal;
 if(scenario==6)native_result=VK_ERROR_OUT_OF_HOST_MEMORY;
 if(scenario==7)native_result=VK_ERROR_DEVICE_LOST;
 const auto before=g_pending_colors.depth_image.image;enqueue(p,200);if(prefix)accept(p);enqueue(p,201);
 const auto outcome=TryQueueGen5PendingOutputs(p,read,write,&maps,false,true);
 assert(outcome==(scenario<5?Gen5DeferOutputResult::Fallback:Gen5DeferOutputResult::Fatal));
 assert(!p.resident_attachment_forks&&g_pending_colors.depth_image.image==before&&!downloads);
 if(scenario<5)assert(DrainGen5DeferredDraws(p)==VK_SUCCESS);
 cleanup_epoch(p);p.permanently_failed=false;p.resident_attachment_invalidations=0;
 submitted_order.clear();drain_results.clear();drain_index=0;fork_creates=fork_copies=0;
 g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
 }
}
''')


if __name__ == '__main__':
    unittest.main()

"""Execute the actual depth -> depth-less -> depth producer/consumer transition.

Same explicit runtime/native PFN seams as the original epoch fixture. No phone,
GPU timing, game state, or claim about the dominant combat path is involved.
"""
import unittest
from tests import test_ps5_resident_attachment_flow_execution as epoch
from tests import test_exact_snapshot_retry_execution as extract


class DormantDepthEpoch(unittest.TestCase):
    execute = epoch.ResidentAttachmentFlow.execute

    def fixture(self):
        text = epoch.whole.cohort.SOURCE.read_text()
        cpp = epoch.ResidentAttachmentFlow().epoch_fixture()



        cpp = cpp.replace('unsigned waits{},closes{};',
                          'bool CloseForDeviceCleanup()noexcept override{return CloseAfterRetirement();}'
                          '\nunsigned waits{},closes{};', 1)
        start = text.index('struct Gen5DormantDepthEpoch {')
        end = text.index('bool Gen5PendingDepthEpochCurrent(', start)
        cpp += '\n' + text[start:end]
        cpp += extract.block(text, 'bool PrepareGen5DormantDepthEpoch(') + '\n'
        cpp += extract.block(text, 'void DropQueuedGen5PendingForDeviceClose(Presenter& presenter) {') + '\n'
        start = text.index('    auto& pending_colors = g_pending_colors;',
                           text.index('bool ExecuteVulkanGen5Graphics('))
        end = text.index('    Gen5PendingAwareMemory pending_memory', start)


        cpp += r'''
unsigned fresh_depths{};
bool begin_next(Presenter& presenter,const AgcDepthAttachment& depth_attachment,void* context){
 const unsigned render_width=128,render_height=128;const bool defer_colors=true;
 const bool defer_depth=depth_attachment.active;const uint64_t defer_signature=777;
 auto submitted_read_bytes=read;auto submitted_write_bytes=write;auto submitted_memory_context=context;
 const auto reject=[](const char*){return false;};
''' + text[start:end] + r'''
 // Explicit allocation seam AFTER the real production lifetime adapter, not a
 // replacement for its carry predicate. The native allocator itself is already
 // exercised by epoch_fixture's actual publication fork.
 if(depth_attachment.active&&!g_pending_colors.depth_image.image)++fresh_depths;
 return !presenter.permanently_failed;
}
AgcDepthAttachment next_depth(const Gen5PendingColors& original){
 AgcDepthAttachment next{};next.active=true;next.width=original.width;next.height=original.height;
 next.depth_format=3;next.depth_address=original.depth_addresses[0];next.stencil_address=original.depth_addresses[1];
 next.htile_address=original.htile_address;next.depth_tile=original.depth_tiles[0];next.stencil_tile=original.depth_tiles[1];
 return next;
}
void publish_epoch(Presenter&p,Gen5PrivateOutputMappings&maps){
 initialize_epoch(p,maps);enqueue(p,200);enqueue(p,201);
 FlushVulkanGen5DeferredColorsQueuedBoundary(read,write,&maps);
 assert(g_pending_colors.active&&g_pending_colors.depth&&!g_pending_colors.dirty&&!g_pending_colors.mask);
 assert(fork_creates==1&&fork_copies==2&&commits==1&&native_submits==1&&!downloads);
}
'''
        return cpp

    def test_actual_adapter_preserves_clean_fork_across_depthless_passes_without_wait_copy_or_new_allocation(self):
        self.execute(self.fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;publish_epoch(p,maps);
 const auto fork=g_pending_colors;const auto next=next_depth(fork);
 const auto receipts=g_pending_depth_producers;const auto tickets=g_pending_depth_epoch_tickets;
 assert(begin_next(p,{},&maps));
 assert(Gen5DormantDepthEpochOwned()&&!g_pending_colors.active&&!g_pending_colors_active);
 assert(g_dormant_depth_epoch.pending.depth_image.image==fork.depth_image.image);
 assert(g_dormant_depth_parks==1&&!g_dormant_depth_restores&&!downloads&&inflight&&!retired);
 for(unsigned i=0;i<3;++i){assert(g_dormant_depth_epoch.producers[i].InitialGpuTicket().version==tickets[i].version);
  assert(g_dormant_depth_epoch.tickets[i].version==tickets[i].version);}
 for(unsigned i=0;i<10;++i){assert(begin_next(p,{},&maps));
  FlushVulkanGen5DeferredColorsQueuedBoundary(read,write,&maps);}
 assert(g_dormant_depth_parks==1&&fork_creates==1&&fork_copies==2&&!downloads&&inflight);
 assert(begin_next(p,next,&maps));
 assert(!Gen5DormantDepthEpochOwned()&&g_pending_colors.active&&g_pending_colors.depth);
 assert(g_pending_colors.depth_image.image==fork.depth_image.image&&!fresh_depths);
 assert(g_dormant_depth_restores==1&&native_submits==1&&!downloads&&inflight);
 for(unsigned i=0;i<3;++i)assert(g_pending_depth_epoch_tickets[i].version==tickets[i].version);
 cleanup_epoch(p);
}
''')

    def test_cpu_write_or_remap_invalidates_restored_copy_and_original_adapter_drops_it_before_new_depth(self):
        self.execute(self.fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;publish_epoch(p,maps);
 const auto next=next_depth(g_pending_colors);assert(begin_next(p,{},&maps));
 epoch_valid=false; // Original physical ticket validation seam: CPU store/remap.
 assert(begin_next(p,next,&maps));
 assert(!Gen5DormantDepthEpochOwned()&&!g_pending_colors.depth&&!g_pending_colors.active);
 assert(fresh_depths==1&&p.resident_attachment_invalidations==1&&!inflight&&!downloads);
 cleanup_epoch(p);
}
''')

    def test_changed_depth_storage_never_reuses_parked_copy(self):
        self.execute(self.fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;publish_epoch(p,maps);
 auto next=next_depth(g_pending_colors);assert(begin_next(p,{},&maps));next.stencil_address+=4096;
 assert(begin_next(p,next,&maps));assert(!Gen5DormantDepthEpochOwned()&&!g_pending_colors.depth&&fresh_depths==1);
 assert(!downloads&&!inflight);cleanup_epoch(p);
}
''')

    def test_missing_plane_and_stale_ticket_refuse_parking_and_keep_original_release(self):


        for plane in range(4):
            with self.subTest(plane=plane):
                self.execute(self.fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;publish_epoch(p,maps);
''' + ('g_pending_depth_epoch_tickets[' + str(plane) + ']={};' if plane < 3 else
       'epoch_valid=false;') + r'''
 assert(begin_next(p,{},&maps));assert(!Gen5DormantDepthEpochOwned()&&!g_pending_colors.active);
 assert(!g_dormant_depth_parks&&!fresh_depths&&!inflight&&!downloads);cleanup_epoch(p);
}
''')

    def test_old_selector_off_remains_original_drop_and_dirty_source_uses_actual_atomic_producer(self):
        self.execute(self.fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;initialize_epoch(p,maps);
 const auto original=g_pending_colors;enqueue(p,200);enqueue(p,201);
 // No prior DCB publication: preparation must run the ACTUAL atomic producer,
 // native fork allocator/copy and acceptance before parking a clean epoch.
 assert(begin_next(p,{},&maps));assert(Gen5DormantDepthEpochOwned());
 assert(commits==1&&native_submits==1&&fork_copies==2&&!downloads);
 assert(g_dormant_depth_epoch.pending.depth_image.image!=original.depth_image.image);
 assert(begin_next(p,next_depth(original),&maps));p.resident_attachment_flow=false;
 assert(begin_next(p,{},&maps));assert(!g_pending_colors.active&&!Gen5DormantDepthEpochOwned());
 assert(!inflight&&!downloads);cleanup_epoch(p);
}
''')

    def test_live_color_owner_blocks_restore_until_actual_release_succeeds(self):


        cpp = self.fixture()
        function = extract.block(cpp, 'void ReleaseGen5PendingColorsLocked(')
        cpp = cpp.replace(function, 'bool refuse_release=false;\n' + function.replace(
            '{', '{\n if(refuse_release)return;', 1), 1)
        self.execute(cpp + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;publish_epoch(p,maps);
 const auto next=next_depth(g_pending_colors);assert(begin_next(p,{},&maps));
 auto&color=g_pending_colors;color.active=true;color.device=p.device;color.mask=1;
 color.slots[0].image=H<VkImage>(400);color.slots[0].memory=H<VkDeviceMemory>(401);color.slots[0].view=H<VkImageView>(402);
 g_pending_color_producers[0]=maps.CaptureProducer(0x10000,65536,7,4096);
 const auto receipt=g_pending_color_producers[0];refuse_release=true;
 assert(!begin_next(p,next,&maps));assert(Gen5DormantDepthEpochOwned());
 assert(g_pending_colors.slots[0].image==H<VkImage>(400)&&g_pending_color_producers[0]);
 assert(!fresh_depths&&!g_dormant_depth_restores&&inflight);
 // Clean color output needs no invented publication; original drop retires
 // all actual cohorts before destroying its raw allocation.
 refuse_release=false;color.mask=0;
 assert(begin_next(p,next,&maps));assert(!Gen5DormantDepthEpochOwned()&&!fresh_depths);
 assert(g_pending_colors.depth_image.image==fork_destination&&!g_pending_color_producers[0]);
 cleanup_epoch(p);
}
''')

    def test_close_retires_parked_depth_and_active_color_without_losing_receipts(self):
        self.execute(self.fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;publish_epoch(p,maps);
 assert(begin_next(p,{},&maps));auto&color=g_pending_colors;color.active=true;color.device=p.device;
 color.slots[0].image=H<VkImage>(400);color.slots[0].memory=H<VkDeviceMemory>(401);color.slots[0].view=H<VkImageView>(402);
 g_pending_color_producers[0]=maps.CaptureProducer(0x10000,65536,7,4096);
 assert(g_pending_color_producers[0]&&inflight);
 DropQueuedGen5PendingForDeviceClose(p);
 assert(!Gen5DormantDepthEpochOwned()&&!g_pending_colors.active&&!owners&&!inflight);
 assert(!g_pending_color_producers[0]&&!g_pending_depth_producers[0]);cleanup_epoch(p);
}
''')

    def test_wrong_generation_and_failed_drain_keep_both_owners_until_real_retirement(self):



        cpp = self.fixture().replace('++closes;if(fail_close)return false;',
                                    '++closes;if(fail_close&&closes<4)return false;')
        self.execute(cpp + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;publish_epoch(p,maps);
 const auto next=next_depth(g_pending_colors);assert(begin_next(p,{},&maps));
 ++p.graphics_pipeline_device_generation;
 assert(!begin_next(p,next,&maps));DropQueuedGen5PendingForDeviceClose(p);
 assert(Gen5DormantDepthEpochOwned()&&inflight&&!fresh_depths);
 --p.graphics_pipeline_device_generation;
 std::shared_ptr<NativeProof>native;
 for(auto&c:p.queued_draw_cohorts)if(c.occupied){native=c.native;break;}assert(native);
 native->fail_wait=native->fail_close=true;
 DropQueuedGen5PendingForDeviceClose(p);
 // The concrete later drain retired the work. Its FAILED publication verdict
 // is not rewritten: original Drop refuses once, retaining the parked image.
 assert(Gen5DormantDepthEpochOwned()&&!inflight&&!owners&&!fresh_depths&&native->closes>=4);
 native->fail_close=false;DropQueuedGen5PendingForDeviceClose(p);
 assert(!Gen5DormantDepthEpochOwned()&&!owners&&!inflight);
 assert(expected_producer->CurrentStatus()==Gen5QueuedProducer::Status::Failed);
 cleanup_epoch(p);
}
''')

    def test_teardown_and_explicit_reset_never_destroy_or_reuse_device_with_parked_owner(self):
        text = epoch.whole.cohort.SOURCE.read_text()
        close = extract.block(text, 'void DestroyPresenter(')
        self.assertLess(close.index('DropQueuedGen5PendingForDeviceClose'),
                        close.index('if (Gen5DormantDepthEpochOwned())'))
        self.assertLess(close.index('if (Gen5DormantDepthEpochOwned())'), close.index('vkDestroyDevice('))
        reset = extract.block(text, 'void ResetVulkanPresenter(')
        self.assertLess(reset.index('if (Gen5DormantDepthEpochOwned()) return;'),
                        reset.index('g_presenter.permanently_failed = false;'))
        adapter = extract.block(text, 'bool ExecuteVulkanGen5Graphics(')
        self.assertLess(adapter.index('PrepareGen5DormantDepthEpoch('), adapter.index('const auto can_carry_depth'))
        self.assertLess(adapter.index('PrepareGen5DormantDepthEpoch('), adapter.index('vkCreateImage('))

    def reference_feedback_fixture(self):
        text = epoch.whole.cohort.SOURCE.read_text()
        adapter = extract.block(text, 'bool ExecuteVulkanGen5Graphics(')
        start = adapter.index('    if (presenter.reference_combat_flow &&\n')
        end = adapter.index('    if (!SealGen5SampledInputProducer(', start)
        early = adapter[start:end]
        self.assertIn('PrepareGen5DormantDepthEpoch(', early)
        self.assertLess(adapter.index(early), adapter.index('bool mutable_feedback_candidate'))
        return self.fixture() + r'''
bool early_feedback_owner(Presenter& presenter,const AgcDepthAttachment& depth_attachment,void* context){
 auto submitted_read_bytes=read;auto submitted_write_bytes=write;auto submitted_memory_context=context;
 const auto reject=[](const char*){return false;};
''' + early + r'''
 return g_pending_colors.active&&g_pending_colors.depth_image.image&&
  Gen5PendingDepthEpochCurrent(read,context)&&
  CanCarryGen5PendingDepth(g_pending_colors,presenter.device,depth_attachment,128,128,true,true,
   [](auto w,auto h,auto tile,auto bytes){return Gen5GuestImageStorageBytes(w,h,tile,bytes);});
}
'''

    def test_feedback_inspects_restored_real_owner_before_policy_without_extra_copy_or_wait(self):
        self.execute(self.reference_feedback_fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;publish_epoch(p,maps);
 const auto fork=g_pending_colors;const auto next=next_depth(fork);
 assert(begin_next(p,{},&maps));assert(Gen5DormantDepthEpochOwned());
 // This was the old feedback-admission observation: an invisible parked owner.
 assert(!g_pending_colors.active&&!g_pending_colors.depth_image.image);
 p.reference_combat_flow=true;
 assert(early_feedback_owner(p,next,&maps));
 assert(!Gen5DormantDepthEpochOwned()&&g_pending_colors.depth_image.image==fork.depth_image.image);
 assert(g_dormant_depth_restores==1&&native_submits==1&&fork_copies==2&&!downloads&&!fresh_depths);
 cleanup_epoch(p);
}
''')

    def test_early_feedback_restore_never_turns_stale_tickets_into_content_authority(self):
        self.execute(self.reference_feedback_fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;publish_epoch(p,maps);
 const auto next=next_depth(g_pending_colors);assert(begin_next(p,{},&maps));
 p.reference_combat_flow=true;epoch_valid=false;
 assert(!early_feedback_owner(p,next,&maps));
 assert(!Gen5DormantDepthEpochOwned()&&!fresh_depths&&!downloads);
 p.reference_combat_flow=false;
 assert(begin_next(p,next,&maps));assert(fresh_depths==1&&!inflight);
 cleanup_epoch(p);
}
''')


if __name__ == '__main__':
    unittest.main()

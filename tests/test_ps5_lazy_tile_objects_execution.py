"""Real tile expansion: no per-draw unused primary/framebuffer, same ownership."""
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_tile_pass_batch_execution as tile

PREAMBLE = tile.PREAMBLE + r'''
Gen5TilePassDraw LazyDraw(unsigned id){Fixture f;Gen5TilePassDraw d;d.key=f.Key();
 d.pass=h<VkRenderPass>(20+id);d.width=960;d.height=540;d.lazy=true;
 d.attachment_count=2;std::copy(f.views.begin(),f.views.end(),d.attachment_views.begin());
 assert(BeginGen5TilePassDraw(g_driver_dispatch,h<VkDevice>(1),h<VkCommandPool>(2),d));
 assert(d.Ready()&&!d.standalone&&!d.framebuffer);
 assert(Driver::vkEndCommandBuffer(d.secondary)==VK_SUCCESS);return d;}
void Clear(Presenter&p){Driver::busy.clear();
 for(size_t i=0;i<p.tile_wrapper_count;++i)vkFreeCommandBuffers(p.device,p.command_pool,1,&p.tile_wrappers[i]);
 for(auto&d:p.deferred_draws)FreeGen5TilePassDraw(g_driver_dispatch,p.device,p.command_pool,d.tile_pass);
 p.tile_wrapper_count=0;p.deferred_draws.clear();
 assert(Driver::live.empty()&&Driver::framebuffers.empty());}
'''


class LazyTileObjects(unittest.TestCase):
    execute = tile.TilePassBatch.execute

    def adapter(self):
        return support.block(tile.SOURCE.read_text(), 'Gen5TilePassExpansion ExpandGen5DrawCommands(')

    def test_sixteen_draws_one_primary_one_framebuffer_and_real_retirement(self):
        self.execute(self.adapter()+r'''
int main(){Presenter p;std::array<VkCommandBuffer,16> commands{};
 for(unsigned i=0;i<16;++i){commands[i]=h<VkCommandBuffer>(i+1);p.deferred_draws.push_back({commands[i],LazyDraw(i)});}
 assert(Driver::allocs==16&&Driver::frame_creates==0&&Driver::live.size()==16);
 auto out=ExpandGen5DrawCommands(p,commands);assert(out.valid&&out.count==17);
 assert(Driver::allocs==17&&Driver::frame_creates==1&&p.tile_wrapper_count==1);
 assert(p.tile_batch_groups==1&&p.tile_batch_draws==16);
 for(unsigned i=0;i<16;++i){assert(out.commands[i]==commands[i]);assert(!p.deferred_draws[i].tile_pass.standalone);}
 assert(Driver::children[out.commands[16]].size()==16);
 Driver::busy.insert(out.commands[16]);for(auto&d:p.deferred_draws)Driver::busy.insert(d.tile_pass.secondary);
 assert(Driver::frame_destroys==0&&Driver::framebuffers.size()==1);
 // Acceptance or rejection of a later suffix is not retirement.
 assert(Driver::live.size()==17);Driver::busy.clear();Clear(p);assert(Driver::frame_destroys==1);
}
''', PREAMBLE)

    def test_singletons_boundaries_and_selector_off_finish_owned_work(self):
        self.execute(self.adapter()+r'''
int main(){Presenter p;
 for(unsigned i=0;i<4;++i)p.deferred_draws.push_back({h<VkCommandBuffer>(i+1),LazyDraw(i)});
 p.tile_pass_batch=false; // Old selected owners must still finish after OFF.
 p.deferred_draws[1].tile_pass.shader_order_prefix=true;
 p.deferred_draws[2].tile_pass.key[0]++;
 const std::array logical{h<VkCommandBuffer>(1),h<VkCommandBuffer>(2),h<VkCommandBuffer>(99),h<VkCommandBuffer>(3),h<VkCommandBuffer>(4)};
 auto out=ExpandGen5DrawCommands(p,logical);assert(out.valid&&out.count==9);
 assert(out.commands[0]==logical[0]&&out.commands[2]==logical[1]&&out.commands[4]==logical[2]);
 assert(out.commands[5]==logical[3]&&out.commands[7]==logical[4]);
 assert(p.tile_wrapper_count==4&&Driver::frame_creates==4);Clear(p);
}
''', PREAMBLE)

    def test_private_group_failure_uses_ordered_singletons_without_raster_loss(self):
        self.execute(self.adapter()+r'''
int main(){for(unsigned failure=0;failure<4;++failure){Presenter p;
 for(unsigned i=0;i<3;++i)p.deferred_draws.push_back({h<VkCommandBuffer>(i+1),LazyDraw(i)});
 if(failure==0)Driver::fail_alloc=Driver::allocs+1;
 if(failure==1)Driver::fail_frame=Driver::frame_creates+1;
 if(failure==2)Driver::fail_begin=Driver::begins+1;
 if(failure==3)Driver::fail_end=Driver::ends+1;
 const std::array logical{h<VkCommandBuffer>(1),h<VkCommandBuffer>(2),h<VkCommandBuffer>(3)};
 auto out=ExpandGen5DrawCommands(p,logical);assert(out.valid&&out.count==6&&p.tile_wrapper_count==3);
 for(unsigned i=0;i<3;++i){assert(out.commands[i*2]==logical[i]);
  auto&c=Driver::children[out.commands[i*2+1]];assert(c.size()==1&&c[0]==p.deferred_draws[i].tile_pass.secondary);}
 Clear(p);Driver::fail_alloc=Driver::fail_frame=Driver::fail_begin=Driver::fail_end=0;
}}
''', PREAMBLE)

    def test_exhausted_or_failed_private_expansion_never_returns_empty_success(self):
        self.execute(self.adapter()+r'''
int main(){for(unsigned mode=0;mode<3;++mode){Presenter p;
 p.deferred_draws.push_back({h<VkCommandBuffer>(1),LazyDraw(0)});
 if(mode==0)p.permanently_failed=true;
 if(mode==1)p.tile_execute=nullptr;
 if(mode==2)p.tile_wrapper_count=p.tile_wrappers.size();
 const std::array logical{h<VkCommandBuffer>(1)};
 auto out=ExpandGen5DrawCommands(p,logical);assert(!out.valid&&!out.count);
 if(mode==2)p.tile_wrapper_count=0;Clear(p);
}}
''', PREAMBLE)

    def test_late_synchronous_fallback_and_every_private_failure(self):
        self.execute(r'''
int main(){auto device=h<VkDevice>(1);auto pool=h<VkCommandPool>(2);
 for(unsigned mode=0;mode<5;++mode){auto d=LazyDraw(0);
  if(mode==1)Driver::fail_alloc=Driver::allocs+1;
  if(mode==2)Driver::fail_frame=Driver::frame_creates+1;
  if(mode==3)Driver::fail_begin=Driver::begins+1;
  if(mode==4)Driver::fail_end=Driver::ends+1;
  auto ok=EnsureGen5TilePassStandalone(g_driver_dispatch,device,pool,Driver::Execute,d);
  assert(ok==(mode==0));
  if(ok){assert(d.standalone&&d.framebuffer&&Driver::children[d.standalone].size()==1);
   auto old=Driver::allocs;assert(EnsureGen5TilePassStandalone(g_driver_dispatch,device,pool,Driver::Execute,d));assert(old==Driver::allocs);}
  else assert(!d.standalone&&d.Ready());
  FreeGen5TilePassDraw(g_driver_dispatch,device,pool,d);
  assert(Driver::live.empty()&&Driver::framebuffers.empty());
  Driver::fail_alloc=Driver::fail_frame=Driver::fail_begin=Driver::fail_end=0;
 }
}
''', PREAMBLE)

    def test_actual_wiring_full_admission_late_refusal_and_original_cleanup(self):
        source=tile.SOURCE.read_text()
        graphics=support.block(source,'bool ExecuteVulkanGen5Graphics(')
        admission=graphics[graphics.index('lazy_tile_objects ='):graphics.index('result = prepare_pipeline_bundle || lazy_tile_objects')]
        for gate in ('resident_attachment_flow','tile_pass_batch','tile_execute','adopt_colors','adopt_depth',
                     'native_raster_domain','raster_stripe_diagnostic','gpu_validation_scope','Gen5CanDeferDrawRetirement',
                     'gpu_stage_probe_diagnostic','tile_oracle','render_capture','stage_timing_diagnostic',
                     'color_retile_jobs.empty()','MakeGen5TilePassKey'):
            self.assertIn(gate,admission)
        sync=graphics[graphics.index('// Older buffers have not even been submitted yet.'):]
        self.assertLess(sync.index('DrainGen5DeferredDraws'),sync.index('EnsureGen5TilePassStandalone'))
        self.assertLess(sync.index('submitted_storage[1]=tile_pass.standalone'),sync.index('SubmitCommandBuffersAndRetire'))
        self.assertIn('(!tile_pass.lazy && !RecordGen5TilePass',graphics)
        clear=support.block(source,'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        self.assertLess(clear.index('presenter.tile_wrappers[i]'),clear.index('FreeGen5TilePassDraw'))
        self.assertLess(clear.index('FreeGen5TilePassDraw'),clear.index('draw.pipeline_bundle.reset()'))

        for key in ('PrepValidate','PrepMetadata','PrepGuestBuffers','PrepImagesAttachments',
                    'BackendImagesSamplers','BackendProgramBuffers','BackendLayoutsModules',
                    'BackendVertexFetch','BackendRasterState'):
            self.assertIn('Ps5StageKey::'+key,graphics)
        self.assertIn('(void)prep_cursor.Finish();',graphics)

    def test_actual_early_prefix_and_rejected_tail_keep_all_lazy_owners(self):
        from tests.test_ps5_early_draw_submission_adapter_execution import EarlyDrawSubmissionAdapter
        fixture=EarlyDrawSubmissionAdapter()
        cpp=fixture.fixture(tile.SOURCE.read_text())+fixture.setup()+r'''
VKAPI_ATTR void VKAPI_CALL execute_lazy_tiles(VkCommandBuffer cb,uint32_t n,const VkCommandBuffer* child){
 std::vector<VkCommandBuffer> saved(child,child+n);
 ops[I(cb)].push_back([saved]{assert(inflight);for(auto c:saved)for(auto&op:ops[I(c)])op();});
}
void enqueue_lazy(Presenter&p,unsigned id){enqueue(p,id);auto&t=p.deferred_draws.back().tile_pass;
 t.lazy=true;t.pass=H<VkRenderPass>(1);t.width=960;t.height=540;t.key[0]=1;
 t.attachment_count=1;t.attachment_views[0]=H<VkImageView>(10);
 const VkCommandBufferAllocateInfo a{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,nullptr,p.command_pool,VK_COMMAND_BUFFER_LEVEL_SECONDARY,1};
 assert(vkAllocateCommandBuffers(p.device,&a,&t.secondary)==VK_SUCCESS);
 ops[I(t.secondary)]=std::move(ops[id]);assert(t.Ready()&&!t.standalone&&!t.framebuffer);
}
int main(){for(unsigned scenario=0;scenario<3;++scenario){Presenter p;setup(p);
 targets_committed=true;p.tile_pass_batch=true;p.tile_execute=execute_lazy_tiles;p.early_deferred_submit_diagnostic=true;
 for(unsigned i=0;i<8;++i)enqueue_lazy(p,200+i);expected_live_owners=8;kick(p);
 assert(p.tile_wrapper_count==1&&p.tile_batch_groups==1&&p.tile_batch_draws==8&&owners==8);
 auto first=p.tile_wrappers[0];assert(busy_ids.contains(I(first)));
 for(auto&d:p.deferred_draws)assert(!d.tile_pass.standalone);
 p.tile_pass_batch=false; // Completion of selected owners is independent of new selection.
 for(unsigned i=8;i<12;++i)enqueue_lazy(p,200+i);expected_live_owners=expected_owners=12;
 assert(!freed_ids.contains(I(first))&&p.deferred_draws.size()==12);
 if(scenario){fail_submit_at=submit_attempts+1;
  injected_submit_result=scenario==1?VK_ERROR_OUT_OF_HOST_MEMORY:VK_ERROR_DEVICE_LOST;
  if(scenario==1)drain_results={VK_SUCCESS};assert(DrainGen5DeferredDraws(p)!=VK_SUCCESS);
  assert(!owners&&busy_ids.empty());
 }else{bool witness=false;assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness));
  assert(witness&&!owners);check_published();}
 assert(!p.tile_wrapper_count&&p.deferred_draws.empty()&&freed_ids.contains(I(first)));
}}
'''
        fixture.execute(cpp,preamble='')


if __name__=='__main__':unittest.main()

"""Run actual deferred event, prefix recording, retirement and tile expansion."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests.test_ps5_pipeline_event_ordering_execution import PipelineEventOrdering
from tests.test_ps5_tile_pass_batch_execution import PREAMBLE, TilePassBatch

SOURCE = Path(__file__).resolve().parents[1]/'src/executor/ps5_desktop/vulkan_presenter.cpp'


class PendingShaderOrder(unittest.TestCase):
    execute = PipelineEventOrdering.execute

    def fixture(self):
        return PipelineEventOrdering().fixture()+r'''
void enqueue_ordered(Presenter& p,unsigned id) {
 bool prefix=RecordGen5PendingShaderOrder(p,H<VkCommandBuffer>(id));
 enqueue(p,id);CommitGen5PendingShaderOrder(p,prefix);
}
'''

    def test_actual_event_record_commit_and_real_retirement_not_extra_credit(self):
        self.execute(self.fixture()+r'''
int main(){for(bool early:{false,true})for(bool timeline:{false,true}){
 Presenter p;setup(p);recorded_barriers=executed_barriers=0;barrier_scopes.clear();
 p.resident_attachment_flow=true;p.joint_publication_diagnostic=timeline;
 p.early_deferred_submit_diagnostic=early;targets_committed=true;
 enqueue(p,200);kick(p);auto allocations=cb_creates;auto old_waits=waits+queue_idles;
 assert(OrderVulkanGen5PipelineEventLocked(p));
 assert(OrderVulkanGen5PipelineEventLocked(p));
 assert(p.pending_shader_order.Pending()&&p.deferred_draws.size()==1);
 assert(cb_creates==allocations&&!recorded_barriers&&waits+queue_idles==old_waits);
 enqueue_ordered(p,201);assert(!p.pending_shader_order.Pending());
 assert(p.deferred_draws.size()==2&&recorded_barriers==1&&p.shader_order_prefixes==1);
 assert(barrier_scopes==std::vector<VkPipelineStageFlags>({
  VK_PIPELINE_STAGE_ALL_GRAPHICS_BIT|VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT}));
 kick(p);expected_live_owners=2;drain_results={VK_SUCCESS,VK_SUCCESS};
 bool witness=false;assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness)&&witness);
 assert(executed_barriers==1&&!owners&&!inflight);check_published();
}}
''',preamble='')

    def test_unsubmitted_recording_and_rejected_submit_never_erase_dependency(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;setup(p);targets_committed=true;p.resident_attachment_flow=true;
 recorded_barriers=executed_barriers=0;enqueue(p,200);
 assert(OrderVulkanGen5PipelineEventLocked(p));
 assert(RecordGen5PendingShaderOrder(p,H<VkCommandBuffer>(199)));
 p.pending_shader_order.CommitRecorded(true,false); // Discarded private recording.
 assert(p.pending_shader_order.Pending());ops[199].clear();
 enqueue_ordered(p,201);assert(!p.pending_shader_order.Pending());
 fail_submit_at=submit_attempts+1;
 assert(DrainGen5DeferredDraws(p)!=VK_SUCCESS);
 assert(!executed_barriers&&!write_count&&!owners&&!inflight);
 // The rejected draws' original failure verdict propagates, never publication.
}
''',preamble='')

    def test_full_capacity_trailing_event_cpu_observer_and_moved_work(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned scenario=0;scenario<3;++scenario){Presenter p;setup(p);
 p.resident_attachment_flow=true;targets_committed=true;recorded_barriers=executed_barriers=0;
 if(scenario==2){g_queued_native_work_active=true;
  assert(OrderVulkanGen5PipelineEventLocked(p)&&p.pending_shader_order.Pending());
  g_queued_native_work_active=false; // Real cohort retirement has its own suite.
  assert(DrainGen5DeferredDraws(p)==VK_SUCCESS&&!p.pending_shader_order.Pending());continue;}
 unsigned count=scenario==0?16:1;
 for(unsigned i=0;i<count;++i)enqueue(p,200+i);
 assert(OrderVulkanGen5PipelineEventLocked(p)&&p.pending_shader_order.Pending());
 assert(p.deferred_draws.size()==count&&!recorded_barriers&&!waits&&!queue_idles);
 p.pending_shader_order.Retired(false);assert(p.pending_shader_order.Pending());
 expected_live_owners=count;
 assert(RetireVulkanGen5PipelineEventLocked(p));
 assert(!p.pending_shader_order.Pending()&&!owners&&!inflight&&!executed_barriers&&!write_count);
 assert(g_pending_colors.active&&g_pending_colors.dirty);
}}
''',preamble='')

    def test_tile_expansion_never_hoists_prefix_before_previous_raster(self):
        TilePassBatch().execute(support.block(SOURCE.read_text(),
            'Gen5TilePassExpansion ExpandGen5DrawCommands(')+r'''
int main(){for(bool grouping:{false,true}){Presenter p;p.tile_pass_batch=grouping;
 for(unsigned i=0;i<4;++i)p.deferred_draws.push_back({h<VkCommandBuffer>(10+i),Draw(i)});
 p.deferred_draws[2].tile_pass.shader_order_prefix=true;
 std::array commands{h<VkCommandBuffer>(10),h<VkCommandBuffer>(11),h<VkCommandBuffer>(12),h<VkCommandBuffer>(13)};
 auto out=ExpandGen5DrawCommands(p,commands);assert(out.valid);
 if(grouping){assert(out.count==6&&p.tile_batch_groups==2);
  assert(out.commands[0]==commands[0]&&out.commands[1]==commands[1]);
  assert(out.commands[2]==p.tile_wrappers[0]&&out.commands[3]==commands[2]);
  assert(out.commands[5]==p.tile_wrappers[1]);
 }else{assert(out.count==8);for(unsigned i=0;i<4;++i)assert(out.commands[2*i]==commands[i]);}
 for(size_t i=0;i<p.tile_wrapper_count;++i)vkFreeCommandBuffers(p.device,p.command_pool,1,&p.tile_wrappers[i]);
 for(auto&d:p.deferred_draws)FreeGen5TilePassDraw(g_driver_dispatch,p.device,p.command_pool,d.tile_pass);
 assert(Driver::live.empty());
}}
''', PREAMBLE)

    def test_all_guest_shader_routes_record_before_ops_commit_only_after_ownership(self):
        source=SOURCE.read_text()
        routes=('bool ExecuteVulkanGen5ComputeBuffers(', 'bool ExecuteVulkanGen5ComputeImages(',
                'bool ExecuteVulkanGen5Graphics(')

        for name in routes:
            with self.subTest(route=name):
                body=support.block(source,name)
                record=body.index('RecordGen5PendingShaderOrder(presenter, command_buffer)')
                self.assertLess(record,body.index('vkCmdDispatch(') if 'Graphics' not in name else body.index('vkCmdDraw('))
                self.assertGreater(body.rindex('CommitGen5PendingShaderOrder('),body.rindex('SubmitCommandBuffersAndRetire('))
        graphics=support.block(source,routes[2])
        self.assertIn('tile_pass.shader_order_prefix=shader_order_prefix;',graphics)


if __name__=='__main__':
    unittest.main()

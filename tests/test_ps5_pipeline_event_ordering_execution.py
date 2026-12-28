"""Execute real ordered-event FIFO, retirement and publication with Vulkan doubles."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests.test_ps5_early_draw_submission_adapter_execution import EarlyDrawSubmissionAdapter, replace_function

ROOT = Path(__file__).resolve().parents[1]


class PipelineEventOrdering(unittest.TestCase):
    execute = EarlyDrawSubmissionAdapter.execute

    def fixture(self):
        adapter = EarlyDrawSubmissionAdapter()
        text = adapter.source()
        cpp = adapter.fixture(text)
        cpp = cpp.replace('bool targets_committed{},',
            'unsigned recorded_barriers{},executed_barriers{}; std::vector<VkPipelineStageFlags> barrier_scopes; bool fail_barrier_device{}; bool targets_committed{},')
        cpp = replace_function(cpp, 'void vkCmdPipelineBarrier(', r'''
void vkCmdPipelineBarrier(VkCommandBuffer cb,VkPipelineStageFlags from,VkPipelineStageFlags to,
 VkDependencyFlags flags,uint32_t count,const VkMemoryBarrier*memory,uint32_t buffers,
 const VkBufferMemoryBarrier*,uint32_t images,const VkImageMemoryBarrier*){
 const auto shader=VK_PIPELINE_STAGE_ALL_GRAPHICS_BIT|VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT;
 if((from==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT&&to==from)||(from==shader&&to==from)){
  assert(!flags&&count==1&&!buffers&&!images&&memory);
  assert(memory->srcAccessMask==(VK_ACCESS_MEMORY_READ_BIT|VK_ACCESS_MEMORY_WRITE_BIT));
  assert(memory->dstAccessMask==memory->srcAccessMask);++recorded_barriers;barrier_scopes.push_back(from);
  ops[I(cb)].push_back([]{assert(inflight);++executed_barriers;});
 }
}''')
        allocate = support.block(cpp, 'VkResult vkAllocateCommandBuffers(')
        cpp = cpp.replace(allocate, allocate.replace(' ++cb_creates;',
            ' if(fail_barrier_device){finish_queue(VK_ERROR_DEVICE_LOST);return VK_ERROR_DEVICE_LOST;} ++cb_creates;'))



        cpp += r'''
std::atomic<bool> g_queued_native_work_active{};
bool EnsureGen5QueuedDrawCredits(Presenter&,size_t count,size_t bytes){
 return count<=Gen5DeferredDrawLimit&&bytes<=Gen5DeferredDrawBytes;
}
'''
        cpp += '\n' + '\n'.join(support.block(text, name) for name in (
            'bool RetireVulkanGen5PipelineEventLocked(', 'bool OrderVulkanGen5PipelineEventLocked(',
            'bool RecordGen5PendingShaderOrder(', 'void CommitGen5PendingShaderOrder('))
        cpp += adapter.setup()
        return cpp

    def test_legacy_scope_preserves_visibility_order_and_real_final_retirement(self):
        self.execute(self.fixture()+r'''
int main(){for(bool resident:{false})for(bool early:{false,true})for(bool timeline:{false,true}){
 Presenter p;setup(p);recorded_barriers=executed_barriers=0;barrier_scopes.clear();
 p.resident_attachment_flow=resident;p.early_deferred_submit_diagnostic=early;
 p.joint_publication_diagnostic=timeline;targets_committed=true;
 enqueue(p,200);kick(p);auto old_waits=waits+queue_idles;
 assert(OrderVulkanGen5PipelineEventLocked(p));
 VkPipelineStageFlags expected=resident?VK_PIPELINE_STAGE_ALL_GRAPHICS_BIT|VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT:
     VK_PIPELINE_STAGE_ALL_COMMANDS_BIT;
 assert(barrier_scopes==std::vector<VkPipelineStageFlags>({expected}));
 assert(owners==1&&!write_count&&!htile_count&&waits+queue_idles==old_waits);
 assert(OrderVulkanGen5PipelineEventLocked(p)&&recorded_barriers==1);
 enqueue(p,201);kick(p);expected_live_owners=2;drain_results={VK_SUCCESS,VK_SUCCESS};
 bool witness=false;assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness)&&witness);
 assert(executed_barriers==1&&!owners&&!inflight);check_published();
}}
''',preamble='')

    def test_legacy_scope_failed_setup_keeps_original_completion_fallback(self):
        self.execute(self.fixture()+r'''
int main(){for(int failure:{55,56,57,63}){
 Presenter p;setup(p);recorded_barriers=executed_barriers=0;barrier_scopes.clear();
 p.resident_attachment_flow=false;p.early_deferred_submit_diagnostic=true;
 targets_committed=true;enqueue(p,200);kick(p);expected_live_owners=1;
 mode=failure;drain_results={VK_SUCCESS};
 assert(OrderVulkanGen5PipelineEventLocked(p));
 assert(!owners&&!inflight&&p.deferred_draws.empty()&&!write_count&&!htile_count);
 assert(g_pending_colors.active&&g_pending_colors.dirty&&accepted_ids.size()==1);
 assert(waits+queue_idles==1);
}}
''',preamble='')

    def test_ordered_not_retired_until_real_observer(self):
        self.execute(self.fixture()+r'''
int main(){
 for(bool early:{false,true})for(bool timeline:{false,true}){
  Presenter p;setup(p);recorded_barriers=executed_barriers=0;fail_barrier_device=false;
  p.joint_publication_diagnostic=timeline;p.early_deferred_submit_diagnostic=early;targets_committed=true;
  enqueue(p,200);kick(p);unsigned old_waits=waits+queue_idles;
  assert(OrderVulkanGen5PipelineEventLocked(p));assert(p.deferred_draws.size()==2);
  auto barrier=I(p.deferred_draws.back().command_buffer);
  assert(barrier<200&&p.deferred_draws.back().pipeline_event_barrier);
  assert(owners==1&&waits+queue_idles==old_waits&&!write_count&&!htile_count);
  assert(g_pending_colors.active&&g_pending_colors.dirty&&recorded_barriers==1);
  assert(OrderVulkanGen5PipelineEventLocked(p)&&recorded_barriers==1); // Consecutive event.
  enqueue(p,201);kick(p);expected_live_owners=2;drain_results={VK_SUCCESS,VK_SUCCESS};
  bool witness=false;assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness)&&witness);
  assert(executed_barriers==1&&!owners&&!inflight&&busy_ids.empty());check_published();
  auto first=std::find(submitted_order.begin(),submitted_order.end(),200);
  auto middle=std::find(submitted_order.begin(),submitted_order.end(),barrier);
  auto last=std::find(submitted_order.begin(),submitted_order.end(),201);
  assert(first<middle&&middle<last&&freed_ids.contains(barrier));
 }
}
''', preamble='')

    def test_setup_failure_retains_prefix_until_real_drain(self):
        self.execute(self.fixture()+r'''
int main(){
 for(bool early:{false,true})for(int failure:{55,56,57,63}){
  Presenter p;setup(p);recorded_barriers=executed_barriers=0;fail_barrier_device=false;
  p.early_deferred_submit_diagnostic=early;targets_committed=true;
  enqueue(p,200);kick(p);expected_live_owners=1;mode=failure;drain_results={VK_SUCCESS};
  assert(OrderVulkanGen5PipelineEventLocked(p));
  assert(!owners&&!inflight&&p.deferred_draws.empty()&&!write_count&&!htile_count);
  assert(g_pending_colors.active&&g_pending_colors.dirty&&accepted_ids.size()==1);
  assert(waits+queue_idles==1); // Actual completion, not accepted-work shortcut.
 }
}
''', preamble='')

    def test_rejected_early_barrier_retries_once_in_original_order(self):
        self.execute(self.fixture()+r'''
int main(){
 Presenter p;setup(p);recorded_barriers=executed_barriers=0;fail_barrier_device=false;
 p.early_deferred_submit_diagnostic=true;targets_committed=true;
 enqueue(p,200);kick(p);enqueue(p,201); // First draw accepted, next pair will contain event.
 fail_submit_at=submit_attempts+1;
 assert(OrderVulkanGen5PipelineEventLocked(p));
 auto barrier=I(p.deferred_draws.back().command_buffer);
 assert(p.deferred_draws.size()==3&&owners==2&&busy_ids.size()==1);
 assert(!waits&&!queue_idles&&!executed_barriers&&!write_count);
 fail_submit_at=0;expected_live_owners=2;assert(DrainGen5DeferredDraws(p)==VK_SUCCESS);
 assert(submitted_order==std::vector<unsigned>({200,201,barrier}));
 assert(executed_barriers==1&&!owners&&!inflight&&freed_ids.contains(barrier));
}
''', preamble='')

    def test_capacity_empty_invalid_and_device_loss(self):
        self.execute(self.fixture()+r'''
int main(){
 for(unsigned mode_case=0;mode_case<7;++mode_case){
  Presenter p;setup(p);recorded_barriers=executed_barriers=0;fail_barrier_device=false;
  targets_committed=true;
  if(mode_case==0){assert(OrderVulkanGen5PipelineEventLocked(p));assert(!cb_creates&&!submits);continue;}
  if(mode_case==1){p.command_pool=VK_NULL_HANDLE;assert(!OrderVulkanGen5PipelineEventLocked(p));continue;}
  if(mode_case==2){p.permanently_failed=true;assert(!OrderVulkanGen5PipelineEventLocked(p));continue;}
  if(mode_case==3){p.deferred_draw_bytes=Gen5DeferredDrawBytes+1;assert(!OrderVulkanGen5PipelineEventLocked(p));continue;}
  if(mode_case==4){
   for(unsigned i=0;i<16;++i)enqueue(p,200+i);expected_live_owners=16;
   assert(OrderVulkanGen5PipelineEventLocked(p));assert(!recorded_barriers&&!owners&&waits==1);continue;
  }
  p.early_deferred_submit_diagnostic=true;enqueue(p,200);kick(p);
  if(mode_case==5)fail_barrier_device=true;
  else {enqueue(p,201);fail_submit_at=submit_attempts+1;injected_submit_result=VK_ERROR_DEVICE_LOST;}
  assert(!OrderVulkanGen5PipelineEventLocked(p));assert(p.permanently_failed&&!write_count);
  ClearGen5DeferredDrawsAfterRetirement(p);assert(!owners&&busy_ids.empty());
 }
}
''', preamble='')

    def test_exact_packet_result_and_runtime_scope(self):
        header=ROOT/'src/executor/ps5_desktop/agc_pipeline_event.h'
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+header.as_posix()+'"\n'+r'''
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){for(unsigned value=0;value<65536;++value){
 std::array<unsigned,2> packet{0xc0004600u,value};unsigned calls=0;
 auto r=ExecuteAgcPipelineOrderedEvent(true,true,packet,[&]{++calls;return true;});
 bool admitted=value==7||value==15||value==16;
 assert(r==(admitted?AgcPipelineEventResult::Ordered:AgcPipelineEventResult::LegacyPublication));
 assert(calls==admitted);assert(r!=AgcPipelineEventResult::Retired);
 assert(ExecuteAgcPipelineOrderedEvent(false,true,packet,[]{assert(false);return true;})==AgcPipelineEventResult::LegacyPublication);
 assert(ExecuteAgcPipelineOrderedEvent(true,false,packet,[]{assert(false);return true;})==AgcPipelineEventResult::LegacyPublication);
 if(admitted)assert(ExecuteAgcPipelineOrderedEvent(true,true,packet,[]{return false;})==AgcPipelineEventResult::Failed);
}}
''', preamble='')
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-pipeline-event-ordering-scoped")',runtime)
        self.assertIn('cpu-completion=not-published',runtime)
        self.assertIn('OrderVulkanGen5PipelineEvent();',runtime)


if __name__=='__main__': unittest.main()

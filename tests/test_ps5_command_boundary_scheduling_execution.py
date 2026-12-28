"""Execute the runtime's actual following-work predicate and boundary contract."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as extract
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as compiler

ROOT=Path(__file__).resolve().parents[1]


class CommandBoundary(unittest.TestCase):
    def test_only_real_accepted_following_work_can_defer_the_current_submission(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        body=r'''
#include <cassert>
#include <cstddef>
struct State {bool running{},stopping{},poisoned{};std::size_t outstanding{};};
struct {State state;State Snapshot()const{return state;}}g_gen5_command_worker;
'''+extract.block(source,'bool Gen5CommandWorkerHasFollowingWork() {')+r'''
int main(){
 for(unsigned bits=0;bits<8;++bits)for(std::size_t count=0;count<6;++count){
  g_gen5_command_worker.state={bool(bits&1),bool(bits&2),bool(bits&4),count};
  assert(Gen5CommandWorkerHasFollowingWork()==(bits==1&&count>1));
 }
}
'''
        compiler.GraphicsPipelineBundleCache.execute(self,body,'')

    def test_only_write_free_dcb_uses_following_work_and_suspend_remains_unconditional(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        start=source.index('    bool async_submission_completion{};')
        boundary=source[start:source.index('    cpu_render_decided =',start)]
        for predicate in ('queue == 0u','!has_diagnostic_flip','deferred_dma_writes.empty()',
                'deferred_data_writes.empty()','deferred_release_writes.empty()',
                'deferred_release_interrupts.empty()','Ps5AsyncSubmissionCompletionSelected()',
                '#if defined(LSX4_PS5_DRAIN_BOUNDARY_SUBMIT)',
                '!Gen5CommandWorkerHasFollowingWork()'):
            self.assertIn(predicate,boundary)
        suspend=extract.block(source,'bool ExecuteGen5SuspendPoint(')
        self.assertIn('CaptureVulkanGen5SubmissionRetirement(',suspend)
        self.assertNotIn('Gen5CommandWorkerHasFollowingWork()',suspend)


if __name__=='__main__':unittest.main()

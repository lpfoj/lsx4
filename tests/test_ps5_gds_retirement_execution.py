"""GDS publication is whole-span, fence-retired, and session-scoped."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class GdsRetirement(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_persistence_failed_retirement_partial_span_and_session_reset(self):
        header = (ROOT / 'src/executor/ps5_desktop/gen5_gds_state.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
int main(){
 using Lsx4::Ps5Desktop::Gen5GdsState;
 static_assert(Gen5GdsState::Dwords==0x3000);
 Gen5GdsState state;
 std::array<uint32_t,Gen5GdsState::Dwords> gpu{};
 gpu.front()=42;gpu.back()=0xdeadbeef;
 auto full=std::as_bytes(std::span{gpu});
 assert(!state.PublishRetired(full,false));
 assert(state.words.front()==0&&state.words.back()==0);
 assert(!state.PublishRetired(full.first(full.size()-1),true));
 assert(state.words.front()==0&&state.words.back()==0);
 assert(state.PublishRetired(full,true));
 assert(state.words.front()==42&&state.words.back()==0xdeadbeef);
 // The next dispatch consumes the prior dispatch's counter, not zeros.
 gpu=state.words;gpu.front()+=7;
 assert(state.PublishRetired(std::as_bytes(std::span{gpu}),true));
 assert(state.words.front()==49&&state.words.back()==0xdeadbeef);
 assert(!state.PublishRetired({},true)&&state.words.front()==49);
 state={};assert(state.words.front()==0&&state.words.back()==0);
}
''')

    def test_both_compute_routes_bind_persist_and_barrier_before_retire(self):
        source = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(encoding='utf-8')
        for name in ('ExecuteVulkanGen5ComputeBuffers', 'ExecuteVulkanGen5ComputeImages'):
            body = execution.block(source, 'bool ' + name + '(')
            self.assertIn('binding.kind == 14u', body)
            self.assertIn('presenter.gds.words.data()', body)
            barrier = body.index('&gds_host_barrier')
            retire = body.index('SubmitCommandBuffersAndRetire', barrier)
            publish = body.index('presenter.gds.PublishRetired', retire)
            self.assertLess(barrier, retire)
            self.assertLess(retire, publish)
            self.assertIn('VK_ACCESS_SHADER_WRITE_BIT, VK_ACCESS_HOST_READ_BIT', body)
            self.assertIn('if (result != VK_SUCCESS)', body[retire:publish])
        images = execution.block(source, 'bool ExecuteVulkanGen5ComputeImages(')
        self.assertIn('if (coalesce_stages || needs_gds)', images)

        graphics = execution.block(source, 'bool ExecuteVulkanGen5Graphics(')
        self.assertNotIn('binding.kind == 14u', graphics)
        self.assertIn('presenter = {};', execution.block(source, 'void DestroyPresenter('))


if __name__ == '__main__':
    unittest.main()

"""Native retirement-point sampling must not collapse into publication time."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class ReleaseTimestamp(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_counter_units_and_sampling_before_deferred_publication(self):
        header = (ROOT/'src/executor/ps5_desktop/agc_release_timestamp.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <limits>
using namespace Lsx4::Ps5Desktop;
int main() {
 uint64_t now=0; unsigned samples=0;
 auto clock=[&] { ++samples; return now; };
 auto begin=CaptureAgcReleaseTimestamp(true,3,clock);
 assert(begin.has_value() && *begin==0); // zero is valid, not "uncaptured"
 now=1250000000;
 auto end=CaptureAgcReleaseTimestamp(true,3,clock);
 assert(*end-*begin==125000000); // real elapsed 1.25 s, not submit-end delta
 now=9000000000;
 const auto published_begin=begin ? *begin : clock();
 const auto published_end=end ? *end : clock();
 assert(samples==2 && published_begin==0 && published_end==125000000);
 for(bool native: {false,true})for(uint32_t selector=0;selector<8;++selector) {
   unsigned before=samples;
   auto result=CaptureAgcReleaseTimestamp(native,selector,clock);
   assert(result.has_value()==(native && selector==3));
   assert(samples-before==unsigned(native && selector==3));
 }
 now=std::numeric_limits<uint64_t>::max();
 assert(*CaptureAgcReleaseTimestamp(true,3,clock)==now/10); // no multiply overflow
 now=19; assert(*CaptureAgcReleaseTimestamp(true,3,clock)==1);
}
''')

    def test_native_sampling_does_not_publish_early_or_change_global_clock(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        body=execution.block(source,'bool TryAgcDriverSubmitDcb(')
        capture=body[body.index('const auto apply_release_mem ='):body.index('if (managed_readback_batching &&\n            opcode == AgcItNop')]
        self.assertIn('native_queue, data_selection',capture)
        self.assertIn('duration_cast<std::chrono::nanoseconds>',capture)
        self.assertNotIn('TryWriteGuest',capture)
        publication=body[body.index('for (const auto& write : deferred_release_writes)'):]
        self.assertIn('write.captured_timestamp ? *write.captured_timestamp',publication)
        self.assertIn('TryWriteGuestValue(',publication)
        self.assertLess(body.index('cpu_render_finished'),body.index('for (const auto& write : deferred_release_writes)'))
        self.assertIn('submit_retirement_serial',publication)

if __name__=='__main__': unittest.main()

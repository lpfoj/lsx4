"""Bounded, opt-in parser observation, no extra guest reads or mutations."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class CommandCapture(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_disabled_collision_and_bounds(self):
        header = (ROOT/'src/executor/ps5_desktop/agc_command_capture.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <array>
#include <iterator>
using namespace Lsx4::Ps5Desktop;
int main() {
 std::filesystem::create_directory("capture");
 AgcCommandCapture disabled("capture",12);
 assert(!disabled.Enabled());
 std::array<uint32_t,256> ops{};std::array<uint32_t,64> nops{};
 ops[0x24]=2;ops[0x2d]=3;nops[0x18]=1;
 disabled.Summary(0,50,3,ops,nops);disabled.Draw("vs=7");
 assert(!std::filesystem::exists("capture/ps5-command-captures"));
 std::ofstream("capture/diag-ps5-render-capture").put('1');
 AgcCommandCapture active("capture",12);assert(active.Enabled());
 AgcCommandCapture collision("capture",12);assert(!collision.Enabled());
 for(unsigned i=0;i<150;++i)active.Summary(0,50,3,ops,nops);
 for(unsigned i=0;i<300;++i){active.Draw(std::to_string(i));active.Draw(std::to_string(i));}
 std::ifstream in("capture/ps5-command-captures/12/events.log");
 std::string line;unsigned count=0;bool observed=false;
 while(std::getline(in,line)) {++count; observed|=line.find("24:2,2d:3,")!=std::string::npos;}
 assert(count==384 && observed);
 assert(ops[0x24]==2 && ops[0x2d]==3 && nops[0x18]==1);
}
''')

    def test_observation_does_not_read_or_mutate_guest(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        body=execution.block(source,'bool TryAgcDriverSubmitDcb(')
        capture=body[body.index('if (native_queue && command_capture.Enabled())'):]
        capture=capture[:capture.index('#endif')]
        self.assertNotIn('TryReadGuest',capture)
        self.assertNotIn('TryWriteGuest',capture)
        self.assertIn('command_capture.Draw(observed.str())',capture)
        self.assertIn('queue, dword_count, parsed_draw_count, opcode_counts, nop_register_counts',body)
        self.assertLess(body.index('submit_lock{g_agc_submit_mutex}'),body.index('AgcCommandCapture command_capture'))

if __name__=='__main__': unittest.main()

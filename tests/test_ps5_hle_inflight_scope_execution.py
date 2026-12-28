"""Execute the actual optional diagnostic scope, not the HLE implementation."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()


class HleInflightScope(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def fixture(self, selected, opt_in):
        return f'#define SELECTED {int(selected)}\n#define OPT_IN {int(opt_in)}\n' + r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <stdexcept>
unsigned tids{},clocks{},dumps{},marker_reads{},logs{};
constexpr int ANDROID_LOG_INFO=1;
template<class...T>int __android_log_print(T...){++logs;return 0;}
int gettid(){++tids;return 71;}
std::int64_t InFlightHleNowMs(){++clocks;return 456;}
void DumpInFlightHle(){++dumps;}
namespace Lsx4::Ps5Desktop {
bool Ps5ClaudeHotPathSelected(){return SELECTED;}
bool Ps5TitleScopedDiagnosticEnabled(const char*name){++marker_reads;
 assert(!std::strcmp(name,"diag-ps5-hle-inflight-scoped"));return OPT_IN;}
}
namespace Lsx4::Translation {
struct HleBridgeRequest {std::uint64_t function=123,guest_stack=456;
 std::array<std::uint64_t,6>integer_arguments{1,2,3,4,5,6};};
}
''' + support.block(SOURCE, 'struct InFlightHleSlot {') + r''';
std::array<InFlightHleSlot,32>g_in_flight_hle;
std::atomic<unsigned>g_in_flight_hle_slots{};
''' + support.block(SOURCE, 'class InFlightHleScope {') + ';\n'

    def test_selected_off_has_no_per_call_diagnostic_work(self):
        self.execute(self.fixture(True, False)+r'''
int main(){Lsx4::Translation::HleBridgeRequest r;
 for(unsigned i=0;i<10000;++i){InFlightHleScope a{r};InFlightHleScope b{r};}
 assert(!tids&&!clocks&&!dumps&&!g_in_flight_hle_slots&&marker_reads==1&&logs==1);
}
''')

    def test_selected_opt_in_keeps_nested_and_exception_cleanup(self):
        self.execute(self.fixture(True, True)+r'''
int main(){Lsx4::Translation::HleBridgeRequest r;
 {InFlightHleScope a{r};assert(g_in_flight_hle[0].thunk==123&&g_in_flight_hle[0].depth==1);
  try{InFlightHleScope b{r};assert(g_in_flight_hle[0].depth==2);throw std::runtime_error("test");}
  catch(const std::runtime_error&){}assert(g_in_flight_hle[0].depth==1&&g_in_flight_hle[0].thunk==123);}
 assert(!g_in_flight_hle[0].thunk&&!g_in_flight_hle[0].depth);
 assert(tids==1&&clocks==1&&dumps==2&&marker_reads==1&&logs==1);
}
''')

    def test_unselected_keeps_original_diagnostics(self):
        self.execute(self.fixture(False, False)+r'''
int main(){Lsx4::Translation::HleBridgeRequest r;
 {InFlightHleScope a{r};assert(g_in_flight_hle[0].thunk==r.function);}
 assert(tids==1&&clocks==1&&dumps==1&&!marker_reads&&!logs);
 assert(!g_in_flight_hle[0].thunk&&!g_in_flight_hle[0].depth);
}
''')


if __name__ == '__main__':
    unittest.main()

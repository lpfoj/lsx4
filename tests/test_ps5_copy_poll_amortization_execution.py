"""Polling policy only; guest copy/permission/lease code remains unchanged."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]


class CopyPollAmortization(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_clock_poll_bound_new_threads_and_diagnostic_disable(self):
        body=support.block((ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(),
                           'bool GuestCopyLeaseEnabled()')
        self.assertEqual(body.count('std::chrono::steady_clock::now()'),1)
        body=body.replace('std::chrono::steady_clock::now()','FakeNow()')
        self.execute(r'''
#define __ANDROID__ 1
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <thread>
constexpr int F_OK=0;
std::atomic<int64_t> now_ms{};std::atomic<unsigned> clocks{},accesses{};
bool selected{},locked{};
auto FakeNow(){++clocks;return std::chrono::steady_clock::time_point(std::chrono::milliseconds(now_ms.load()));}
int access(const char*path,int){assert(std::strstr(path,"claude-ps5-locked-guest-copy"));++accesses;return locked?0:-1;}
namespace Lsx4::Ps5Desktop {bool Ps5TitleScopedDiagnosticEnabled(const char*name){
 assert(std::strcmp(name,"diag-ps5-amortized-copy-poll-scoped")==0);return selected;}}
''' + body + r'''
int main(){for(unsigned i=0;i<64;++i)assert(GuestCopyLeaseEnabled());
 assert(clocks==64&&accesses==1); // Default policy remains per-call polling.
 selected=true;now_ms=2001;assert(GuestCopyLeaseEnabled());auto before=clocks.load();
 for(unsigned i=0;i<63;++i)assert(GuestCopyLeaseEnabled());assert(clocks==before);
 assert(GuestCopyLeaseEnabled()&&clocks==before+1);
 before=clocks;std::thread a([]{assert(GuestCopyLeaseEnabled());});a.join();
 std::thread b([]{assert(GuestCopyLeaseEnabled());});b.join();assert(clocks==before+2);
 now_ms=4002;locked=true;
 for(unsigned i=0;i<64;++i)(void)GuestCopyLeaseEnabled();
 assert(!GuestCopyLeaseEnabled()); // No later than deadline plus 63 calls per thread.
 now_ms=6003;locked=false;selected=false;
 for(unsigned i=0;i<64;++i)(void)GuestCopyLeaseEnabled();
 before=clocks;assert(GuestCopyLeaseEnabled());assert(GuestCopyLeaseEnabled());assert(clocks==before+2);
}
''')


if __name__=='__main__':unittest.main()

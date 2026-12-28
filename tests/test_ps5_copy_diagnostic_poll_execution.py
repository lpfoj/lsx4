"""Execute the real diagnostic poll with deterministic clock/marker doubles."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class CopyDiagnosticPoll(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_poll_budget_scoping_locked_control_and_new_threads(self):
        text = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        function = execution.block(text, 'bool GuestCopyLeaseEnabled(')
        clock = ('std::chrono::duration_cast<std::chrono::milliseconds>(\n'
                 '        std::chrono::steady_clock::now().time_since_epoch()).count()')
        self.assertEqual(function.count(clock), 1)
        function = function.replace(clock, 'FakeNow()')
        self.execute(r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <thread>
#define __ANDROID__ 1
#define F_OK 0
std::atomic<int64_t> now=0;
std::atomic<unsigned> clocks=0, accesses=0, scopes=0;
std::atomic<bool> scoped=false, locked=false;
int64_t FakeNow(){++clocks;return now.load();}
int access(const char* name,int){
 assert(std::strstr(name,"claude-ps5-locked-guest-copy"));++accesses;
 return locked.load()?0:-1;
}
namespace Lsx4::Ps5Desktop {
bool Ps5TitleScopedDiagnosticEnabled(const char* name){
 assert(std::strcmp(name,"diag-ps5-amortized-copy-poll-scoped")==0);
 ++scopes;return scoped.load();
}}
''' + function + r'''
int main(){
 // Default route is unchanged: every call asks the clock, not the filesystem.
 for(unsigned i=0;i<100;++i)assert(GuestCopyLeaseEnabled());
 assert(clocks==100 && accesses==1 && scopes==1);
 // Wrong-title/empty/absent selector is false (parser independently covered).
 now=2000;assert(GuestCopyLeaseEnabled());assert(scopes==2);
 scoped=true;now=4000;assert(GuestCopyLeaseEnabled());
 auto c=clocks.load(),a=accesses.load();
 for(unsigned i=0;i<65536;++i)assert(GuestCopyLeaseEnabled());
 assert(clocks-c==1024 && accesses==a); // 64:1 clock queries, same answers.
 // Locked diagnostic control still takes effect within the documented bound.
 locked=true;now=6000;
 for(unsigned i=0;i<64;++i)(void)GuestCopyLeaseEnabled();
 assert(!GuestCopyLeaseEnabled());
 // A new thread polls immediately, observes the shared locked state.
 c=clocks.load();std::thread first([]{assert(!GuestCopyLeaseEnabled());});first.join();
 assert(clocks==c+1);
 locked=false;now=8000;
 for(unsigned i=0;i<64;++i)(void)GuestCopyLeaseEnabled();
 assert(GuestCopyLeaseEnabled());
 // Parked selector returns to the original per-call clock path.
 scoped=false;now=10000;
 for(unsigned i=0;i<64;++i)(void)GuestCopyLeaseEnabled();
 c=clocks.load();
 for(unsigned i=0;i<100;++i)assert(GuestCopyLeaseEnabled());
 assert(clocks==c+100);
 // Epoch is shared but budgets are thread-owned: no cross-thread countdown race.
 scoped=true;now=12000;assert(GuestCopyLeaseEnabled());c=clocks.load();
 auto worker=[]{for(unsigned i=0;i<6400;++i)assert(GuestCopyLeaseEnabled());};
 std::thread x(worker),y(worker);x.join();y.join();assert(clocks==c+200);
}
''')


if __name__ == '__main__':
    unittest.main()

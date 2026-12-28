"""Execute exact-address, exact-count parking including collisions and races."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
PRE = '#include "' + (ROOT/'src/executor/ps5_desktop/ps5_address_wait_queue.h').as_posix() + '"\n' + r'''
#include <atomic>
#include <cassert>
#include <thread>
#include <vector>
using Q=Lsx4::Ps5Desktop::Ps5AddressWaitQueue;
using namespace std::chrono_literals;
void until(auto predicate) {
 auto end=Q::Clock::now()+2s;
 while(!predicate()) {assert(Q::Clock::now()<end); std::this_thread::yield();}
}
auto spawn(Q&q,uint64_t addr,uint64_t tid,std::atomic<unsigned>&done) {
 return std::thread([&q,addr,tid,&done]{auto end=Q::Clock::now()+1s;
  assert(!q.Wait(addr,tid,7,Q::Clock::time_point::max(),end,[]{return 7;},[]{return false;})); ++done;});
}
'''


class AddressWaitQueueExecution(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_observer_uses_only_original_loads_and_does_not_change_results(self):
        self.execute(PRE+r'''
int main(){Q q;Q::Observation o;auto now=Q::Clock::now();unsigned reads{};
 auto changed=[&]{++reads;return 8;};
 assert(!q.Wait(1,1,7,now+1s,now+1s,changed,[]{return false;},&o));
 assert(reads==1&&o.reason==Q::WaitExit::Mismatch&&o.last_value==8&&!o.parks);
 reads=0;auto same=[&]{++reads;return 7;};
 assert(q.Wait(1,1,7,now-1ms,now+1s,same,[]{return false;},&o));
 assert(reads==2&&o.reason==Q::WaitExit::Deadline&&!o.parks);
 assert(!q.Wait(1,1,7,now+1s,now+1s,same,[]{return true;},&o));
 assert(o.reason==Q::WaitExit::Interrupted&&!o.parks);
 now=Q::Clock::now();reads=0;
 assert(!q.Wait(1,1,7,now+1s,now+5ms,same,[]{return false;},&o));
 assert(o.reason==Q::WaitExit::Slice&&o.parks>=1&&reads==o.parks+1);
 std::atomic<unsigned>done{};
 std::thread w([&]{auto end=Q::Clock::now()+1s;
  assert(!q.Wait(0x1000,1,7,end,end,[]{return 7;},[]{return false;},&o));++done;});
 until([&]{return q.Snapshot().active==1;});assert(q.Wake(0x1000,1)==1);
 w.join();assert(done==1&&o.reason==Q::WaitExit::Notified&&o.parks>=1);
 assert(q.Snapshot().active==0);
}
''')

    def test_zero_one_all_and_no_stale_registration(self):
        self.execute(PRE+r'''
int main(){Q q;std::atomic<unsigned>done{};
 auto a=spawn(q,0x1000,1,done),b=spawn(q,0x1000,2,done),c=spawn(q,0x1000,3,done);
 until([&]{return q.Snapshot().active==3;});
 assert(q.Wake(0x1000,0)==0); assert(q.Snapshot().active==3);
 assert(q.Wake(0x1000,1)==1); until([&]{return done==1;});
 assert(q.Snapshot().active==2); assert(q.Wake(0x1000,UINT64_MAX)==2);
 a.join();b.join();c.join();assert(done==3&&q.Snapshot().active==0);
 assert(q.Wake(0x1000,1)==0);auto s=q.Snapshot();assert(s.selected==3&&s.requested_zero==1);
}
''')

    def test_same_hash_different_addresses_and_target_interrupt(self):
        self.execute(PRE+r'''
int main(){Q q;std::atomic<unsigned>done{};uint64_t a=0x1000,b=a+8;
 auto hash=[](uint64_t n){return ((n>>3)*UINT64_C(0x9e3779b97f4a7c15))>>58;};
 while(hash(a)!=hash(b))b+=8;
 auto x=spawn(q,a,11,done),y=spawn(q,b,22,done);
 until([&]{return q.Snapshot().active==2;});
 assert(q.Wake(a,100)==1);until([&]{return done==1;});assert(q.Snapshot().active==1);
 assert(q.Snapshot().other_address==1);q.InterruptThread(11);assert(q.Snapshot().active==1);
 q.InterruptThread(22);x.join();y.join();assert(done==2&&q.Snapshot().active==0);
}
''')

    def test_timeout_changed_value_pending_interrupt_and_shutdown(self):
        self.execute(PRE+r'''
int main(){Q q;auto now=Q::Clock::now();
 assert(!q.Wait(1,1,7,now-1ms,now+10ms,[]{return 8;},[]{return false;}));
 assert(q.Wait(1,1,7,now-1ms,now+10ms,[]{return 7;},[]{return false;}));
 assert(!q.Wait(1,1,7,now+1s,now+1s,[]{return 7;},[]{return true;}));
 assert(q.Snapshot().active==0);std::atomic<unsigned>done{};
 auto a=spawn(q,0x1000,1,done),b=spawn(q,0x2000,2,done);
 until([&]{return q.Snapshot().active==2;});q.WakeAll();a.join();b.join();assert(done==2);
}
''')

    def test_compare_registration_wake_race_has_no_lost_notification(self):
        self.execute(PRE+r'''
int main(){Q q;for(unsigned i=0;i<300;i++){
 std::atomic<uint64_t>word{7};std::atomic<bool>go{};
 std::thread waiter([&]{while(!go)std::this_thread::yield();auto until=Q::Clock::now()+500ms;
  assert(!q.Wait(0x1000,1,7,until,until,[&]{return word.load();},[]{return false;}));});
 go=true;word.store(8);q.Wake(0x1000,1);waiter.join();assert(q.Snapshot().active==0);
}}
''')


if __name__ == '__main__':
    unittest.main()

"""Execute PS5 waiter ownership and real HLE wait/signal lifecycle."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT/'src/executor/ps5_desktop/condition_wake_queue.h').as_posix()

class ConditionWake(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_reenter_cannot_consume_another_waiters_broadcast(self):
        self.execute('#include "'+HEADER+'"\n'+r'''
int main() {
 using Q=Lsx4::Ps5Desktop::ConditionWakeQueue;
 // Former aggregate-counter interleaving: A consumes its token, reenters,
 // consumes B's remaining token, leaving B blocked forever.
 unsigned old_pending=2;
 --old_pending; --old_pending; assert(old_pending==0);
 for(unsigned repeat=0;repeat<10000;++repeat) {
  Q q; Q::Waiter a,b,c;
  assert(!q.Signal(false)); q.Enroll(a); q.Enroll(b);
  assert(q.Signal(true) && q.Pending()==2);
  q.Remove(a); q.Enroll(a); q.Enroll(c);
  assert(!a.signaled && b.signaled && !c.signaled && q.Pending()==1);
  // A new signal targets an unsignaled existing waiter, not already selected B.
  assert(q.Signal(false)); assert(a.signaled && !c.signaled);
  q.Remove(b); q.Remove(a); // head then middle unlink
  assert(q.Waiting()==1 && q.Pending()==0);
  q.Remove(c); // timeout without a notification must not leave a stale token
  assert(q.Waiting()==0 && q.Pending()==0 && !q.Signal(true));
  q.Enroll(c); assert(!c.signaled); q.Signal(false); q.Remove(c);
  q.Enroll(a); q.Enroll(b); q.Enroll(c);
  q.Remove(b); q.Remove(c); q.Remove(a); // middle/tail/head removal
  assert(q.Waiting()==0 && q.Pending()==0);
 }
}
''')

    def test_production_hle_signal_broadcast_timeout_and_shutdown(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        condition=execution.block(source,'struct GuestConditionVariable {')+';'
        find=execution.block(source,'std::shared_ptr<GuestConditionVariable>\nFindOrCreateGuestConditionVariable(')
        reacquire=execution.block(source,'bool ReacquireGuestMutex(')
        operation=execution.block(source,'bool TryGuestConditionVariableOperation(')
        self.assertNotIn('condition->pending_signals',operation)
        self.assertIn('!waiter.signaled',operation)
        self.assertIn('condition->wake_queue.Remove(waiter)',operation)
        self.execute('#include "'+HEADER+'"\n'+r'''
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string_view>
#include <thread>
#include <unordered_map>
namespace Lsx4::Translation { struct HleBridgeRequest {uint64_t integer_arguments[6]{};}; }
struct GuestMutex {std::recursive_timed_mutex mutex;};
'''+condition+r'''
struct {std::mutex mutex;std::atomic<bool> shutdown_requested{false};
 std::unordered_map<uint64_t,std::shared_ptr<GuestConditionVariable>> guest_condition_variables;
} g_runtime;
auto gm=std::make_shared<GuestMutex>();
auto FindOrCreateGuestMutex(uint64_t address){return address?gm:std::shared_ptr<GuestMutex>{};}
uint64_t OrbisError(uint32_t x){return uint64_t(int64_t(int32_t(x)));}
void CompletePs5GuestExecution(int){}
struct Ps5WaitProbe {template<class...T> Ps5WaitProbe(T&&...){}
 void StillBlocked(uint32_t,uint32_t)const{}};
'''+find+reacquire+operation+r'''
using namespace std::chrono_literals;
using Req=Lsx4::Translation::HleBridgeRequest;
uint64_t op(std::string_view name,Req req){uint64_t r=99;assert(TryGuestConditionVariableOperation(name,req,r));return r;}
int main(){
 Req req{{1,2,5000}};auto cond=FindOrCreateGuestConditionVariable(1);
 assert(op("kDh-NfxgMtE",req)==0); // signal without enrolled waiters isn't remembered
 auto wait_count=[&](unsigned wanted){
  auto end=std::chrono::steady_clock::now()+2s;
  for(;;){{std::lock_guard lock(cond->mutex);if(cond->wake_queue.Waiting()==wanted)return;}
   assert(std::chrono::steady_clock::now()<end);std::this_thread::yield();}
 };
 std::atomic<unsigned> done{0};
 auto worker=[&]{gm->mutex.lock();assert(op("WKAXJ4XBPQ4",req)==0);
   // Production shutdown abandons guest execution rather than reacquiring.
   if(!g_runtime.shutdown_requested.load())gm->mutex.unlock();++done;};
 std::thread a(worker),b(worker);wait_count(2);
 assert(op("g+PZd2hiacg",req)==OrbisError(0x80020010));
 assert(op("kDh-NfxgMtE",req)==0);wait_count(1);
 assert(op("JGgj7Uvrl+A",req)==0);a.join();b.join();assert(done==2);
 gm->mutex.lock();assert(op("BmMjYxmew1w",req)==OrbisError(0x8002003c));gm->mutex.unlock();
 wait_count(0);assert(cond->wake_queue.Pending()==0);
 std::thread stopped(worker);wait_count(1);g_runtime.shutdown_requested=true;
 stopped.join();assert(done==3);wait_count(0);
 assert(op("g+PZd2hiacg",req)==0);
 assert(!g_runtime.guest_condition_variables.contains(1));
}
''')
        self.assertNotIn('condition_wake_queue.h',(ROOT/'src/executor/native_runtime_api.cpp').read_text())

if __name__=='__main__':unittest.main()

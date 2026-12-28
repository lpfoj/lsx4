"""Execute PS5 entry leases and reset drainage with real host threads."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5ExecutionLifetime(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_external_nested_execution_drains_before_reset_cleanup(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        lease = execution.block(source, 'class Ps5ExecutionLease {') + ';'
        reset = execution.block(source, 'extern "C" void executor_lsx4_ps5_runtime_reset()')
        wait = execution.block(reset, '    {\n        std::unique_lock lock{g_runtime.mutex};')
        prefix = reset[:reset.index('    bool had_runtime_session')]
        prefix += '    unsafe_cleanup_reached = true;\n}'
        self.assertLess(reset.index('executions_drained.wait'), reset.index('RestorePs5DiagnosticFaultHandlers'))
        self.assertLess(reset.index('executions_drained.wait'), reset.index('programs = std::move'))
        self.assertLess(reset.index('UnloadNextGenExecutable'), reset.index('rebind_poisoned.store(false'))
        unload = execution.block(source, 'extern "C" int executor_lsx4_ps5_runtime_unload_eboot(')
        self.assertLess(unload.index('executions_drained.wait'), unload.index('images.push_back'))
        execute = execution.block(source, 'extern "C" int executor_lsx4_ps5_runtime_execute(')
        self.assertLess(execute.index('execution_lease.EnterLocked()'), execute.index('ExecutePs5FexGuest('))
        self.assertLess(execute.index('execution_lease.EnterLocked()'), execute.index('Translation::ExecuteGuest('))
        self.execute(r'''
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <future>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
struct {
 std::mutex mutex;
 std::condition_variable executions_drained;
 size_t active_executions{};
 std::atomic<bool> shutdown_requested{};
} g_runtime;
thread_local size_t g_ps5_execution_depth{};
bool unsafe_cleanup_reached=false;
unsigned apr_shutdown_calls=0;
std::string status;
void ClearRuntimePauseForShutdown(){}
void ShutdownAprEngine(){++apr_shutdown_calls;}
void SetRuntimeStatus(std::string s){status=std::move(s);}
LEASE
RESET_PREFIX
void WaitForDrain(){WAIT}
int main(){
 using namespace std::chrono_literals;
 { Ps5ExecutionLease inactive; }
 assert(g_runtime.active_executions==0 && g_ps5_execution_depth==0);
 {
  Ps5ExecutionLease outer;
  {std::lock_guard lock{g_runtime.mutex};outer.EnterLocked();}
  assert(g_runtime.active_executions==1 && g_ps5_execution_depth==1);
  try {
   Ps5ExecutionLease nested;
   {std::lock_guard lock{g_runtime.mutex};nested.EnterLocked();}
   assert(g_runtime.active_executions==2 && g_ps5_execution_depth==2);
   throw std::runtime_error("guest failure");
  } catch (const std::runtime_error&) {}
  assert(g_runtime.active_executions==1 && g_ps5_execution_depth==1);
  executor_lsx4_ps5_runtime_reset();
  assert(g_runtime.shutdown_requested && !unsafe_cleanup_reached && apr_shutdown_calls==0);
  assert(!status.empty());
 }
 assert(g_runtime.active_executions==0 && g_ps5_execution_depth==0);
 // External execute caller is intentionally NOT in guest_host_threads.
 std::promise<void> admitted, release;
 auto release_future=release.get_future();
 std::thread external([&]{
  Ps5ExecutionLease entry;
  {std::lock_guard lock{g_runtime.mutex};entry.EnterLocked();}
  admitted.set_value();
  release_future.wait();
 });
 admitted.get_future().wait();
 std::promise<void> drain_entered;
 auto drained=std::async(std::launch::async,[&]{drain_entered.set_value();WaitForDrain();});
 drain_entered.get_future().wait();
 assert(drained.wait_for(50ms)==std::future_status::timeout);
 release.set_value();external.join();
 assert(drained.wait_for(2s)==std::future_status::ready);drained.get();
 assert(g_runtime.active_executions==0);
 executor_lsx4_ps5_runtime_reset();
 assert(unsafe_cleanup_reached && apr_shutdown_calls==1); // external reset may proceed after quiescence
}
'''.replace('LEASE', lease).replace('RESET_PREFIX', prefix).replace('WAIT', wait))


if __name__ == '__main__':
    unittest.main()

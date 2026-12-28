"""Execute production queue parking, including final CPU publication ordering."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_pm4_host_completion_order_execution import extract
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
CPP = ROOT / 'funnel-arm/src/video_core/amdgpu/liverpool.cpp'
HEADER = ROOT / 'funnel-arm/src/video_core/amdgpu/liverpool.h'


class ParkedHostWait(unittest.TestCase):
    def test_production_queue_and_publication(self):
        source = CPP.read_text()
        code = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <cstdint>
#include <functional>
#include <map>
#include <stdexcept>
#include <vector>
using u32=uint32_t; using u64=uint64_t;
#define ASSERT(x) do {if(!(x)) throw std::runtime_error(#x);} while(0)
#define ANDROID_LOG_INFO 0
template<typename... T> void __android_log_print(T...){}
bool enabled=false;
bool ExecutorParkedPm4HostWaitEnabled(){return enabled;}
bool ExecutorDependencyOnlyHostFlushEnabled(){return false;}
struct Scheduler {
 std::map<u64,std::vector<std::function<void()>>> outstanding;
 std::vector<u64> waits;
 u64 CurrentTick(){return 20;}
 bool HasRetirementOperationsThrough(u64 tick){
  return !outstanding.empty() && outstanding.begin()->first<=tick;
 }
 void WaitRetirement(u64 tick){
  waits.push_back(tick);
  while(HasRetirementOperationsThrough(tick)){
   auto it=outstanding.begin();
   // Keep current callback accounted while it is executing.
   for(auto& fn:it->second) fn();
   outstanding.erase(it);
  }
 }
};
struct Rasterizer { Scheduler s; Scheduler& GetScheduler(){return s;} };
struct Liverpool {
 static constexpr u32 NumTotalQueues=57;
 std::array<u64,57> executor_pm4_host_completion_ticks{};
 std::array<bool,57> executor_pm4_gds_cp_sync_pending{};
 std::array<u64,57> executor_parked_pm4_host_wait_ticks{};
 u64 executor_parked_pm4_host_wait_mask=0, executor_parked_memory_wait_mask=0;
 std::atomic<u64> submit_ready_mask{};
 bool terminal=false; u32 flushes=0;
 Rasterizer r; Rasterizer* rasterizer=&r;
 std::map<u64,std::vector<std::function<void()>>> pending;
 bool IsRendererTerminal(){return terminal;}
 void PublishGpuCompletionBatchForExecutor(){
  for(auto& [tick, fns]:pending) for(auto& fn:fns) r.s.outstanding[tick].push_back(fn);
  pending.clear();
 }
 void FlushGpuCompletionBatchForExecutor(bool force,bool wait){
  ASSERT(force&&wait); ++flushes; PublishGpuCompletionBatchForExecutor();
 }
 bool ParkPm4HostWaitForExecutor(u32);
 void ReleaseParkedPm4HostWaitForExecutor(u32);
 void RefreshParkedPm4HostWaitsForExecutor();
 void WaitOldestParkedPm4HostWaitForExecutor();
 void SynchronizePm4HostAccessForExecutor(u32);
''' + extract(HEADER.read_text(), 'u64 ParkedQueueMaskForExecutor() const') + '\n};\n'
        for sig in ('bool Liverpool::ParkPm4HostWaitForExecutor(',
                    'void Liverpool::ReleaseParkedPm4HostWaitForExecutor(',
                    'void Liverpool::RefreshParkedPm4HostWaitsForExecutor(',
                    'void Liverpool::WaitOldestParkedPm4HostWaitForExecutor(',
                    'void Liverpool::SynchronizePm4HostAccessForExecutor('):
            code += extract(source, sig) + '\n'
        code += r'''
int main(){
 Liverpool p; int label=0, later=0;
 p.executor_pm4_host_completion_ticks[0]=7;
 p.executor_pm4_gds_cp_sync_pending[0]=true;
 p.pending[7].push_back([&]{label=7;});
 p.submit_ready_mask=3;
 ASSERT(!p.ParkPm4HostWaitForExecutor(0)); ASSERT(p.flushes==0);
 enabled=true;
 ASSERT(p.ParkPm4HostWaitForExecutor(0)); ASSERT(p.flushes==1);
 ASSERT(label==0 && p.r.s.waits.empty());
 ASSERT((p.submit_ready_mask & ~p.ParkedQueueMaskForExecutor())==2);
 // A producer appending to the blocked queue cannot unpark its active head.
 p.submit_ready_mask.fetch_or(1);
 ASSERT((p.submit_ready_mask & ~p.ParkedQueueMaskForExecutor())==2);
 // Last compute queue is independently parked on an older dependency.
 p.executor_pm4_host_completion_ticks[56]=4;
 p.pending[4].push_back([&]{
  later=4; p.RefreshParkedPm4HostWaitsForExecutor();
  ASSERT(p.executor_parked_pm4_host_wait_mask & (u64{1}<<56));
 });
 ASSERT(p.ParkPm4HostWaitForExecutor(56));
 p.executor_parked_memory_wait_mask=2;
 ASSERT((p.submit_ready_mask & ~p.ParkedQueueMaskForExecutor())==0);
 p.WaitOldestParkedPm4HostWaitForExecutor();
 ASSERT(p.r.s.waits==std::vector<u64>{4});
 ASSERT(later==4 && label==0);
 ASSERT(p.executor_parked_pm4_host_wait_mask==1);
 ASSERT(p.executor_pm4_host_completion_ticks[56]==4);
 ASSERT((p.submit_ready_mask & ~p.ParkedQueueMaskForExecutor())==(u64{1}<<56));
 // The normal final barrier consumes the obligation, never the parking helper.
 p.SynchronizePm4HostAccessForExecutor(56);
 ASSERT(p.executor_pm4_host_completion_ticks[56]==0);
 p.WaitOldestParkedPm4HostWaitForExecutor(); ASSERT(label==7);
 ASSERT(p.executor_pm4_host_completion_ticks[0]==7);
 ASSERT(p.executor_pm4_gds_cp_sync_pending[0]);
 p.SynchronizePm4HostAccessForExecutor(0);
 label=0; p.r.s.WaitRetirement(7); ASSERT(label==0); // no late reset overwrite
 ASSERT(!p.executor_pm4_gds_cp_sync_pending[0]);
 ASSERT(p.executor_pm4_host_completion_ticks[0]==0);
 ASSERT(p.executor_parked_pm4_host_wait_mask==0);
 // Null/terminal/empty do not publish or park; teardown never invents completion.
 auto flushes=p.flushes;
 p.executor_pm4_host_completion_ticks[1]=9;
 p.terminal=true; ASSERT(!p.ParkPm4HostWaitForExecutor(1));
 p.terminal=false; p.rasterizer=nullptr; ASSERT(!p.ParkPm4HostWaitForExecutor(1));
 p.rasterizer=&p.r; p.executor_pm4_host_completion_ticks[1]=0;
 ASSERT(!p.ParkPm4HostWaitForExecutor(1)); ASSERT(p.flushes==flushes);
 p.ReleaseParkedPm4HostWaitForExecutor(1);
 return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-parked-host-') as tmp:
            path = Path(tmp)
            src = path / 'test.cpp'
            exe = path / ('test.exe' if os.name == 'nt' else 'test')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            args = cmd + ([str(src), '/Fe:' + str(exe), '/Fo:' + str(path/'test.obj')]
                          if msvc else [str(src), '-o', str(exe)])
            run = subprocess.run(args, cwd=path, env=env, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_production_integration_and_fail_closed_scope(self):
        s = CPP.read_text()
        gate = extract(s, 'static bool ExecutorParkedPm4HostWaitEnabled(')
        self.assertIn('TitleScopedOptimizationMarkerEnabled(', gate)
        self.assertIn('g_game_serial.empty()', gate)
        self.assertIn('#if !defined(LSX4_PS5_DESKTOP_PATH)\n'+gate, s)
        for q, y in [('0', 'YIELD_GFX();'), ('vqid + 1', 'YIELD_ASC(vqid);')]:
            start = s.index(f'if (!state->abort && ParkPm4HostWaitForExecutor({q}))')
            end = s.index(f'SynchronizePm4HostPacketForExecutor({q}, opcode);', start)
            self.assertIn(y, s[start:end])
        loop = extract(s, 'void Liverpool::Process(std::stop_token')
        self.assertLess(loop.index('WaitOldestParkedPm4HostWaitForExecutor();'),
                        loop.index('gpu_wake_event.Wait([this, observed_wait_generation'))
        self.assertIn('executor_parked_pm4_host_wait_ticks.fill(0);', loop)
        self.assertIn('ReleaseParkedPm4HostWaitForExecutor(curr_qid);', loop)
        self.assertIn('ParkedQueueMaskForExecutor()', extract(s, 'u32 Liverpool::RecountQueuedSubmits('))
        self.assertNotIn('~executor_parked_memory_wait_mask', loop)


if __name__ == '__main__':
    unittest.main()

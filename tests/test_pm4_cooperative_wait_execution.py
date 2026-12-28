"""Execute production bounded-yield predicate and retirement observation."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_pm4_host_completion_order_execution import extract
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
LIVERPOOL = ROOT/'funnel-arm/src/video_core/amdgpu/liverpool.cpp'
SCHEDULER = ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_scheduler.cpp'


class CooperativeWait(unittest.TestCase):
    def test_production_predicate_and_outstanding_callbacks(self):
        source = LIVERPOOL.read_text()
        code = r'''
#include <array>
#include <atomic>
#include <cstdint>
#include <map>
#include <mutex>
#include <stdexcept>
using u32=uint32_t; using u64=uint64_t;
bool enabled=false;
bool ExecutorCooperativePm4HostWaitEnabled(){return enabled;}
#define ASSERT(x) do { if(!(x)) throw std::runtime_error("assert"); } while(0)
#define ANDROID_LOG_INFO 0
template<typename...T> void __android_log_print(T...){}
struct Scheduler {
 std::mutex retirement_pending_ops_mutex;
 std::map<u64,u64> retirement_outstanding_ops;
 bool HasRetirementOperationsThrough(u64);
};
struct Rasterizer {Scheduler s; Scheduler& GetScheduler(){return s;}};
struct Liverpool {
 static constexpr u32 NumTotalQueues=57;
 std::array<u64,57> executor_pm4_host_completion_ticks{};
 std::atomic<u64> submit_ready_mask{};
 u64 executor_parked_memory_wait_mask{};
 Rasterizer r; Rasterizer* rasterizer=&r;
 bool terminal=false; unsigned flushes=0;
 bool IsRendererTerminal(){return terminal;}
 void FlushGpuCompletionBatchForExecutor(bool a,bool b){ASSERT(a&&b);++flushes;}
 bool ShouldYieldPm4HostAccessForExecutor(u32,bool);
};
''' + extract(SCHEDULER.read_text(), 'bool Scheduler::HasRetirementOperationsThrough(') + '\n' + extract(source, 'bool Liverpool::ShouldYieldPm4HostAccessForExecutor(') + r'''
int main(){
 Liverpool p;
 p.executor_pm4_host_completion_ticks[0]=5;
 p.submit_ready_mask=3;
 p.r.s.retirement_outstanding_ops[5]=1;
 // Default-off cannot flush or change any queue dependency.
 ASSERT(!p.ShouldYieldPm4HostAccessForExecutor(0,true)); ASSERT(p.flushes==0);
 enabled=true;
 ASSERT(p.ShouldYieldPm4HostAccessForExecutor(0,true)); ASSERT(p.flushes==1);
 ASSERT(p.ShouldYieldPm4HostAccessForExecutor(0,false)); ASSERT(p.flushes==1);
 ASSERT(p.executor_pm4_host_completion_ticks[0]==5);
 // In-flight callback stays outstanding even after removal from a pending queue.
 ASSERT(p.r.s.HasRetirementOperationsThrough(5));
 ASSERT(!p.r.s.HasRetirementOperationsThrough(4));
 p.r.s.retirement_outstanding_ops.erase(5);
 p.r.s.retirement_outstanding_ops[6]=1;
 ASSERT(!p.ShouldYieldPm4HostAccessForExecutor(0,false));
 p.r.s.retirement_outstanding_ops[4]=1;
 ASSERT(p.ShouldYieldPm4HostAccessForExecutor(0,false));
 // Parked/self-only queues cannot cause a busy yield loop.
 p.executor_parked_memory_wait_mask=2;
 ASSERT(!p.ShouldYieldPm4HostAccessForExecutor(0,true)); ASSERT(p.flushes==1);
 p.executor_parked_memory_wait_mask=0; p.submit_ready_mask=1;
 ASSERT(!p.ShouldYieldPm4HostAccessForExecutor(0,true));
 // Last compute queue uses its own dependency and excludes only itself.
 p.submit_ready_mask=(u64{1}<<56)|1;
 p.executor_pm4_host_completion_ticks[56]=4;
 ASSERT(p.ShouldYieldPm4HostAccessForExecutor(56,false));
 ASSERT(p.executor_pm4_host_completion_ticks[56]==4);
 p.terminal=true; ASSERT(!p.ShouldYieldPm4HostAccessForExecutor(56,true));
 p.terminal=false; p.rasterizer=nullptr;
 ASSERT(!p.ShouldYieldPm4HostAccessForExecutor(56,true));
 p.rasterizer=&p.r; p.executor_pm4_host_completion_ticks[56]=0;
 ASSERT(!p.ShouldYieldPm4HostAccessForExecutor(56,true));
 return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-cooperative-') as tmp:
            path=Path(tmp); src=path/'test.cpp'; exe=path/('test.exe' if os.name=='nt' else 'test')
            src.write_text(code)
            cmd,env,msvc=compiler_command()
            args=cmd+([str(src),'/Fe:'+str(exe),'/Fo:'+str(path/'test.obj')] if msvc else [str(src),'-o',str(exe)])
            run=subprocess.run(args,cwd=path,env=env,capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            run=subprocess.run([str(exe)],capture_output=True,text=True,timeout=15)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)

    def test_ps5_off_title_scope_bounded_yields_and_final_wait(self):
        source=LIVERPOOL.read_text()
        gate=extract(source,'static bool ExecutorCooperativePm4HostWaitEnabled(')
        self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)',gate)
        self.assertIn('g_game_serial.empty()',gate)
        self.assertIn('TitleScopedOptimizationMarkerEnabled',gate)
        self.assertNotIn('::access',gate)
        for queue,yielder in [('0','YIELD_GFX();'),('vqid + 1','YIELD_ASC(vqid);')]:
            end=source.index(f'SynchronizePm4HostPacketForExecutor({queue}, opcode);')
            start=source.rfind('for (u32 attempt',0,end)
            loop=source[start:end]
            self.assertIn('attempt < 8',loop)
            self.assertIn('!state->abort',loop)
            self.assertIn(f'ShouldYieldPm4HostAccessForExecutor({queue}, attempt == 0)',loop)
            self.assertIn(yielder,loop)
            self.assertNotIn('return',loop)
            self.assertNotIn('continue',loop)
        observe=extract(SCHEDULER.read_text(),'bool Scheduler::HasRetirementOperationsThrough(')
        self.assertIn('retirement_pending_ops_mutex',observe)
        self.assertIn('retirement_outstanding_ops',observe)
        self.assertNotIn('erase(',observe)
        self.assertNotIn('IsFree(',observe)


if __name__=='__main__':
    unittest.main()

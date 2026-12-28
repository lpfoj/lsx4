"""Execute the production retirement wait with deterministic completion scheduling."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_pm4_host_completion_order_execution import extract
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_scheduler.cpp'
PRELUDE = r'''
#include <atomic>
#include <chrono>
#include <functional>
#include <iostream>
#include <map>
#include <mutex>
#include <stdexcept>
#include <string>
#include "common/scope_exit.h"
#define __ANDROID__ 1
using u32=unsigned; using u64=unsigned long long;
static void require(bool b,const char* m){if(!b)throw std::runtime_error(m);}
static bool enabled=false;
static bool ExecutorRetirementDemandPollEnabled(){return enabled;}
static bool ExecutorRetirementSpinWaitEnabled(){return false;}
constexpr unsigned ExecutorRetirementSpinWaitMaxUs=20000;
struct Master {bool lost=false; bool IsDeviceLost(){return lost;} u64 CurrentTick(){return 5;} u64 KnownGpuTick(){return 0;}};
enum class ExecutorSubmitKind {WaitCurrent}; struct SubmitInfo {};
struct CV {
 std::function<void()> step=[]{}; unsigned calls=0;
 void notify_all(){}
 template<class L,class D>void wait_for(L&,D){++calls;step();}
};
struct Scheduler {
 Master master_semaphore; std::mutex retirement_pending_ops_mutex;
 std::map<u64,unsigned> retirement_outstanding_ops{{5,1}};
 std::atomic<u32> retirement_demand_waiters{};
 std::atomic<u64> retirement_outstanding_count{};
 std::atomic<u64> pending_submit_count{},pending_submit_last_tick{5},retirement_last_published_tick{5};
 CV retirement_pending_ops_cv;
 std::function<void()> publish=[]{},submit=[]{};
 void PublishPendingSubmitBatch(){publish();}
 void SubmitExecution(SubmitInfo&,ExecutorSubmitKind){submit();}
 void WaitRetirement(u64);
};
'''
MAIN = r'''
int main(){try{
 require(ExecutorRetirementPollDelayUs(false,1)==250,"default cadence changed");
 require(ExecutorRetirementPollDelayUs(true,0)==250,"idle cadence changed");
 require(ExecutorRetirementPollDelayUs(true,1)==25,"demand cadence missing");
 require(ExecutorRetirementPollDelayUs(true,99)==25,"cadence scales with contention");
 for(bool on:{false,true}){
  enabled=on;
  for(int mode=0;mode!=7;++mode){
   Scheduler s;
   auto active=[&]{require(s.retirement_demand_waiters.load()==unsigned(on),"registration lifetime");};
   s.retirement_pending_ops_cv.step=[&]{active();
    // GPU completion without callback retirement is NOT sufficient.
    if(s.retirement_pending_ops_cv.calls==2)s.retirement_outstanding_ops.clear();
   };
   if(mode==1){s.pending_submit_count=1;s.publish=[&]{active();s.master_semaphore.lost=true;};}
   if(mode==2){s.pending_submit_count=1;s.publish=[&]{active();s.retirement_outstanding_ops.clear();};}
   if(mode==3){s.retirement_last_published_tick=0;s.submit=[&]{active();s.master_semaphore.lost=true;};}
   if(mode==4){s.pending_submit_count=1;s.publish=[&]{active();throw std::runtime_error("expected");};}
   if(mode==5)s.retirement_outstanding_ops.clear();
   try{s.WaitRetirement(mode==6?0:5);require(mode!=4,"exception lost");}
   catch(const std::runtime_error&e){require(mode==4&&std::string(e.what())=="expected","unexpected exception");}
   require(s.retirement_demand_waiters.load()==0,"leaked waiter after return/unwind");
   require(s.retirement_pending_ops_cv.calls==(mode==0?2u:0u),"callback wait bypassed or spurious wait");
  }
 }
 std::cout<<"PASS cadence, completion ordering, all return paths and unwind\n";
 return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
'''


class Execution(unittest.TestCase):
    def test_actual_wait_and_delay(self):
        source = SOURCE.read_text()
        code = PRELUDE + extract(source, 'constexpr u32 ExecutorRetirementPollDelayUs(')
        code += extract(source, 'void Scheduler::WaitRetirement(') + MAIN
        with tempfile.TemporaryDirectory(prefix='lsx4-demand-poll-') as temp:
            directory = Path(temp)
            src = directory / 'test.cpp'
            exe = directory / ('test.exe' if os.name == 'nt' else 'test')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            include = str(ROOT / 'funnel-arm/src')
            args = ([str(src), '/I' + include, '/Fe:' + str(exe), '/Fo:' + str(directory / 'test.obj')]
                    if msvc else [str(src), '-I', include, '-o', str(exe)])
            result = subprocess.run(cmd + args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_gates_and_readiness_remain(self):
        source = SOURCE.read_text()
        gate = extract(source, 'bool ExecutorRetirementDemandPollEnabled(')
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', gate)
        self.assertIn('run-enable-retirement-demand-poll-ab', gate)
        wait = extract(source, 'void Scheduler::WaitRetirement(')
        self.assertIn('#if !defined(LSX4_PS5_DESKTOP_PATH)', wait)
        self.assertIn('SCOPE_EXIT', wait)
        runner = extract(source, 'void Scheduler::RetirementPendingOpsThread(')
        self.assertIn('ExecutorRetirementPollDelayUs(', runner)
        self.assertIn('retirement_outstanding_ops', runner)
        self.assertIn('master_semaphore', runner)
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)', runner)


if __name__ == '__main__':
    unittest.main()

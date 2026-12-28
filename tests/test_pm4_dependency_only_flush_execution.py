"""Execute the opt-in old-tick path; sidecar publication remains mandatory."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_pm4_host_completion_order_execution import PRELUDE, SOURCE, extract
from tests.test_pthread_cond_deadline_execution import compiler_command


class DependencyOnlyFlush(unittest.TestCase):
    def test_publication_and_retirement_before_host_memory(self):
        source = SOURCE.read_text()
        code = PRELUDE + extract(source, 'void Liverpool::OrderGpuWorkAfterCompletionForExecutor(')
        code += extract(source, 'void Liverpool::SynchronizePm4HostAccessForExecutor(')
        code += r'''
int main(){
 for(bool enabled:{false,true}) {
  dependency_only=enabled;
  for(u32 q:{0u,1u,56u}) {
   for(u64 dependency:{4u,10u,11u}) {
    Liverpool p; int label=0,later=0;
    p.pending[dependency].push_back([&]{label=42;});
    p.pending[dependency+1].push_back([&]{later=1;});
    p.OrderGpuWorkAfterCompletionForExecutor(dependency,q);
    p.SynchronizePm4HostAccessForExecutor(q);
    require(label==42,"dependency sidecar must be visible to host");
    require(later==0,"must not execute a later sidecar early");
    require(p.flushes==unsigned(!enabled || dependency>=10),"wrong flush route");
    require(p.publishes==1,"publish pending callbacks exactly once");
    require(p.r.scheduler.waits==std::vector<u64>{dependency},"exact retirement wait");
    require(p.executor_pm4_host_completion_ticks[q]==0,"consume dependency once");
    label=0;
    p.SynchronizePm4HostAccessForExecutor(q);
    require(p.publishes==1 && label==0,"late callback overwrote host reset");
    p.r.scheduler.WaitRetirement(dependency+1);
    require(later==1 && label==0,"later callbacks were lost or duplicated");
   }
  }
 }
 dependency_only=true;
 Liverpool p; p.SynchronizePm4HostAccessForExecutor(0);
 require(p.publishes==0,"empty dependency must be inert");
 p.executor_pm4_host_completion_ticks[0]=4;p.terminal=true;
 p.SynchronizePm4HostAccessForExecutor(0);
 require(p.publishes==0,"terminal renderer must be inert");
 p.terminal=false;p.rasterizer=nullptr;p.SynchronizePm4HostAccessForExecutor(0);
 require(p.publishes==0,"null renderer must be inert");
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-dependency-flush-') as tmp:
            path = Path(tmp)
            src, exe = path/'test.cpp', path/('test.exe' if os.name == 'nt' else 'test')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            args = ([str(src), '/Fe:'+str(exe), '/Fo:'+str(path/'test.obj')]
                    if msvc else [str(src), '-o', str(exe)])
            run = subprocess.run(cmd+args, cwd=path, env=env, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout+run.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stdout+run.stderr)

    def test_no_global_or_ps5_enable_and_no_scheduler_semantic_change(self):
        source = SOURCE.read_text()
        gate = extract(source, 'static bool ExecutorDependencyOnlyHostFlushEnabled(')
        self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)', gate)
        self.assertIn('g_game_serial.empty()', gate)
        self.assertIn('TitleScopedOptimizationMarkerEnabled(', gate)
        self.assertNotIn('::access', gate)
        body = extract(source, 'void Liverpool::SynchronizePm4HostAccessForExecutor(')
        self.assertIn('dependency_tick < rasterizer->GetScheduler().CurrentTick()', body)
        self.assertEqual(body.count('WaitRetirement(dependency_tick)'), 1)
        self.assertNotIn('executor_completion_flush_pending =', body)
        self.assertNotIn('executor_completion_batch_tick =', body)


if __name__ == '__main__':
    unittest.main()

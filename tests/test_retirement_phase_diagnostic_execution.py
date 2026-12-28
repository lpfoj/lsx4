"""Diagnostic accounting must not introduce any completion or scheduling policy."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

class RetirementDiagnostic(unittest.TestCase):
    def test_accounting(self):
        code = r'''
#include "video_core/renderer_vulkan/retirement_phase_diagnostic.h"
#include <cassert>
#include <stdexcept>
int main() {
 using P = Vulkan::RetirementPhaseDiagnostic;
 P p;
 p.Add(P::Poll, 100); p.Add(P::Poll, 250);
 assert(p.samples[P::Poll].calls == 2);
 assert(p.samples[P::Poll].nanoseconds == 350);
 assert(p.samples[P::Poll].maximum_ns == 250);
 assert(p.samples[P::Callbacks].calls == 0);
 { P::Scope disabled{nullptr,P::Callbacks}; }
 assert(p.samples[P::Callbacks].calls == 0);
 try { P::Scope enabled{&p,P::Callbacks}; throw std::runtime_error("test"); }
 catch (const std::runtime_error&) {}
 assert(p.samples[P::Callbacks].calls == 1);
 p = {};
 for(auto& sample:p.samples) assert(sample.calls==0 && sample.nanoseconds==0);
 assert(p.batches==0 && p.callbacks==0 && p.not_ready==0);
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-retirement-phase-') as tmp:
            directory = Path(tmp)
            src, exe = directory/'test.cpp', directory/('test.exe' if os.name=='nt' else 'test')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            include = str(ROOT/'funnel-arm/src')
            args = ([str(src), '/I'+include, '/Fe:'+str(exe), '/Fo:'+str(directory/'test.obj')]
                    if msvc else [str(src), '-I', include, '-o', str(exe)])
            result = subprocess.run(cmd+args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            subprocess.run([str(exe)],check=True,timeout=10)

    def test_opt_in_and_unchanged_retirement_gates(self):
        source = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_scheduler.cpp').read_text()
        runner = source.split('void Scheduler::RetirementPendingOpsThread(')[1].split('void DynamicState::Commit(')[0]
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled("run-diagnostic-retirement-phase")', runner)
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)', runner)
        self.assertIn('known_gpu_tick < oldest_tick',runner)
        self.assertIn('u32 poll_delay_us = 250;', runner)
        self.assertIn('outstanding->second -= batch.size();',runner)
        self.assertLess(runner.index('op.callback();'),runner.index('outstanding->second -= batch.size();'))
        self.assertEqual(runner.count('master_semaphore.Refresh();'),1)
        header=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/retirement_phase_diagnostic.h').read_text()
        for forbidden in ('sleep_for(', 'wait_for(', 'atomic<', 'vk::', 'system_clock'):
            self.assertNotIn(forbidden,header)

if __name__ == '__main__': unittest.main()

"""Submission experiment may never split an active pass or enter draw preparation."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT=Path(__file__).resolve().parents[1]

class NaturalBoundaryBudget(unittest.TestCase):
    def test_closed_batch_publication_guards_execute(self):
        source=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_scheduler.cpp').read_text()
        body=source.split('void Scheduler::PublishClosedWorkBatch() {',1)[1].split('\n}\n',1)[0]
        for forbidden in ('Flush(', 'Wait(', 'Finish(', 'EndRendering(', 'NextTick(', 'OnSubmit('):
            self.assertNotIn(forbidden,body)
        code='''
#include <atomic>
#include <cassert>
struct Semaphore { bool lost=false; bool IsDeviceLost() { return lost; } };
struct Scheduler {
 Semaphore master_semaphore;
 bool rendering=false;
 std::atomic<unsigned> pending_submit_count{0};
 int published=0;
 bool IsRendering() { return rendering; }
 void PublishPendingSubmitBatch() { ++published; pending_submit_count=0; }
 void PublishClosedWorkBatch() { BODY }
};
int main() {
 Scheduler s;
 s.PublishClosedWorkBatch(); assert(s.published==0);
 s.pending_submit_count=3; s.rendering=true;
 s.PublishClosedWorkBatch(); assert(s.published==0 && s.pending_submit_count==3);
 s.rendering=false; s.master_semaphore.lost=true;
 s.PublishClosedWorkBatch(); assert(s.published==0 && s.pending_submit_count==3);
 s.master_semaphore.lost=false;
 s.PublishClosedWorkBatch(); assert(s.published==1 && s.pending_submit_count==0);
 s.PublishClosedWorkBatch(); assert(s.published==1);
}
'''.replace('BODY',body)
        with tempfile.TemporaryDirectory(prefix='lsx4-closed-submit-') as tmp:
            d=Path(tmp); src=d/'test.cpp'; exe=d/('test.exe' if os.name=='nt' else 'test')
            src.write_text(code)
            cmd,env,msvc=compiler_command()
            args=([str(src),'/Fe:'+str(exe),'/Fo:'+str(d/'test.obj')]
                  if msvc else [str(src),'-o',str(exe)])
            r=subprocess.run(cmd+args,cwd=d,env=env,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            subprocess.run([str(exe)],check=True,timeout=10)

    def test_budget_and_pass_safety(self):
        code=r'''
#include "video_core/renderer_vulkan/natural_boundary_submit_budget.h"
#include <cassert>
int main() {
 Vulkan::NaturalBoundarySubmitBudget b;
 for(int i=0;i<128;++i) assert(!b.Observe(1,false,true));
 for(int i=0;i<100000;++i) assert(!b.Observe(1,true,true));
 assert(!b.Observe(1,false,false));
 assert(b.Observe(1,false,true));
 b.Published(2);
 for(int i=0;i<127;++i) assert(!b.Observe(2,false,true));
 assert(b.Observe(2,false,true));
 assert(!b.Observe(3,false,true)); // independent submit resets the budget
 for(int i=0;i<127;++i) assert(!b.Observe(3,true,true));
 assert(b.Observe(3,false,true));
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-natural-submit-') as tmp:
            d=Path(tmp); src=d/'test.cpp'; exe=d/('test.exe' if os.name=='nt' else 'test')
            src.write_text(code)
            cmd,env,msvc=compiler_command()
            include=str(ROOT/'funnel-arm/src')
            args=([str(src),'/I'+include,'/Fe:'+str(exe),'/Fo:'+str(d/'test.obj')]
                  if msvc else [str(src),'-I',include,'-o',str(exe)])
            r=subprocess.run(cmd+args,cwd=d,env=env,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            subprocess.run([str(exe)],check=True,timeout=10)

    def test_scope_gate_and_placement(self):
        source=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        helper=source.split('static void ExecutorPublishNaturalWorkBoundary(')[1].split('void Rasterizer::Draw(')[0]
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)',helper)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(',helper)
        self.assertIn('scheduler.IsRendering()',helper)
        self.assertIn('rasterizer.Flush();',helper)
        self.assertIn('"run-enable-natural-boundary-publish-ab"',helper)
        self.assertLess(helper.index('rasterizer.Flush();'),helper.index('scheduler.PublishClosedWorkBatch();'))
        for forbidden in ('Wait(', 'Finish(', 'EndRendering(', 'CUSA', 'OnSubmit('):
            self.assertNotIn(forbidden,helper)
        for name in ('Draw','DrawIndirect','DispatchDirect','DispatchIndirect'):
            body=source.split('void Rasterizer::'+name+'(')[1].split('\nvoid Rasterizer::')[0]
            self.assertLess(body.index('ExecutorPublishNaturalWorkBoundary(*this);'),body.index('scheduler.PopPendingOperations();'))
        self.assertEqual(source.count('ExecutorPublishNaturalWorkBoundary(*this);'),4)

if __name__=='__main__': unittest.main()

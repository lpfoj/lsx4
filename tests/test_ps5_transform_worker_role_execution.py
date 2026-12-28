"""Actual helper role scope: disabled, failed request, exact restore and isolation."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]

class TransformWorkerRole(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_role_restores_exact_inherited_mask_on_every_path(self):
        header=(ROOT/'src/executor/ps5_desktop/scoped_transform_worker_role.h').as_posix()
        self.execute('#include "'+header+'"\n#include <cassert>\n'+r'''
using namespace Lsx4::Ps5Desktop;
struct Backend {
 using Placement=unsigned;
 unsigned mask=0x40,captures=0,enters=0,restores=0;
 bool capture=true,partial=false,os=false;
 bool Capture(Placement& out){++captures;out=mask;return capture;}
 void EnterCompute(){++enters;if(!os)mask=partial?0x70:0x3c;}
 void Restore(Placement old){++restores;mask=old;}
};
int main(){
 Backend b;
 {ScopedTransformWorkerRole off(false,b);}assert(!b.captures&&!b.enters&&!b.restores);
 b.capture=false;{ScopedTransformWorkerRole failed(true,b);}assert(!b.enters&&!b.restores);
 b.capture=true;
 {ScopedTransformWorkerRole on(true,b);assert(b.mask==0x3c);}assert(b.mask==0x40);
 b.partial=true;{ScopedTransformWorkerRole failedApply(true,b);assert(b.mask==0x70);}
 assert(b.mask==0x40);b.partial=false;b.os=true;
 {ScopedTransformWorkerRole os(true,b);assert(b.mask==0x40);}assert(b.mask==0x40);
 b.os=false;try{ScopedTransformWorkerRole error(true,b);throw 7;}catch(int){}
 assert(b.mask==0x40);
 Backend submitter;{ScopedTransformWorkerRole helper(true,b);assert(submitter.mask==0x40);}
 assert(b.mask==0x40 && submitter.enters==0);
}
''')

    def test_role_only_wraps_joined_host_worker_not_main_caller(self):
        source=(ROOT/'src/executor/ps5_desktop/ps5_parallel_work.h').read_text()
        worker=execution.block(source,'void Worker(')
        self.assertLess(worker.index('ScopedTransformWorkerRole'),worker.index('RunShares(generation)'))
        caller=execution.block(source,'void For(')
        self.assertNotIn('ScopedTransformWorkerRole',caller)
        self.assertIn('done_.wait(lock, [&] { return remaining_ == 0u; });',caller)
        backend=execution.block(source,'struct AndroidTransformWorkerRole')
        self.assertIn('Common::ThreadAffinityClass::GuestCompute',backend)
        self.assertIn('sched_getaffinity(0,sizeof(mask),&mask)',backend)
        self.assertIn('sched_setaffinity(0,sizeof(mask),&mask)',backend)
        self.assertNotIn('CPU_SET(',backend)
        self.assertNotIn('setpriority',backend)
        self.assertNotIn('ScopedTransformWorkerRole',
                         (ROOT/'src/executor/native_runtime_api.cpp').read_text())

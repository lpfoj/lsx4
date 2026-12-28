"""Real scoped host-role guard: exact restore, failed apply, nested scopes and isolation."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class SubmitThreadRole(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_mask_restored_on_every_exit_and_failed_partial_apply(self):
        header=(ROOT/'src/executor/ps5_desktop/scoped_submit_thread_role.h').as_posix()
        self.execute('#include "'+header+'"\n#include <cassert>\n'+r'''
using namespace Lsx4::Ps5Desktop;
struct Fake {
 using Placement=unsigned;
 unsigned mask=0x3c,captures=0,enters=0,restores=0;
 bool readable=true,os=false,partial=false;
 bool Capture(unsigned& out){++captures;out=mask;return readable;}
 void EnterGraphics(){++enters;if(!os)mask=partial?0x70:0x40;}
 void Restore(unsigned mask_){++restores;mask=mask_;}
};
int early(Fake& f){ScopedSubmitThreadRole scope(true,f);assert(f.mask==0x40);return -1;}
int main(){
 Fake f;
 {ScopedSubmitThreadRole disabled(false,f);assert(f.mask==0x3c);}
 assert(f.captures==0 && f.enters==0 && f.restores==0);
 f.readable=false;{ScopedSubmitThreadRole failed(true,f);}
 assert(f.captures==1 && f.enters==0 && f.restores==0);
 f.readable=true; assert(early(f)==-1 && f.mask==0x3c && f.restores==1);
 f.partial=true;{ScopedSubmitThreadRole partial(true,f);assert(f.mask==0x70);}
 assert(f.mask==0x3c && f.restores==2);
 f.partial=false;f.os=true;{ScopedSubmitThreadRole os(true,f);assert(f.mask==0x3c);}
 assert(f.mask==0x3c);f.os=false;
 {ScopedSubmitThreadRole outer(true,f);assert(f.mask==0x40);
  {ScopedSubmitThreadRole inner(true,f);assert(f.mask==0x40);}
  assert(f.mask==0x40);}
 assert(f.mask==0x3c);
 try {ScopedSubmitThreadRole error(true,f);throw 1;} catch(int){}
 assert(f.mask==0x3c);
}
''')

    def test_only_opt_in_native_submit_after_serialization_before_work(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        submit=execution.block(source,'bool TryAgcDriverSubmitDcb(')
        self.assertLess(submit.index('submit_lock{g_agc_submit_mutex}'),submit.index('ScopedSubmitThreadRole'))
        self.assertLess(submit.index('ScopedSubmitThreadRole'),submit.index('const auto packet_address'))
        self.assertIn('native_queue && DiagnosticSubmitThreadRoleEnabled()',submit)
        enabled=execution.block(source,'bool DiagnosticSubmitThreadRoleEnabled()')
        self.assertIn('if (!file) return false;',enabled)
        backend=execution.block(source,'struct AndroidSubmitThreadRole')
        self.assertIn('Common::ThreadAffinityClass::GraphicsDriver',backend)
        self.assertIn('sched_setaffinity(0, sizeof(mask), &mask)',backend)
        self.assertNotIn('CPU_SET(',backend)
        self.assertNotIn('ScopedSubmitThreadRole',(ROOT/'src/executor/native_runtime_api.cpp').read_text())

if __name__=='__main__':unittest.main()

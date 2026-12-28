"""Execute the production bounded observer; never substitute it for admission."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class TileAdmissionAudit(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_all_prefixes_disabled_bound_and_mismatch(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_tile_admission_audit.h').as_posix()
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 for(unsigned mask=0;mask<1024;++mask){
  Gen5TileAdmissionAudit a;std::array<bool,10> c{};
  unsigned first=10;for(unsigned n=0;n<10;++n){c[n]=(mask&(1u<<n))!=0;if(!c[n]&&first==10)first=n;}
  const bool actual=mask==1023;
  assert(a.Observe(false,c,actual)==Gen5TileAdmissionAudit::Reason::Ignored&&!a.total);
  const auto observed=a.Observe(true,c,actual);
  assert(a.total==1&&a.mismatch==0&&a.admitted==unsigned(actual));
  assert(unsigned(observed)==(actual?0:first+1));
  const auto sum=a.admitted+a.no_resident+a.no_batch+a.no_execute+a.no_color_owner+
    a.no_depth_owner+a.non_native+a.raster_capture+a.validation+a.retirement+a.key;
  assert(sum==1);
 }
 Gen5TileAdmissionAudit a;std::array<bool,10> yes;yes.fill(true);
 for(unsigned n=0;n<a.Limit;++n)assert(a.Observe(true,yes,true)==Gen5TileAdmissionAudit::Reason::Admitted);
 assert(a.total==a.Limit&&a.admitted==a.Limit);
 yes[0]=false;assert(a.Observe(true,yes,false)==Gen5TileAdmissionAudit::Reason::Ignored);
 assert(a.total==a.Limit&&a.no_resident==0);
 Gen5TileAdmissionAudit broken;yes.fill(true);broken.Observe(true,yes,false);
 assert(broken.total==1&&broken.mismatch==1&&!broken.admitted);
}
''')
    def test_observer_is_only_armed_after_original_outcome(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        decision=source.index('lazy_tile_objects = presenter.resident_attachment_flow')
        observation=source.index('if (stage_account.Receipt() && presenter.tile_admission_audit.total',decision)
        create=source.index('result = prepare_pipeline_bundle || lazy_tile_objects',observation)
        self.assertLess(decision,observation);self.assertLess(observation,create)
        observed=source[observation:create]
        self.assertNotIn('lazy_tile_objects =',observed)
        self.assertNotIn('Gen5CanDeferDrawRetirement(',observed)
        self.assertNotIn('MakeGen5TilePassKey(',observed)
        self.assertNotIn('read_bytes(',observed)
        self.assertIn('original_tile_retirement_admission = Gen5CanDeferDrawRetirement',source[decision:observation])
if __name__=='__main__':unittest.main()

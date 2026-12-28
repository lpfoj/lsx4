"""Execute PS5 PM4 wait predicate and assert diagnostics cannot invent retirement."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class AgcWait(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_wait_masks_only_value_and_all_unsigned_comparison_functions(self):
        header = (ROOT / 'src/executor/ps5_desktop/agc_wait_contract.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::array<uint64_t,9> values{0,1,2,0xff,0x100,0xffffffff,0x100000000ULL,0x8000000000000000ULL,UINT64_MAX};
 for(auto value:values)for(auto reference:values)for(auto mask:values){
  const auto v=value&mask;
  std::array<bool,8> oracle{true,v<reference,v<=reference,v==reference,v!=reference,v>=reference,v>reference,false};
  for(unsigned function=0;function<oracle.size();++function)
   assert(AgcWaitComparison(value,reference,mask,function)==oracle[function]);
 }
 assert(!AgcWaitComparison(0xff,0x100,0xff,3)); // previously masked ref became zero
 assert(AgcWaitComparison(0xff,0x100,0xff,1));
 assert(!AgcWaitComparison(0,1,0,3));
 assert(AgcWaitComparison(0,1,0,4));
 assert(!AgcWaitComparison(UINT64_MAX,0,UINT64_MAX,7));
}
''')

    def test_sidecar_is_diagnostic_and_only_considers_retired_prior_submissions(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        submit = execution.block(source, 'bool TryAgcDriverSubmitDcb(')
        self.assertNotIn('submit_label_sidecar', submit)
        self.assertNotIn('reference & mask', submit)
        self.assertIn('AgcWaitComparison(', submit)
        self.assertIn('const auto required = wait64 ? 9u : 7u;', submit)
        self.assertIn('retired->second.retirement_serial <', submit)
        self.assertIn('Diagnostic only.', submit)


if __name__ == '__main__':
    unittest.main()

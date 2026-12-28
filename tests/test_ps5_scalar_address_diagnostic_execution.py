"""Bounded production root samples are evidence only, never GPU permissions."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class ScalarAddressDiagnostic(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_actual_complete_span_samples(self):
        self.execute('#include "' + (ROOT/'src/executor/ps5_desktop/scalar_address_diagnostic.h').as_posix() + '"\n' + r'''
#include <cassert>
int main() {
 using namespace Lsx4::Ps5Desktop;
 std::array<std::uint32_t, 128> words{};
 words[0]=0x1000;words[2]=0x2000;words[4]=0;words[5]=0x10000;
 words[6]=0xffffffe0;words[7]=0xffff;
 unsigned calls=0;
 auto read=[&](std::uint64_t address,ScalarAddressRootSample& out) {
   ++calls;out.words.fill(0xdeadbeef);
   if(address==0x2000)return false;
   assert(address==0x1000);out.mapping_base=0x1000;out.mapping_bytes=64;out.owner=7;
   return true;
 };
 auto result=CaptureScalarAddressRoots(std::span{words},read);
 assert(result.root_count==32&&calls==2);
 assert(result.roots[0].readable&&result.roots[0].owner==7&&result.roots[0].words[15]==0xdeadbeef);
 assert(!result.roots[1].readable&&result.roots[1].words[0]==0&&result.roots[1].words[15]==0);
 assert(!result.roots[2].readable&&!result.roots[3].readable);
 calls=0;result=CaptureScalarAddressRoots(std::span{words}.first(1),read);
 assert(result.root_count==0&&calls==0);
 result=CaptureScalarAddressRoots(std::span{words}.first(3),read);
 assert(result.root_count==1&&calls==1);
}
''')

    def test_capture_is_opt_in_and_does_not_change_compile_verdict(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        start=source.index('void CaptureFailedScalarAddressRequest(')
        end=source.index('bool TryAgcDriverSubmitDcb(',start)
        body=source[start:end]
        self.assertIn('diag-ps5-scalar-address-capture',body)
        self.assertIn('>= 8u',body)
        self.assertIn('g_runtime.mappings.Find(address, sizeof(out.words), LSX4_PS5_GUEST_READ)',body)
        self.assertNotIn('TryWrite',body)
        self.assertNotIn('cached.compiled =',body)
        self.assertNotIn('mprotect',body)

if __name__=='__main__':
    unittest.main()

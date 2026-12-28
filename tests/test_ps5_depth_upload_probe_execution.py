"""Execute read-only, correctly packed D32 depth-aspect diagnostics."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class DepthUploadProbe(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_packing_bounds_and_immutability(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_depth_upload_probe.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main() {
 std::array<float,5> input{0.f,1.f,0.5f,-0.f,0.125f};
 const auto bytes=[&]{return std::span<const uint8_t>{reinterpret_cast<const uint8_t*>(input.data()),sizeof(input)};};
 const auto old=input;
 auto result=ProbeGen5D32Upload(bytes());
 assert(result.complete&&!result.invalid&&result.texels==5&&input==old);
 assert(!ProbeGen5D32Upload({}).complete);
 assert(!ProbeGen5D32Upload(bytes().first(19)).complete);
 // No five-byte combined-format stride: each depth aspect texel is four bytes.
 input[4]=2.f;result=ProbeGen5D32Upload(bytes());
 assert(result.invalid&&result.byte_offset==16&&result.bits==0x40000000);
 input[1]=-0.1f;result=ProbeGen5D32Upload(bytes());
 assert(result.invalid&&result.byte_offset==4);
 input[1]=std::bit_cast<float>(0x7fc00001u);
 assert(ProbeGen5D32Upload(bytes()).bits==0x7fc00001u);
 input[1]=std::bit_cast<float>(0x7f800000u);
 assert(ProbeGen5D32Upload(bytes()).bits==0x7f800000u);
}
''')

if __name__=='__main__': unittest.main()

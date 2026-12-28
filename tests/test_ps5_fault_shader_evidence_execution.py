"""Execute bounded, opt-in capture of the actual failed GPU shader pair."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class FaultShaderEvidence(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_bytes_opt_in_budget_and_no_overwrite(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_fault_shader_evidence.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <array>
#include <cassert>
#include <iterator>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main() {
 const std::filesystem::path root="evidence";
 std::filesystem::create_directory(root);
 std::atomic<unsigned> budget{};
 const std::array<uint32_t,3> vs{0x07230203,0x10000,17},ps{0x07230203,0x10000,31};
 assert(!DumpGen5FaultShaderPair(root,123,vs,ps,budget) && budget==0);
 assert(!std::filesystem::exists(root/"ps5-fault-shader-dumps"));
 std::ofstream(root/"diag-ps5-agc-state-trace").put('1');
 assert(!DumpGen5FaultShaderPair(root,123,{},ps,budget) && budget==0);
 assert(!DumpGen5FaultShaderPair(root,0,vs,ps,budget) && budget==0);
 for(unsigned i=0;i<4;++i)assert(DumpGen5FaultShaderPair(root,123,vs,ps,budget));
 assert(!DumpGen5FaultShaderPair(root,123,vs,ps,budget));
 assert(!std::filesystem::exists(root/"ps5-fault-shader-dumps/123-4"));
 const auto bytes=[](auto path){std::ifstream in(path,std::ios::binary);
  return std::vector<char>(std::istreambuf_iterator<char>(in),{});};
 const auto folder=root/"ps5-fault-shader-dumps/123-0";
 auto old=bytes(folder/"vertex.spv");
 assert(old.size()==sizeof(vs));
 assert(std::equal(old.begin(),old.end(),reinterpret_cast<const char*>(vs.data())));
 auto pixels=bytes(folder/"pixel.spv");
 assert(pixels.size()==sizeof(ps));
 assert(std::equal(pixels.begin(),pixels.end(),reinterpret_cast<const char*>(ps.data())));
 std::atomic<unsigned> reused{};
 assert(!DumpGen5FaultShaderPair(root,123,ps,vs,reused));
 assert(bytes(folder/"vertex.spv")==old);
}
''')
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        self.assertEqual(body.count('DumpGen5FaultShaderPair('),1)
        self.assertIn('effective_pixel_spirv, fault_shader_evidence_budget',body)


if __name__=='__main__': unittest.main()

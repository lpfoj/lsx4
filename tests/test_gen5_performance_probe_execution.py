"""Production probe channels have independent budgets and exclusive owner files."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class PerformanceProbe(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_separate_budgets_length_limit_and_no_overwrite(self):
        source = (ROOT/'src/executor/ps5_desktop/gen5_stage_timing.h').read_text()
        production = execution.block(source, 'class Gen5PerformanceProbe') + ';'
        self.execute(r'''
#include <cassert>
#include <filesystem>
#include <fstream>
#include <string>
#include <cstdint>
namespace Lsx4::Ps5Desktop {
''' + production + r'''
}
unsigned count(const std::filesystem::path& p) {
 std::ifstream input(p); assert(input); unsigned n=0;std::string line;
 while(std::getline(input,line)){assert(line=="old");++n;}return n;
}
int main() {
 using P=Lsx4::Ps5Desktop::Gen5PerformanceProbe;
 const auto root=std::filesystem::current_path()/"probe-fixture";
 assert(!std::filesystem::exists(root));
 {
  P stages(root,17); P allocations(root,17,P::Channel::Allocations);
  stages.Append(std::string(2049,'x')); allocations.Append(std::string(2049,'x'));
  for(unsigned i=0;i<12010;++i){stages.Append("old");allocations.Append("old");}
 }
 assert(count(root/"ps5-performance-probes/17/events.log")==12000);
 assert(count(root/"ps5-allocation-probes/17/events.log")==2048);
 {
  P duplicate(root,17); P duplicateAllocation(root,17,P::Channel::Allocations);
  duplicate.Append("new",true); duplicateAllocation.Append("new",true);
 }
 assert(count(root/"ps5-performance-probes/17/events.log")==12000);
 assert(count(root/"ps5-allocation-probes/17/events.log")==2048);
 std::filesystem::remove_all(root);
}
''')

"""Production PS5 diagnostic spec parser is bounded and transactional."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5BoundedRipProbe(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_pc_observer_does_not_take_runtime_mapping_lock(self):
        source = (ROOT / 'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text()
        body = source.split('void JitMaybeReportRipProbe(', 1)[1].split(
            'bool CanExecuteScalarFloatInstruction(', 1)[0]
        self.assertNotIn('ReadGuestBytesForHostInspection', body)
        self.assertIn('ReadProcessGuestMemory', body)
        self.assertIn('return_readable', body)
        self.assertIn('stack_readable', body)
        self.assertIn('object <= UINT64_MAX - probe.object_offset', body)

    def test_production_parser(self):
        self.execute('#include "' + (ROOT / 'src/executor/ps5_desktop/bounded_rip_probe.h').as_posix() + '"\n' + r'''
#include <cassert>
#include <fstream>
int main() {
 const char* path="rip-probe-fixture.txt";
 auto check=[&](const std::string& text,bool valid) {
  { std::ofstream f(path,std::ios::binary);f.write(text.data(),text.size()); }
  std::string result="unchanged";
  assert(Lsx4::Ps5Desktop::ReadBoundedRipProbeSpec(path,result)==valid);
  assert(result==(valid?text:"unchanged"));
 };
 check("0x9205041ec 0\n0X9205041f1 0x920293ad0\n",true);
 check("0x92327c063 0/14/8/0x926f320e0\n0x9232f5df0 0/7/0/0\n",true);
 check("1 0/15/256/0xffffffffffffffff",true);
 for(auto bad:{"1 0/16/8/0","1 0/14/257/0","1 0/-1/8/0","1 0/14/8",
               "1 0/14/8/0/1","1 0/14/8/18446744073709551616","1 0/14//0"})check(bad,false);
 std::vector<Executor::Jit::Diagnostics::RipProbeEntry> entries;
 assert(Executor::Jit::Diagnostics::ParseRipProbeSpec("1 0/14/8/0x926f320e0 2 0",entries));
 assert(entries.size()==2 && entries[0].object_register==14 && entries[0].object_offset==8 &&
        entries[0].expected_qword==0x926f320e0 && entries[1].object_register==16);
 assert(!Executor::Jit::Diagnostics::ParseRipProbeSpec("3 0 4 bad",entries));
 assert(entries.size()==2 && entries[0].rip==1); // Invalid tail must not publish a prefix.
 std::string maximum;
 for(int i=0;i<32;++i)maximum+="1 0\n";
 check(maximum,true);check(maximum+"1 0",false);
 for(auto bad:{""," \n","0 0","1","1 -2","1 0x","+1 0",
               "1 0z","1 0x1000000000000","18446744073709551616 0"})check(bad,false);
 check(std::string("1 0\0 1 0",9),false);
 check("1 0"+std::string(1021,' '),true);
 check("1 0"+std::string(1022,' '),false);
 std::remove(path);std::string result="unchanged";
 assert(!Lsx4::Ps5Desktop::ReadBoundedRipProbeSpec(path,result)&&result=="unchanged");
}
''')


if __name__ == '__main__':
    unittest.main()

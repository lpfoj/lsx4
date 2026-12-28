"""Execute bounded physical-bank snapshots; preserve real shader-stage evidence."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class AgcRegisterSnapshotExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_failed_capture_is_opt_in_bounded_and_separate_from_successes(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        start = source.index('const bool dump_shader = compiled->ok')
        end = source.index('if (dump_shader)', start)
        expression = source[start:end]
        self.execute(r'''
#include <atomic>
#include <cassert>
#include <cstdint>
bool native_graphics=false;
bool UseFullGen5Graphics(){return native_graphics;}
int main(){
 struct Compiled{bool ok=false;} value;
 auto* compiled=&value;
 bool capture_failed_shader=false;
 std::atomic<std::uint32_t> bounded_shader_dumps{}, bounded_failed_shader_dumps{};
 auto capture=[&](){
''' + expression + r'''
 return dump_shader;
 };
 for(int i=0;i<200;++i)assert(!capture());
 assert(bounded_failed_shader_dumps==0);
 capture_failed_shader=true;
 assert(!capture() && bounded_failed_shader_dumps==0);
 native_graphics=true;
 for(int i=0;i<16;++i)assert(capture());
 assert(!capture());assert(bounded_shader_dumps==0);
 value.ok=true;
 for(int i=0;i<128;++i)assert(capture());
 assert(!capture());
}
''')
        section = source[source.index('static const bool capture_failed_shader'):end]
        self.assertIn('diag-ps5-render-capture', section)
        self.assertIn('std::fclose(marker)', section)
        self.assertIn('"failed-" + std::to_string(getpid())', source)

    def test_actual_snapshot_order_bounds_and_no_mutation(self):
        header = (ROOT/'src/executor/ps5_desktop/agc_register_snapshot.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <unordered_map>
#include <string>
using namespace Lsx4::Ps5Desktop;
int main() {
 std::unordered_map<uint32_t,uint32_t> regs{{0xc8,0x928e6cd},{0x8,0x500706b},
  {0x2ff,0x42},{0x300,0x99},{0x2d5,0x02002000},{0x25b,0xdead},
  {0x3fff,1},{0x4000,2},{0xffffffff,3},{0x8ffff180,4}};
 const auto before=regs;
 auto* out=std::tmpfile(); assert(out);
 assert(WriteAgcRegisterBankSnapshot(out,"sh",regs));
 assert(WriteAgcRegisterBankSnapshot(out,"cx",regs));
 assert(WriteAgcRegisterBankSnapshot(out,"uc",regs));
 assert(!WriteAgcRegisterBankSnapshot(out,"guest",regs));
 assert(!WriteAgcRegisterBankSnapshot(nullptr,"sh",regs));
 assert(regs==before);
 std::rewind(out); std::string text; char line[128];
 while(std::fgets(line,sizeof(line),out)) text+=line;
 std::fclose(out);
 assert(text.find("sh 00000008 0500706b\n")!=std::string::npos);
 assert(text.find("sh 000000c8 0928e6cd\n")!=std::string::npos);
 assert(text.find("sh 000002ff 00000042\n")!=std::string::npos);
 assert(text.find("sh 00000300")==std::string::npos);
 assert(text.find("cx 00000300 00000099\n")!=std::string::npos);
 assert(text.find("uc 00003fff 00000001\n")!=std::string::npos);
 assert(text.find("uc 00004000")==std::string::npos);
 assert(text.find("8ffff180")==std::string::npos);
 assert(text.find("ffffffff")==std::string::npos);
 assert(text.find("sh 00000008")<text.find("sh 000000c8"));
 assert(text.find("sh 000000c8")<text.find("sh 000002ff"));
}
''')


if __name__ == '__main__':
    unittest.main()

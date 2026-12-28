"""Opt-in native code evidence is bounded and does not modify execution."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class Ps5NativeDump(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_production_window_parser_rejects_invalid_and_oversized_ranges(self):
        source = (ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text(encoding='utf-8')
        window = execution.block(source, 'struct NativeDumpWindow {') + ';'

        window = window.replace('/data/data/app.lsx4.android/files/lsx4-home/diag-jit-native-dump-range',
                                'native-dump-range-fixture.txt')
        self.execute(r'''
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <string>
''' + window + r'''
int main() {
 auto check=[](const char* value,bool valid){
  {std::ofstream f("native-dump-range-fixture.txt"); f<<value;}
  NativeDumpWindow w;
  assert((w.past_last>w.first)==valid);
  if(!valid)assert(!w.first&&!w.past_last);
 };
 check("0x920905b0a 0x920905b0b",true);
 check("1 1048577",true);
 for(auto value:{"","0 1","4 4","5 4","1 1048578","1x 4",
                 "1 4x","0x10000000000000000 4","1 18446744073709551616"})
  check(value,false);
 std::remove("native-dump-range-fixture.txt");
}
''')
        publisher = execution.block(source, 'void RegisterJitHelperPerfSymbol(')
        self.assertIn('dumped_records < 8 && code_size <= 16384', publisher)
        self.assertIn('if (!JitHelperPerfMapEnabled()', publisher)
        self.assertIn('#if defined(LSX4_PS5_DESKTOP_PATH)', publisher)
        self.assertIn('static const NativeDumpWindow dump_window;', publisher)

if __name__ == '__main__':
    unittest.main()

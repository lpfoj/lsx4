"""Execute the real RDNA SGPR snapshot: preserve s28:s29 SRT pointers."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class GraphicsUserData(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_complete_banks_and_count_encoding(self):
        header = (ROOT / 'src/executor/ps5_desktop/gen5_user_data.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
#include <map>
#include <algorithm>
using namespace Lsx4::Ps5Desktop;
int main() {
 std::map<uint32_t,uint32_t> regs;
 for(uint32_t base : {0x0cu,0x4cu,0x8cu,0xccu}) {
  for(uint32_t i=0;i<32;++i) regs[base+i]=(base<<16)|i;
  regs[base+28]=0x12345000;regs[base+29]=5;
  uint32_t reads=0;
  auto bank=CaptureGen5GraphicsUserData(base,[&](uint32_t reg) {
   assert(reg>=base&&reg<base+32);++reads;return regs.at(reg);
  });
  assert(bank.size()==32&&reads==32);
  assert(bank[0]==(base<<16)&&bank[15]==((base<<16)|15));
  assert((uint64_t(bank[29])<<32|bank[28])==0x512345000ull);
  assert(bank[31]==((base<<16)|31));
  std::array<uint32_t,64> compiler{};
  std::copy(bank.begin(),bank.end(),compiler.begin());
  assert(compiler[28]==0x12345000&&compiler[29]==5&&compiler[32]==0);
 }
 for(uint32_t n=0;n<64;++n) {
  auto encoded=((n&31)<<1)|((n>>5)<<27)|0x00400500;
  assert(Gen5GraphicsUserDataCount(encoded)==n);
  assert((n<=Gen5GraphicsUserData{}.size())==(n<=32));
 }
}
''')

    def test_runtime_captures_complete_bank_and_keys_declared_prefix_before_compile(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        for stage in ('vs', 'gs', 'es', 'export', 'ps'):
            self.assertIn('Gen5GraphicsUserData sh_' + stage + '_user_data', source)
        body = execution.block(source, 'const auto probe_graphics_stage =')
        self.assertIn('Gen5GraphicsUserData& user_data', body)
        self.assertIn('user_data_count > user_data.size()', body)
        self.assertLess(body.index('user_data_count > user_data.size()'), body.index('graphics_probe_cache.Find'))
        self.assertIn('user_data.data(), user_data_count', body)
        self.assertIn('Gen5DeclaredUserData(user_data, user_data_count)', body)
        self.assertIn('for (const auto word : declared_user_data)', body)
        self.assertIn('declared_user_data.begin(), declared_user_data.end()', body)
        self.assertIn('request.user_data_count = user_data_count', body)
        for base in ('0x0cu', '0x4cu', '0x8cu', '0xccu', 'export_user_data_register'):
            self.assertIn('capture_user_data(' + base + ')', source)


if __name__ == '__main__':
    unittest.main()

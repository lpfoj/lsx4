"""Execute native blend field decoding without Vulkan-dependent test doubles."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5Blend(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_factor_op_alpha_constants_and_inactive_fields(self):
        header = (ROOT / 'src/executor/ps5_desktop/agc_blend_contract.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 AgcBlendContract b;
 for(unsigned f=0;f<32;++f)for(unsigned op=0;op<8;++op){
  const auto bits=0x40000000u|f|(f<<8)|(op<<5);
  const bool valid=op<=4&&(op==2||op==3||AgcBlendFactorValid(f));
  assert(DecodeAgcBlend(bits,b)==valid);
  if(valid)assert(b.enabled&&b.color_operation==op&&b.alpha_operation==op&&
   b.dual_source==((op!=2&&op!=3)&&f>=15&&f<=18));
 }
 assert(DecodeAgcBlend(0x3fffffffu,b)&&!b.enabled&&!b.dual_source);
 assert(DecodeAgcBlend(0x60000000u|4u|(5u<<8)|(1u<<16)|(7u<<24)|(4u<<21),b));
 assert(b.source_color==4&&b.destination_color==5&&b.source_alpha==1&&b.destination_alpha==7&&b.alpha_operation==4);
 assert(!DecodeAgcBlend(0x60000000u|(7u<<21),b));
 auto constants=ReadAgcBlendConstants([](unsigned r){return std::bit_cast<uint32_t>(float(r-0x104));});
 assert(constants[0]==1&&constants[1]==2&&constants[2]==3&&constants[3]==4);
}
''')

    def test_production_uses_constants_and_rejects_unenabled_dual_source(self):
        source = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(encoding='utf-8')
        body = execution.block(source, 'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('DecodeAgcBlend(draw.blend_control, blend_contract)', body)
        self.assertIn('blend-dual-source-unavailable', body)
        self.assertLess(body.index('blend-dual-source-unavailable'), body.index('create_guest_buffers'))
        for channel in range(4):
            self.assertIn(f'draw.blend_constants[{channel}]', body)


if __name__ == '__main__':
    unittest.main()

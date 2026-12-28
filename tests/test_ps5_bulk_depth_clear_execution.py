"""Byte-exact bulk clear of original staging; no GPU ownership changes."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as native

BASE=Path(__file__).resolve().parents[1]/'src/executor/ps5_desktop'


class BulkDepthClear(unittest.TestCase):
    execute=native.ExactSnapshotRetry.execute

    def fixture(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(BASE/'agc_htile_uniform.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
'''

    def test_every_byte_value_unaligned_and_tails_equal_original_with_unchanged_guards(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned width:{1u,2u,4u})for(unsigned offset=0;offset<32;++offset)
 for(unsigned byte=0;byte<256;++byte)for(unsigned count:{0u,1u,3u,7u,17u,65u,257u}){
  const uint32_t value=byte|(uint32_t(byte^0x4d)<<8)|(uint32_t(byte^0x8b)<<16)|(uint32_t(byte^0xe1)<<24);
  std::vector<uint8_t>old(offset+width*count+37,0x93),bulk=old;
  assert(FillAgcDepthClearPlane({old.data()+offset,width*count},width,value));
  assert(FillAgcDepthClearPlane({bulk.data()+offset,width*count},width,value,true));
  assert(old==bulk);
 }
}
''')

    def test_full_native_planes_arbitrary_patterns_uniform_values_and_refusal_atomicity(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned width:{1u,2u,4u})
 for(uint32_t value:{0u,0xffffffffu,0x3f800000u,0x7fc01234u,0x01234567u,0xababababu}){
  std::vector<uint8_t>old(1920*1080*width+3,0x58),bulk=old;
  assert(FillAgcDepthClearPlane({old.data()+1,old.size()-3},width,value,false));
  assert(FillAgcDepthClearPlane({bulk.data()+1,bulk.size()-3},width,value,true));assert(old==bulk);
 }
 for(unsigned width:{0u,3u,5u,8u,32u}){std::array<uint8_t,35>bytes;bytes.fill(0x59);auto before=bytes;
  assert(!FillAgcDepthClearPlane(bytes,width,0x12345678,true)&&bytes==before);}
 for(unsigned width:{2u,4u}){std::array<uint8_t,35>bytes;bytes.fill(0x59);auto before=bytes;
  assert(!FillAgcDepthClearPlane(bytes,width,0x12345678,true)&&bytes==before);}
}
''')

    def test_actual_renderer_keeps_unaccepted_bulk_trial_disabled(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        call=source.index('if (depth_bytes[plane] && !FillAgcDepthClearPlane(')
        begin=source.rfind('        if (depth_clear_planes[plane]) {',0,call)
        self.assertGreater(begin,0)
        block=native.block(source[begin:],'        if (depth_clear_planes[plane]) {')
        self.assertIn('depth_bytes[plane],plane ? depth_htile.stencil_value : depth_htile.depth_bits,\n                    false)',block)
        self.assertIn('depth-clear-upload-range',block)
        self.assertIn('depth-complete-clear-layout',block)


if __name__=='__main__':unittest.main()

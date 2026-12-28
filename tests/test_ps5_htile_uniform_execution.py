"""Execute production full-footprint HTILE clear/expanded admission."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class HtileUniform(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_full_padding_keys_clear_values_atomic_and_alias_bounds(self):
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/agc_htile_uniform.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main(){
 assert(AgcHtileStorageBytes(1920,1080)==196608);
 assert(AgcHtileStorageBytes(3840,2160)==655360);
 assert(!AgcHtileStorageBytes(8193,1)&&!AgcHtileStorageBytes(1,0));
 AgcDepthAttachment d;d.active=true;d.htile_address=0x514050000;
 d.depth_address=0x513560000;d.stencil_address=0x513dd0000;
 d.width=1920;d.height=1080;d.depth_tile=d.stencil_tile=24;d.depth_format=3;
 AgcDepthRegisters r;r.present=(1u<<6)|(1u<<7)|(1u<<22);r.words[22]=0x40000;
 r.words[7]=0x3f800000;r.words[6]=0x80;r.words[9]=0x20000181;
 std::vector<uint8_t> bytes(AgcHtileStorageBytes(d.width,d.height));
 auto fill=[&](uint32_t p){for(size_t i=0;i<bytes.size();i+=4)std::memcpy(bytes.data()+i,&p,4);};
 AgcHtileUniform result;
 auto decode=[&](){return DecodeAgcHtileUniform(r,d,bytes,result);};
 fill(0xfffc0000);assert(!decode()&&result.clear_depth&&!result.clear_stencil);
 assert(result.depth_bits==0x3f800000&&result.expanded_word==0xfffc000f);
 fill(0xfffc000f);assert(!decode()&&!result.clear_depth&&!result.clear_stencil);
 r.words[9]&=~(1u<<29);fill(0xfffc00f0);
 assert(!decode()&&result.clear_depth&&result.clear_stencil&&result.stencil_value==0x80);
 assert(result.expanded_word==0xfffff3ff);
 fill(0xfffff3ff);assert(!decode()&&!result.clear_depth&&!result.clear_stencil);
 fill(0xfffc03f0);assert(!decode()&&result.clear_depth&&!result.clear_stencil);
 fill(0xfffc00ff);assert(!decode()&&!result.clear_depth&&result.clear_stencil);
 fill(0xfffc01f0);assert(decode());fill(0xfffc00f5);assert(decode());
 fill(0xfffc00f0);auto saved=result.expanded_word;
 bytes.back()^=1;assert(decode()&&result.expanded_word==saved);bytes.back()^=1;
 auto short_copy=bytes;short_copy.resize(240*135*4);
 assert(DecodeAgcHtileUniform(r,d,short_copy,result)); // visible tiles aren't the allocation
 r.words[22]|=1u;assert(decode());r.words[22]=0x40000;
 r.present&=~(1u<<22);assert(decode());r.present|=1u<<22;
 r.words[7]=0x7fc00000;assert(decode());r.words[7]=0xbf800000;
 assert(!decode()&&result.depth_bits==0);r.words[7]=0x40000000;
 assert(!decode()&&result.depth_bits==0x3f800000);
 d.depth_format=1;r.words[7]=0x3f000000;
 assert(!decode()&&result.depth_bits==32768);
 std::vector<uint8_t> plane(8);
 assert(FillAgcDepthClearPlane(plane,2,result.depth_bits));
 for(size_t i=0;i<plane.size();i+=2)assert(plane[i]==0&&plane[i+1]==128);
 assert(!FillAgcDepthClearPlane(plane,3,0));
 assert(AgcDepthRangesOverlap(10,2,11,2));
 assert(!AgcDepthRangesOverlap(10,2,12,2));
 assert(AgcDepthRangesOverlap(UINT64_MAX-2,4,10,2));
 assert(!AgcDepthRangesOverlap(0,10,1,2));
}
''')
    def test_real_consumer_publishes_planes_before_metadata_after_retirement(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        graphics=execution.block(text,'bool ExecuteVulkanGen5Graphics(')
        self.assertNotIn('return reject("depth-htile-attachment-required")',graphics)
        self.assertIn('DecodeAgcHtileUniform(draw.depth_registers,depth_attachment,',graphics)
        self.assertIn('const auto htile_size=AgcHtileStorageBytes(render_width,render_height)',graphics)
        self.assertIn('depth_htile_snapshot.data(),depth_htile_snapshot.size()',graphics)
        self.assertIn('tiled=depth_guest_snapshots[plane];depth_alias=true;',graphics)
        retire=graphics.index('result = SubmitCommandBuffersAndRetire(')
        plane=graphics.index('write_bytes(memory_context,depth_addresses[plane]')
        meta=graphics.index('copied &= write_bytes(memory_context,depth_attachment.htile_address')
        self.assertLess(retire,plane);self.assertLess(plane,meta)
        self.assertIn('if (copied&&!depth_htile_snapshot.empty())',graphics)
        self.assertIn('(!written&&!materialized)',graphics)
        self.assertIn('depth-writable-attachment-alias',graphics)
        self.assertIn('depth-sampled-alias-contract',graphics)
        for resource in ('color','buffer','flat','image','index','vertex-fetch'):
            self.assertIn('htile-'+resource+'-alias-contract',graphics)
        for resource in ('flat','index','vertex-fetch'):
            self.assertIn('depth-'+resource+'-alias-contract',graphics)
        self.assertLess(graphics.index('htile-color-alias-contract'),retire)
        self.assertLess(graphics.index('htile-vertex-fetch-alias-contract'),retire)
if __name__=='__main__':unittest.main()

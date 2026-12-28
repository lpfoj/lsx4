"""Execute guest depth/stencil contract, including frozen Astro register state."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]

class DepthAttachment(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_depth_stencil_exact_address_state_and_atomic_rejection(self):
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/agc_depth_attachment.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::unordered_map<uint32_t,uint32_t> cx{
  {0,0},{2,0},{5,0x05140500},{7,0x0437077f},{0x10,0xa0000183},
  {0x11,0x20000181},{0x12,0x05135600},{0x13,0x0513dd00},
  {0x14,0x05135600},{0x15,0x0513dd00},{0x200,0x007007b1},
  {0x10b,0x30},{0x10c,0x0080ff80},{0x10d,0x0080ff80},{0x205,0x240}};
 auto read=[&](uint32_t r){return cx.contains(r)?cx.at(r):0u;};
 auto has=[&](uint32_t r){return cx.contains(r);};
 AgcDepthAttachment d;
 auto decode=[&](){return DecodeAgcDepthAttachment(ReadAgcDepthRegisters(read,has),d);};
 assert(!decode()&&d.active&&d.stencil_test&&!d.depth_test);
 assert(d.depth_address==0x513560000&&d.stencil_address==0x513dd0000&&d.htile_address==0x514050000);
 assert(d.width==1920&&d.height==1080&&d.depth_format==3&&d.depth_tile==24&&d.stencil_tile==24);
 assert(d.front.reference==0x80&&d.front.write_mask==0x80&&d.front.pass==2&&d.front.compare==7);
 cx[0x200]=0x007007b6;assert(!decode()&&d.depth_test&&d.depth_write&&d.depth_compare==3);
 cx[2]=0x03000000;assert(!decode()&&!d.depth_write&&!d.stencil_test);
 cx[2]=0;cx[0x1a]=5;cx[0x1c]=5;assert(!decode()&&d.depth_address==0x50513560000);
 cx.erase(0x1a);cx.erase(0x1c);
 const auto old=d.depth_address;
 for(auto reg:{0u,2u,5u,7u,0x12u,0x14u,0x205u}){
  auto saved=cx.at(reg);cx.erase(reg);assert(decode()&&d.depth_address==old);cx[reg]=saved;
 }
 cx[0x14]++;assert(decode()&&d.depth_address==old);cx[0x14]--;
 for(auto control:{0x40000000u,0xc0000000u,0x007007beu}){cx[0x200]=control;assert(decode());}
 cx[0x200]=0x007007b6;
 for(auto render:{1u,2u,4u,8u,0x1000u}){cx[0]=render;assert(decode());}cx[0]=0;
 cx[2]=1u<<13;assert(decode());cx[2]=1u|(1u<<13);assert(decode());cx[2]=0;
 cx[0x10]=0xa0000182;assert(decode());cx[0x10]=0xa0000187;assert(decode());cx[0x10]=0xa0000183;
 cx[0x205]|=0x800;assert(decode());cx[0x205]&=~0x800u;
 cx[0x10]=0;cx[0x11]=0;assert(!decode()&&!d.active);
}
''')
    def test_rasterized_stencil_clear_preserves_writable_plane_contract(self):
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/agc_depth_attachment.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::unordered_map<uint32_t,uint32_t> cx{
  {0,0x22},{2,0},{7,0x0437077f},{0x10,0x183},{0x11,0x181},
  {0x12,0x05135600},{0x13,0x0513dd00},{0x14,0x05135600},{0x15,0x0513dd00},
  {0xa,0x1234abcd},{0x200,0},{0x205,0x240}};
 auto read=[&](uint32_t r){return cx.contains(r)?cx.at(r):0u;};
 auto has=[&](uint32_t r){return cx.contains(r);};
 AgcDepthAttachment d;
 auto decode=[&](){return DecodeAgcDepthAttachment(ReadAgcDepthRegisters(read,has),d);};
 // No ordinary stencil state or reference registers are required by a clear.
 assert(!decode() && d.active && d.stencil_test && !d.depth_test && !d.depth_write);
 assert(d.stencil_address==0x513dd0000 && d.depth_address==0x513560000);
 for(auto face:{d.front,d.back}){
  assert(face.compare==7 && face.fail==2 && face.pass==2 && face.depth_fail==2);
  assert(face.reference==0xcd && face.compare_mask==255 && face.write_mask==255);
 }
 cx[0x200]=0x007007b7;cx[0x10b]=0xfff;cx[0x10c]=0;cx[0x10d]=0;
 assert(!decode() && d.front.pass==2 && !d.depth_test && !d.depth_write);
 cx[2]=0x01000000;assert(!decode()); // Read-only Z does not prevent stencil writes.
 const auto old=d.stencil_address;
 cx[2]=0x02000000;assert(decode() && d.stencil_address==old);cx[2]=0;
 cx.erase(0xa);assert(decode() && d.stencil_address==old);cx[0xa]=3;
 cx[0x11]=0;assert(decode());cx[0x10]=0;assert(decode());cx[0x11]=0x181;
 assert(!decode() && !d.depth_address && d.stencil_address==old);
 for(auto unsupported:{1u,4u,8u,0x1000u}){cx[0]=0x22|unsupported;assert(decode());}
 cx[0]=0x22;cx.erase(0x13);assert(decode());
}
''')

    def test_stencil_operations_do_not_drop_unrepresentable_writes(self):
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/agc_depth_attachment.h').as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 uint32_t out=42;
 assert(DecodeAgcStencilOperation(2,255,0,out)&&out==2);
 assert(!DecodeAgcStencilOperation(2,128,0,out)&&out==2);
 assert(DecodeAgcStencilOperation(4,128,128,out)&&out==2);
 assert(!DecodeAgcStencilOperation(4,128,0,out));
 for(unsigned op:{5u,6u,8u,9u}){
  assert(!DecodeAgcStencilOperation(op,0,2,out));
  assert(DecodeAgcStencilOperation(op,0,1,out));
 }
 for(unsigned op=10;op<16;++op)assert(!DecodeAgcStencilOperation(op,0,0,out));
}
''')

    def test_actual_consumer_uses_attachment_and_retired_planes(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        graphics=execution.block(text,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('DecodeAgcDepthAttachment(draw.depth_registers,depth_attachment)',graphics)


        self.assertIn('if (!adopt_depth && depth_attachment.htile_address)',graphics)
        self.assertIn('DecodeAgcHtileUniform(',graphics)
        self.assertIn('VK_FORMAT_D32_SFLOAT_S8_UINT',graphics)
        self.assertNotIn('VK_FORMAT_D24_UNORM_S8_UINT',graphics)
        self.assertIn('depth_attachment.active?&depth_ref:nullptr',graphics)
        self.assertIn('depth_attachment.active?&depth_state:nullptr',graphics)
        self.assertIn('stencil_face(depth_attachment.front),stencil_face(depth_attachment.back)',graphics)
        self.assertIn('VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT',graphics)
        self.assertIn('VK_PIPELINE_STAGE_EARLY_FRAGMENT_TESTS_BIT|VK_PIPELINE_STAGE_LATE_FRAGMENT_TESTS_BIT',graphics)
        retirement=graphics.index('result = SubmitCommandBuffersAndRetire(')
        publication=graphics.index('write_bytes(memory_context,depth_addresses[plane]')
        self.assertLess(retirement,publication)
        self.assertIn('copied &= TransformGen5GuestImage(false,',graphics)
        self.assertIn('auto& snapshot=depth_guest_snapshots[plane]; // keep non-texel padding',graphics)
        self.assertIn('copied &=',graphics[publication:])
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertIn('.depth_registers = Lsx4::Ps5Desktop::ReadAgcDepthRegisters(',runtime)

if __name__=='__main__':unittest.main()

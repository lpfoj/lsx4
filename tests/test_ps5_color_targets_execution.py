"""Exercise register decoding and native multi-attachment publication contracts."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class ColorTargets(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_depth_only_shader_ignores_stale_cb_without_weakening_other_routes(self):
        header=(ROOT/'src/executor/ps5_desktop/agc_color_targets.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
struct Draw {
 bool native_raster_domain{true}; AgcColorMetadata color_metadata;
 uint64_t target_address{0x5794c0000};
 uint32_t target_width{3840},target_height{2160},color_write_mask{15};
 // The real depth/stencil registers and shader resource bindings are untouched.
 uint64_t depth_address{0x513560000}; uint32_t depth_width{1920},depth_height{1080};
};
int main(){
 Draw before;before.color_metadata.mode=AgcColorMode::Normal;
 auto d=before;DiscardUnwrittenAgcColorTarget(d,0);
 assert(!d.target_address&&!d.target_width&&!d.target_height&&!d.color_write_mask);
 assert(d.color_metadata.mode==AgcColorMode::Disabled);
 assert(d.depth_address==before.depth_address&&d.depth_width==1920&&d.depth_height==1080);
 for(auto mask:{1u,2u,128u,255u}) {
  d=before;DiscardUnwrittenAgcColorTarget(d,mask);
  assert(d.target_address==before.target_address&&d.target_width==3840&&d.color_write_mask==15);
 }
 for(auto mode:{AgcColorMode::Metadata,AgcColorMode::Unsupported,AgcColorMode::Legacy,AgcColorMode::Disabled}) {
  d=before;d.color_metadata.mode=mode;DiscardUnwrittenAgcColorTarget(d,0);
  assert(d.target_address==before.target_address&&d.color_metadata.mode==mode);
 }
 d=before;d.native_raster_domain=false;DiscardUnwrittenAgcColorTarget(d,0);
 assert(d.target_address==before.target_address&&d.color_metadata.mode==AgcColorMode::Normal);
}
''')
        body=execution.block((ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(),
                             'bool ExecuteVulkanGen5Graphics(')
        self.assertLess(body.index('DiscardUnwrittenAgcColorTarget(draw, pixel_program.mrt_output_mask)'),
                        body.index('const bool native_colors='))
        self.assertIn('return reject("depth-raster-extent")',body)
        self.assertIn('if (has_color_target)',body)

    def test_sparse_slots_missing_registers_extents_and_masks(self):
        header=(ROOT/'src/executor/ps5_desktop/agc_color_targets.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <map>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::map<unsigned,unsigned> r;
 auto read=[&](unsigned i){auto p=r.find(i);return p==r.end()?0u:p->second;};
 auto has=[&](unsigned i){return r.contains(i);};
 assert(!ReadAgcColorTargets(read,has).valid);
 r[0x8e]=0;auto empty=ReadAgcColorTargets(read,has);assert(empty.valid&&empty.count==0);
 auto slot=[&](unsigned s,unsigned address,unsigned format){
   r[0x318+s*15]=address;r[0x390+s]=5;r[0x31c+s*15]=format<<2;
   r[0x3b0+s]=(1919<<14)|1079;r[0x3b8+s]=27<<14;r[0x1e0+s]=0;
 };
 slot(0,0x140800,12);slot(1,0x150800,3);r[0x8e]=0x3f;
 auto pair=ReadAgcColorTargets(read,has);
 assert(pair.valid&&pair.enabled==3&&pair.count==2);
 assert(pair.slots[0].mask==15&&pair.slots[1].mask==3);
 assert(pair.slots[1].width==1920&&pair.slots[1].height==1080&&pair.slots[1].tile==27);
 assert(pair.slots[1].address==(5ull<<40|0x150800ull<<8));
 r[0x8e]=0xf0000000;slot(7,0x180000,10);auto sparse=ReadAgcColorTargets(read,has);
 assert(sparse.valid&&sparse.count==8&&sparse.enabled==128&&sparse.slots[0].address==0);
 r.erase(0x1e7);assert(!ReadAgcColorTargets(read,has).valid);r[0x1e7]=0;
 r[0x3b7]=0x3fffffff;assert(!ReadAgcColorTargets(read,has).valid);r[0x3b7]=0;
 r[0x31c+7*15]=0;assert(!ReadAgcColorTargets(read,has).valid);
}
''')

    def test_feature_gate_is_vendor_independent(self):
        profile=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        types=(ROOT/'funnel-arm/src/common/types.h').as_posix()
        profile=profile.replace('#include "common/types.h"',f'#include "{types}"')
        self.execute(profile+r'''
#include <cassert>
int main(){using namespace Vulkan;
 for(auto family:{MobileDriverFamily::ArmProprietary,MobileDriverFamily::QualcommProprietary}) {
  CapabilityProfile p;p.mobile_driver_family=family;
  assert(!p.independent_color_attachments);
  assert(IndependentColorAttachmentsAvailable(true,true,true,true,8));
  assert(!IndependentColorAttachmentsAvailable(false,true,true,true,8));
  assert(!IndependentColorAttachmentsAvailable(true,false,true,true,8));
  assert(!IndependentColorAttachmentsAvailable(true,true,false,true,8));
  assert(!IndependentColorAttachmentsAvailable(true,true,true,false,8));
  assert(!IndependentColorAttachmentsAvailable(true,true,true,true,1));
 }
}
''')

    def test_metadata_range_preflight_is_atomic_and_rejects_cross_slot_alias(self):
        header=(ROOT/'src/executor/ps5_desktop/agc_color_targets.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 AgcColorTargets c;c.valid=true;c.enabled=3;c.count=2;
 c.slots[0].address=0x10000;c.slots[1].address=0x20000;
 auto bytes=[](const auto&){return 4096u;};
 std::vector<AgcColorMemoryRange> out;
 assert(PlanAgcColorMemory(c,bytes,out)&&out.size()==2);
 c.slots[1].metadata.dcc=true;c.slots[1].metadata.dcc_address=0x10010;
 assert(!PlanAgcColorMemory(c,bytes,out)&&out.size()==2); // output unchanged
 c.slots[1].metadata.dcc_address=0x30000;
 assert(PlanAgcColorMemory(c,bytes,out)&&out.size()==3&&out.back().bytes==16);
 c.slots[0].metadata.cmask=true;c.slots[0].width=c.slots[0].height=64;
 c.slots[0].metadata.cmask_address=0x30000;
 assert(!PlanAgcColorMemory(c,bytes,out)); // metadata-to-metadata overlap
 c.slots[0].metadata.cmask_address=0x40000;
 assert(PlanAgcColorMemory(c,bytes,out)&&out.size()==4);
 c.slots[1].address=UINT64_MAX-2000;
 assert(!PlanAgcColorMemory(c,bytes,out));
 c.slots[1].address=0x10fff;assert(!PlanAgcColorMemory(c,bytes,out));
 c.slots[1].address=0x11000;assert(PlanAgcColorMemory(c,bytes,out)); // adjacent valid
}
''')

    def test_single_draw_and_retired_attachment_publication(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('color_count, attachment_refs.data()',body)
        self.assertIn('color_count, color_blends.data()',body)
        self.assertIn('VK_ATTACHMENT_UNUSED',body)
        self.assertIn('color-attachment-overlap',body)
        self.assertIn('depth-color-attachment-alias',body)
        self.assertIn('color-attachment-load',body)
        self.assertIn('color-image-write-alias',body)
        self.assertIn('color-secondary-metadata-contract',body)
        self.assertIn('secondary-blend-format-unavailable',body)
        self.assertIn('color-metadata-image-alias',body)
        self.assertIn('color-metadata-depth-alias',body)
        self.assertLess(body.index('PlanAgcColorMemory('),body.index('MaterializeGen5ColorMetadata('))
        self.assertLess(body.index('color-image-write-alias'),body.index('"color-dcc-load-contract"'))
        self.assertLess(body.index('"color-secondary-metadata-contract"'),body.index('if (!load_guest_buffers())'))
        self.assertLess(body.index('SubmitCommandBuffersAndRetire('),body.index('"-after"'))
        self.assertIn('snapshot,color.tile,render_width,render_height,image.element_bytes,true,0u,!staging.cached_readback',body)
        self.assertIn('std::array<Gen5AttachmentSnapshot,8> color_snapshots',body)
        self.assertLess(body.index('snapshot.Read(attachment_pool,image.guest_size'),
                        body.index('SubmitCommandBuffersAndRetire('))

        self.assertEqual(body.count('vkCmdDrawIndexed('),1)
        self.assertEqual(body.count('vkCmdDraw('),2)

if __name__=='__main__':unittest.main()

"""Execute the production narrow DB omission policy and check all consumers."""
from pathlib import Path
import unittest
from tests.test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]
VK = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'


class InertDepthAttachment(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_always_read_only_is_the_only_admitted_case(self):
        self.execute(r'''
#include <algorithm>
#include <cassert>
#include "HEADER"
enum class Compare {Never, Less, Equal, LessEqual, Greater, NotEqual, GreaterEqual, Always};
struct Depth {
 bool depth_enable=true, depth_write_enable=false, depth_bounds_enable=false, stencil_enable=false;
 Compare depth_func=Compare::Always;
 bool enable_color_writes_on_depth_fail=false, disable_color_writes_on_depth_pass=false;
};
struct Control {
 bool depth_clear_enable=false, stencil_clear_enable=false, depth_copy=false, stencil_copy=false;
 bool resummarize_enable=false, decompress_enable=false;
};
struct Override {
 bool force_z_read=false, force_stencil_read=false, force_z_dirty=false, force_stencil_dirty=false;
 bool force_z_valid=false, force_stencil_valid=false, force_color_kill=false;
};
struct Buffer {bool valid=true; constexpr bool DepthValid() const { return valid; }};
struct Regs {Depth depth_control; Control depth_render_control; Override depth_render_override;
 Buffer depth_buffer;};
int main() {
 using Vulkan::CanOmitInertDepthAttachment;
 constexpr Regs original{};
 static_assert(CanOmitInertDepthAttachment(original));
 for (int c=0; c<8; ++c) {
   Regs r; r.depth_control.depth_func=static_cast<Compare>(c);
   assert(CanOmitInertDepthAttachment(r)==(c==7));
 }
 for (auto member : {&Depth::depth_write_enable, &Depth::depth_bounds_enable,
                    &Depth::stencil_enable, &Depth::enable_color_writes_on_depth_fail,
                    &Depth::disable_color_writes_on_depth_pass}) {
   Regs r; r.depth_control.*member=true; assert(!CanOmitInertDepthAttachment(r));
 }
 for (auto member : {&Control::depth_clear_enable, &Control::stencil_clear_enable,
                    &Control::depth_copy, &Control::stencil_copy,
                    &Control::resummarize_enable, &Control::decompress_enable}) {
   Regs r; r.depth_render_control.*member=true; assert(!CanOmitInertDepthAttachment(r));
 }
 for (auto member : {&Override::force_z_read, &Override::force_stencil_read,
                    &Override::force_z_dirty, &Override::force_stencil_dirty,
                    &Override::force_z_valid, &Override::force_stencil_valid,
                    &Override::force_color_kill}) {
   Regs r; r.depth_render_override.*member=true; assert(!CanOmitInertDepthAttachment(r));
 }
 Regs r; r.depth_control.depth_enable=false; assert(!CanOmitInertDepthAttachment(r));
 r={}; r.depth_buffer.valid=false; assert(!CanOmitInertDepthAttachment(r));
 // Inert 16x16 DB must not crop a fullscreen color pass. Rejecting DB still does.
 auto width=[](const Regs& v) {return CanOmitInertDepthAttachment(v) ? 1280 : std::min(1280,16);};
 assert(width(original)==1280);
 r={}; r.depth_control.depth_func=Compare::Less; assert(width(r)==16);
 // Exhaust all core test bits and compare ops, not just the positive example.
 for (unsigned bits=0; bits<128; ++bits) for (int c=0; c<8; ++c) {
   r={}; r.depth_control.depth_enable=bits&1; r.depth_buffer.valid=bits&2;
   r.depth_control.depth_write_enable=bits&4; r.depth_control.depth_bounds_enable=bits&8;
   r.depth_control.stencil_enable=bits&16;
   r.depth_control.enable_color_writes_on_depth_fail=bits&32;
   r.depth_control.disable_color_writes_on_depth_pass=bits&64;
   r.depth_control.depth_func=static_cast<Compare>(c);
   assert(CanOmitInertDepthAttachment(r)==(bits==3 && c==7));
 }
}
'''.replace('HEADER', (VK / 'vk_inert_depth_attachment.h').as_posix()))

    def test_pipeline_rendering_and_dynamic_state_share_policy(self):
        cache = (VK / 'vk_pipeline_cache.cpp').read_text()
        raster = (VK / 'vk_rasterizer.cpp').read_text()
        refresh = block(cache, 'bool PipelineCache::RefreshGraphicsKey(')
        self.assertIn('!CanOmitInertDepthAttachment(regs)', refresh)
        self.assertIn('const bool depth_test = depth_enabled;', refresh)
        self.assertIn('db_enabled && regs.depth_buffer.DepthValid()', refresh)
        resolve = block(cache, 'bool PipelineCache::ResolveGraphicsSamples(')
        self.assertIn('!CanOmitInertDepthAttachment(regs)', resolve)
        prepare = block(raster, 'void Rasterizer::PrepareRenderState(')
        self.assertIn('if (!omit_inert_depth &&', prepare)
        self.assertIn('db_desc.first = {};', prepare)
        dynamic = block(raster, 'void Rasterizer::UpdateDepthStencilState() const')
        self.assertIn('!CanOmitInertDepthAttachment(regs)', dynamic)
        self.assertIn('SetDepthTestEnabled(depth_test_enabled)', dynamic)
        self.assertIn('regs.depth_control.stencil_enable && regs.depth_buffer.StencilValid()', dynamic)
        serial = (VK / 'vk_pipeline_serialization.cpp').read_text()
        self.assertIn('PipelineKeyVersion = 6u', serial)


if __name__ == '__main__':
    unittest.main()

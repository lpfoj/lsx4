"""Execute the production clear policy; stale requests must not destroy Z."""
from pathlib import Path
import unittest
from tests.test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]
VK = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'


class DepthClearPermission(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_guest_write_permission_and_independent_htile_clear(self):
        self.execute(r'''
#include <cassert>
#include "HEADER"
struct Regs {
    struct { bool depth_clear_enable; } depth_render_control{};
    struct { bool depth_enable, depth_write_enable; } depth_control{};
};
int main() {
    using Vulkan::ShouldClearDepthAttachment;
    for (unsigned bits = 0; bits < 16; ++bits) {
        Regs r;
        r.depth_render_control.depth_clear_enable = bits & 1;
        r.depth_control.depth_enable = bits & 2;
        r.depth_control.depth_write_enable = bits & 4;
        const bool meta = bits & 8;
        const bool actual = ShouldClearDepthAttachment(r, meta);
        assert(actual == (meta || (bits & 7) == 7));
        // Model an existing pixel: a disabled write must retain its depth.
        float z = 0.375f;
        if (actual) z = 1.0f;
        if (!meta && !(bits & 4)) assert(z == 0.375f);
        // Real guest clears and HTILE initialization must remain intact.
        if (meta || (bits & 7) == 7) assert(z == 1.0f);
    }
    constexpr Regs stale{{true}, {true, false}};
    static_assert(!ShouldClearDepthAttachment(stale, false));
    static_assert(ShouldClearDepthAttachment(stale, true));
}
'''.replace('HEADER', (VK / 'vk_depth_clear_policy.h').as_posix()))

    def test_attachment_consumes_policy_without_changing_replay_or_stencil(self):
        source = (VK / 'vk_rasterizer.cpp').read_text()
        begin = block(source, 'RenderState Rasterizer::BeginRendering(')
        self.assertIn('const bool is_depth_clear = ShouldClearDepthAttachment(', begin)
        self.assertIn('regs, texture_cache.IsMetaCleared(htile_address, slice)', begin)
        self.assertIn('texture_cache.TouchMeta(htile_address, slice, false)', begin)
        self.assertIn('is_depth_clear || Libraries::GnmDriver::ExecutorReplayActive()', begin)
        self.assertIn('const bool is_stencil_clear = regs.depth_render_control.stencil_clear_enable;', begin)
        self.assertIn('attachment.depth_clear = depth_clear;', begin)


if __name__ == '__main__':
    unittest.main()

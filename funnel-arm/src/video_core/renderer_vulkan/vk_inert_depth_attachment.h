// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

namespace Vulkan {

// A registered DB is not necessarily a dependency of a draw. Binding a smaller
// inert DB would incorrectly clamp the color render area, and its sample count
// would constrain an otherwise color-only pass. Keep the original path for all
// rejecting/writing tests, stencil, and DB maintenance/override operations.
// This deliberately handles less than the broader depth/stencil rewrite in
// cuesta4/shadPS4 (eccbeae3): only the exact, side-effect-free Always case.
template <typename Regs>
constexpr bool CanOmitInertDepthAttachment(const Regs& regs) {
    const auto& depth = regs.depth_control;
    const auto& control = regs.depth_render_control;
    const auto& override = regs.depth_render_override;
    using Compare = decltype(depth.depth_func);
    return depth.depth_enable && regs.depth_buffer.DepthValid() &&
           depth.depth_func == Compare::Always && !depth.depth_write_enable &&
           !depth.depth_bounds_enable && !depth.stencil_enable &&
           !depth.enable_color_writes_on_depth_fail &&
           !depth.disable_color_writes_on_depth_pass &&
           !control.depth_clear_enable && !control.stencil_clear_enable &&
           !control.depth_copy && !control.stencil_copy &&
           !control.resummarize_enable && !control.decompress_enable &&
           !override.force_z_read && !override.force_stencil_read &&
           !override.force_z_dirty && !override.force_stencil_dirty &&
           !override.force_z_valid && !override.force_stencil_valid &&
           !override.force_color_kill;
}

} // namespace Vulkan

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

namespace Vulkan {

// DB_RENDER_CONTROL is persistent guest state. Its clear request is not itself
// permission to write Z: a draw must also enable depth testing and depth writes.
// A pending HTILE clear is independent and still initializes the attachment.
// Reference: cuesta4/eltutz as integrated in gow3_pc af5930a0, vk_rasterizer.cpp.
template <typename Regs>
constexpr bool ShouldClearDepthAttachment(const Regs& regs, bool meta_cleared) {
    return meta_cleared || (regs.depth_render_control.depth_clear_enable &&
                            regs.depth_control.depth_enable &&
                            regs.depth_control.depth_write_enable);
}

} // namespace Vulkan

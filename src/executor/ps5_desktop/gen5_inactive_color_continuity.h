// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "agc_color_targets.h"
#include "gen5_pending_depth_carry.h"

namespace Lsx4::Ps5Desktop {




template<class Draw, class Pending, class Device, class Format, class Storage>
bool CanKeepGen5InactiveColor(const Draw& draw, const Pending& pending,
        const AgcDepthAttachment& depth, Device device, std::uint64_t generation,
        Format&& format, Storage&& storage) {
    if (!draw.native_raster_domain || draw.color_metadata.mode != AgcColorMode::Normal ||
            !draw.color_targets.present || !draw.color_targets.valid ||
            draw.color_targets.count != 1u || draw.color_targets.enabled != 1u || draw.target_slot ||
            !draw.target_address || !depth.active || draw.target_width != depth.width ||
            draw.target_height != depth.height || !pending.active || pending.stale || pending.mask != 1u ||
            pending.readonly_depth_input || !generation ||
            !CanCarryGen5PendingDepth(pending, device, depth, depth.width, depth.height,
                true, true, storage)) return false;
    const auto& color = draw.color_targets.slots[0];
    if (draw.color_metadata.dcc || draw.color_metadata.cmask || color.metadata.dcc || color.metadata.cmask ||
            color.metadata.mode != AgcColorMode::Normal || color.address != draw.target_address ||
            color.width != depth.width || color.height != depth.height || color.tile != draw.target_tile_mode ||
            color.format != draw.target_format || color.number != draw.target_number_type ||
            color.order != draw.target_channel_order || color.blend != draw.blend_control ||
            color.mask != draw.color_write_mask) return false;
    const auto resolved = format(color.format, color.number, color.order);
    const auto& owner = pending.slots[0];
    const auto bytes = storage(depth.width, depth.height, color.tile, resolved.element_bytes);
    return resolved.element_bytes && bytes && owner.image && owner.memory && owner.view &&
        owner.address == color.address && owner.tile == color.tile &&
        owner.element_bytes == resolved.element_bytes && owner.guest_size == bytes &&
        owner.linear_size == std::size_t(depth.width) * depth.height * resolved.element_bytes &&
        owner.sampled_creation.admitted && owner.sampled_creation.generation == generation &&
        owner.sampled_creation.image.format == resolved.vulkan;
}
}
#endif

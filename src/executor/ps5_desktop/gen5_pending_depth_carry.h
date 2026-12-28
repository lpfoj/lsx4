// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "agc_depth_attachment.h"
#include <array>
#include <cstddef>
#include <cstdint>

namespace Lsx4::Ps5Desktop {




template<class Pending, class Device, class StorageBytes>
bool CanCarryGen5PendingDepth(const Pending& pending, Device device,
        const AgcDepthAttachment& next, std::uint32_t width, std::uint32_t height,
        bool enabled, bool deferred_depth, StorageBytes&& storage_bytes) {
    if (!enabled || !deferred_depth || !next.active || !pending.active ||
            pending.stale || !pending.depth || !device || pending.device != device ||
            pending.width != width || pending.height != height ||
            next.width != width || next.height != height ||
            !pending.depth_image.image || !pending.depth_image.memory || !pending.depth_image.view ||
            pending.htile_address != next.htile_address) return false;
    const std::array addresses{next.depth_address, next.stencil_address};
    const std::array tiles{next.depth_tile, next.stencil_tile};
    const std::array bytes{next.depth_format == 1u ? 2u : next.depth_format == 3u ? 4u : 0u,
        next.stencil_address ? 1u : 0u};
    const auto aspect = (next.depth_address ? 2u : 0u) | (next.stencil_address ? 4u : 0u);
    if (!aspect || pending.depth_aspect != aspect || pending.depth_addresses != addresses ||
            pending.depth_tiles != tiles || pending.depth_bytes != bytes) return false;
    for (unsigned plane = 0; plane < 2; ++plane) {
        const auto guest_bytes = bytes[plane] ? storage_bytes(width, height, tiles[plane], bytes[plane]) : 0u;
        const auto linear_bytes = std::size_t(width) * height * bytes[plane];
        if ((bytes[plane] && (!guest_bytes || !addresses[plane] ||
                addresses[plane] > UINT64_MAX - guest_bytes)) ||
                pending.depth_guest_sizes[plane] != guest_bytes ||
                pending.depth_linear_sizes[plane] != linear_bytes) return false;
    }
    return true;
}
}
#endif

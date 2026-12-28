// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstddef>
#include <cstdint>

namespace Lsx4::Ps5Desktop {






template<class Images>
bool Gen5HasFreshTileColorOwner(bool selected, bool deferred, bool adopted,
        bool depth_only, bool stale, unsigned count, std::uint32_t mask,
        const Images& images) noexcept {
    if (!selected || !deferred || adopted || depth_only || stale || !count ||
            count > images.size() || count > 8 || !mask || (mask >> count))
        return false;
    for (unsigned slot = 0; slot < count; ++slot) if (mask & (1u << slot)) {
        const auto& image = images[slot];
        if (image.pending_adopted || !image.image || !image.memory || !image.view ||
                !image.linear_size || !image.guest_size || !image.element_bytes)
            return false;
    }
    return true;
}

template<class Image>
bool Gen5HasFreshTileDepthOwner(bool fresh_colors, bool deferred_depth,
        bool readonly_borrow, const Image& image) noexcept {
    return fresh_colors && deferred_depth && !readonly_borrow &&
        !image.pending_adopted && image.image && image.memory && image.view;
}
}
#endif

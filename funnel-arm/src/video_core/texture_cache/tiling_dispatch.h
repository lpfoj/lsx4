// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>

namespace VideoCore {

// Host tiling kernels operate on a linear array, not guest workgroup coordinates.
// Preserve the one-row path for small images; fold oversized arrays into rows.
// Vulkan guarantees at least 65535 groups on each axis, so a uint32 element
// count (64 elements/group) fits in two dimensions on every conformant device.
constexpr std::array<std::uint32_t, 2> TilingDispatchDimensions(
    std::uint32_t elements, std::uint32_t max_x) {
    assert(max_x != 0);
    const auto groups = elements / 64 + (elements % 64 != 0);
    if (groups == 0) {
        return {0, 1};
    }
    const auto x = std::min(groups, max_x);
    return {x, groups / x + (groups % x != 0)};
}

} // namespace VideoCore

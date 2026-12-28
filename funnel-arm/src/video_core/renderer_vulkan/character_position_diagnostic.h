// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>

namespace Vulkan {
// Capture selection only, never a rendering/driver workaround. Known remaining
// direct character draws from the retained CUSA00785 command journal. The four
// previously observed head/hair passes (3720/5745) are deliberately excluded.
inline bool IsRemainingCharacterPositionDiagnostic(std::uint32_t vs, std::uint32_t fs,
                                                   std::uint32_t indices) {
    if (vs == 0xca23f108u && fs == 0x03c48db6u) {
        return indices == 3375 || indices == 4332 || indices == 1098 || indices == 3255;
    }
    if (vs == 0x65470535u && fs == 0x14819dbfu) {
        return indices == 7176 || indices == 3966 || indices == 2892 || indices == 2910;
    }
    return vs == 0xf418cff8u && fs == 0x14819dbfu && indices == 1248;
}
} // namespace Vulkan

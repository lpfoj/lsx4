// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstdint>
#include <vulkan/vulkan.h>

namespace Lsx4::Ps5Desktop {



inline bool Gen5ColorSampledBinding(std::uint32_t kind) {
    return (kind >= 1u && kind <= 6u) || kind == 18u || kind == 19u;
}

inline bool Gen5SampledComponentMapping(std::uint32_t word3,
                                       VkComponentMapping& mapping) {
    const auto selector = [](std::uint32_t value) {
        switch (value) {
        case 0: return VK_COMPONENT_SWIZZLE_ZERO;
        case 1: return VK_COMPONENT_SWIZZLE_ONE;
        case 4: return VK_COMPONENT_SWIZZLE_R;
        case 5: return VK_COMPONENT_SWIZZLE_G;
        case 6: return VK_COMPONENT_SWIZZLE_B;
        case 7: return VK_COMPONENT_SWIZZLE_A;
        default: return VK_COMPONENT_SWIZZLE_IDENTITY;
        }
    };
    const VkComponentMapping candidate{
        selector(word3 & 7u), selector((word3 >> 3u) & 7u),
        selector((word3 >> 6u) & 7u), selector((word3 >> 9u) & 7u)};
    if (candidate.r == VK_COMPONENT_SWIZZLE_IDENTITY ||
        candidate.g == VK_COMPONENT_SWIZZLE_IDENTITY ||
        candidate.b == VK_COMPONENT_SWIZZLE_IDENTITY ||
        candidate.a == VK_COMPONENT_SWIZZLE_IDENTITY) return false;
    mapping = candidate;
    return true;
}

}

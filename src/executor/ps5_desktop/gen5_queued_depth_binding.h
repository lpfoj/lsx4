// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_sampled_component_mapping.h"
#include <cstddef>
#include <initializer_list>

namespace Lsx4::Ps5Desktop {
inline VkImageAspectFlags Gen5QueuedDepthDependencyAspect(VkFormat source) noexcept {
    return source == VK_FORMAT_D32_SFLOAT_S8_UINT
        ? VK_IMAGE_ASPECT_DEPTH_BIT | VK_IMAGE_ASPECT_STENCIL_BIT : VK_IMAGE_ASPECT_DEPTH_BIT;
}


template<class Descriptors>
bool Gen5QueuedDepthFloatBindings(const Descriptors& descriptors, std::size_t image) {
    bool found{};
    for (const auto& binding : descriptors) {
        if (binding.kind == 0u || binding.kind == 13u || binding.kind == 15u ||
                binding.kind == 16u || binding.kind == 17u) continue;
        for (const auto resource : binding.resources) if (resource == image) {
            if (binding.kind != 1u) return false;
            found = true;
        }
    }
    return found;
}

inline bool Gen5QueuedDepthViewInfo(VkImage image, VkFormat source, VkFormat sampled,
        std::uint32_t selectors, VkImageViewCreateInfo& output) noexcept {
    if (!image || sampled != VK_FORMAT_R32_SFLOAT ||
            (source != VK_FORMAT_D32_SFLOAT && source != VK_FORMAT_D32_SFLOAT_S8_UINT)) return false;
    VkComponentMapping mapping{};
    if (!Gen5SampledComponentMapping(selectors,mapping)) return false;


    for (auto* component : {&mapping.r,&mapping.g,&mapping.b,&mapping.a}) {
        if (*component == VK_COMPONENT_SWIZZLE_G || *component == VK_COMPONENT_SWIZZLE_B)
            *component = VK_COMPONENT_SWIZZLE_ZERO;
        else if (*component == VK_COMPONENT_SWIZZLE_ONE) *component = VK_COMPONENT_SWIZZLE_A;
    }
    output = {VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,nullptr,0,image,VK_IMAGE_VIEW_TYPE_2D,
        source,mapping,{VK_IMAGE_ASPECT_DEPTH_BIT,0,1,0,1}};
    return true;
}
}
#endif

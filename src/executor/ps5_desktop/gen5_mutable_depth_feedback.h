// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_readonly_depth_attachment.h"
#include "gen5_sampled_component_mapping.h"
#include <algorithm>

namespace Lsx4::Ps5Desktop {



inline bool Gen5QueuedDepthCreationUsage(VkImageUsageFlags usage,
        bool sampled_binding, bool feedback_enabled) noexcept {
    constexpr VkImageUsageFlags base = VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT |
        VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT;
    if (usage == base) return true;
    if (sampled_binding && usage == (base | VK_IMAGE_USAGE_SAMPLED_BIT)) return true;
    return feedback_enabled && usage == (base | VK_IMAGE_USAGE_SAMPLED_BIT |
        VK_IMAGE_USAGE_ATTACHMENT_FEEDBACK_LOOP_BIT_EXT);
}

inline VkImageLayout Gen5WritableDepthLayout(VkImageUsageFlags usage) noexcept {
    return usage & VK_IMAGE_USAGE_ATTACHMENT_FEEDBACK_LOOP_BIT_EXT
        ? VK_IMAGE_LAYOUT_ATTACHMENT_FEEDBACK_LOOP_OPTIMAL_EXT
        : VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL;
}

template<class Attachment, class Binding, class Descriptors>
VkImageAspectFlags Gen5MutableDepthSampleAspect(const Attachment& depth, const Binding& image,
        std::size_t index, const Descriptors& descriptors, std::uint32_t width, std::uint32_t height) {
    if (!depth.active || image.type != 9u || image.depth != 1u || !image.read || image.written ||
            image.atomic || image.depth_compare || image.width != width || image.height != height ||
            image.descriptor_dword_count < 4 || (image.descriptor[3] & 0x000ff000u)) return 0;
    VkImageAspectFlags aspect{};
    std::uint32_t kind{};
    if (image.guest_address == depth.stencil_address && image.tile_mode == depth.stencil_tile &&
            image.format == 5u && (!depth.stencil_test ||
                (!Gen5StencilFaceMayWrite(depth.front) && !Gen5StencilFaceMayWrite(depth.back)))) {
        aspect = VK_IMAGE_ASPECT_STENCIL_BIT; kind = 4u;
    } else if (image.guest_address == depth.depth_address && image.tile_mode == depth.depth_tile &&
            depth.depth_format == 3u && image.format == 22u && !depth.depth_write) {
        aspect = VK_IMAGE_ASPECT_DEPTH_BIT; kind = 1u;
    }
    if (!aspect) return 0;
    bool bound{};
    for (const auto& binding : descriptors) {
        if (binding.kind == 0u || binding.kind == 13u || binding.kind == 15u ||
                binding.kind == 16u || binding.kind == 17u) continue;
        if (std::find(binding.resources.begin(), binding.resources.end(), index) != binding.resources.end()) {
            if (binding.kind != kind) return 0;
            bound = true;
        }
    }
    return bound ? aspect : 0;
}

inline bool Gen5MutableDepthViewInfo(VkImage image, VkFormat format, VkImageAspectFlags aspect,
        std::uint32_t selectors, VkImageViewCreateInfo& output) noexcept {
    VkComponentMapping mapping{};
    if (!image || !Gen5SampledComponentMapping(selectors, mapping) ||
            (aspect != VK_IMAGE_ASPECT_STENCIL_BIT && aspect != VK_IMAGE_ASPECT_DEPTH_BIT) ||
            (format != VK_FORMAT_D32_SFLOAT && format != VK_FORMAT_D32_SFLOAT_S8_UINT &&
                format != VK_FORMAT_S8_UINT) ||
            (aspect == VK_IMAGE_ASPECT_STENCIL_BIT && format == VK_FORMAT_D32_SFLOAT) ||
            (aspect == VK_IMAGE_ASPECT_DEPTH_BIT && format == VK_FORMAT_S8_UINT)) return false;
    for (auto* component : {&mapping.r, &mapping.g, &mapping.b, &mapping.a}) {
        if (*component == VK_COMPONENT_SWIZZLE_G || *component == VK_COMPONENT_SWIZZLE_B)
            *component = VK_COMPONENT_SWIZZLE_ZERO;
        else if (*component == VK_COMPONENT_SWIZZLE_ONE) *component = VK_COMPONENT_SWIZZLE_A;
    }
    output = {VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, nullptr, 0, image, VK_IMAGE_VIEW_TYPE_2D,
        format, mapping, {aspect, 0, 1, 0, 1}};
    return true;
}
}
#endif

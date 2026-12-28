// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstdint>
#include <array>
#include <vulkan/vulkan.h>

namespace Lsx4::Ps5Desktop {





template<class Face>
bool Gen5StencilFaceMayWrite(const Face& face) noexcept {
    return face.write_mask && (face.fail || face.pass || face.depth_fail);
}

template<class Attachment, class Htile, class Resource>
bool Gen5CanBorrowReadOnlyDepth(bool selected, bool store_none, bool capture,
        bool validation, bool adopted, const Attachment& attachment,
        const Htile& htile, const Resource& resource, bool precise_stencil = false) noexcept {
    return selected && store_none && !capture && !validation && !adopted &&
        attachment.active && !attachment.depth_write &&
        (!attachment.stencil_test ||
            (!attachment.front.write_mask && !attachment.back.write_mask) ||
            (precise_stencil && !Gen5StencilFaceMayWrite(attachment.front) &&
                !Gen5StencilFaceMayWrite(attachment.back))) &&
        !htile.clear_depth && !htile.clear_stencil &&
        resource.image && resource.memory && resource.view &&
        resource.retired_layout == VK_IMAGE_LAYOUT_GENERAL &&
        (resource.creation_usage & VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT);
}




template<class Pin, class Bytes, class Clears>
Pin Gen5CoherentReadOnlyDepthSource(const std::array<Pin,2>& planes,
        const Bytes& bytes, const Clears& clears, std::uint32_t width,
        std::uint32_t height, VkFormat format, VkImageAspectFlags aspects) {
    const VkImageAspectFlags plane_aspects =
        (bytes[0] ? VK_IMAGE_ASPECT_DEPTH_BIT : 0) |
        (bytes[1] ? VK_IMAGE_ASPECT_STENCIL_BIT : 0);
    if (aspects != plane_aspects) return {};
    Pin source;
    for (unsigned plane=0; plane<2; ++plane) if (bytes[plane]) {
        if (clears[plane] || !planes[plane] || (source && source != planes[plane])) return {};
        source = planes[plane];
    }
    if (!source || !width || !height || !aspects) return {};
    const auto& key=source->KeyValue();
    const auto& resource=source->ResourceValue();
    if (key.size()<18 || key[0]!=UINT64_C(0x4450544851554555) ||
            key[1]!=width || key[2]!=height || key[3]!=std::uint64_t(format) ||
            key[4]!=aspects || !resource.image || !resource.memory || !resource.view ||
            resource.retired_layout!=VK_IMAGE_LAYOUT_GENERAL ||
            !(resource.creation_usage&VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT)) return {};
    return source;
}

template<class Barrier>
void RecordGen5ReadOnlyDepthDependency(VkCommandBuffer command, VkImage image,
        std::uint32_t aspects, Barrier&& barrier) {




    barrier(command, image, VK_IMAGE_LAYOUT_GENERAL, VK_IMAGE_LAYOUT_GENERAL,
        VK_ACCESS_MEMORY_WRITE_BIT, VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_READ_BIT,
        VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,
        VK_PIPELINE_STAGE_EARLY_FRAGMENT_TESTS_BIT | VK_PIPELINE_STAGE_LATE_FRAGMENT_TESTS_BIT,
        1, aspects);
}
}
#endif

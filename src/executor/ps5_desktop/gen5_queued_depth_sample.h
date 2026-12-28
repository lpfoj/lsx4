// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <vulkan/vulkan.h>
#include <cstddef>
#include <cstdint>

namespace Lsx4::Ps5Desktop {





template<class Key>
VkImageAspectFlags Gen5QueuedDepthSampleAspect(const Key& key, std::uint64_t address,
        std::uint32_t width, std::uint32_t height, std::uint32_t tile,
        std::uint32_t element_bytes, std::size_t guest_bytes, std::size_t linear_bytes,
        VkFormat sampled_format) noexcept {
    if (key.size() < 18 || key[0] != UINT64_C(0x4450544851554555) || !address ||
            !width || !height || width > 8192 || height > 8192 ||
            key[1] != width || key[2] != height ||
            std::uint64_t(width) * height * element_bytes != linear_bytes) return 0;
    const auto format = VkFormat(key[3]);
    for (unsigned plane = 0; plane < 2; ++plane) {
        const unsigned base = plane ? 10 : 5;
        const auto aspect = plane ? VK_IMAGE_ASPECT_STENCIL_BIT : VK_IMAGE_ASPECT_DEPTH_BIT;
        if (!(key[4] & aspect) || key[base] != address || key[base+1] != tile ||
                key[base+2] != element_bytes || key[base+3] != guest_bytes ||
                key[base+4] != linear_bytes || !guest_bytes) continue;
        if (!plane && element_bytes == 4 &&
                (format == VK_FORMAT_D32_SFLOAT || format == VK_FORMAT_D32_SFLOAT_S8_UINT) &&
                (sampled_format == VK_FORMAT_D32_SFLOAT || sampled_format == VK_FORMAT_R32_SFLOAT || sampled_format == VK_FORMAT_R32_UINT ||
                 sampled_format == VK_FORMAT_R32_SINT)) return aspect;
        if (!plane && element_bytes == 2 &&
                (format == VK_FORMAT_D16_UNORM || format == VK_FORMAT_D16_UNORM_S8_UINT) &&
                (sampled_format == VK_FORMAT_D16_UNORM || sampled_format == VK_FORMAT_R16_UNORM || sampled_format == VK_FORMAT_R16_UINT)) return aspect;
        if (plane && element_bytes == 1 &&
                (format == VK_FORMAT_S8_UINT || format == VK_FORMAT_D16_UNORM_S8_UINT ||
                 format == VK_FORMAT_D32_SFLOAT_S8_UINT) &&
                (sampled_format == VK_FORMAT_R8_UINT || sampled_format == VK_FORMAT_R8_UNORM)) return aspect;
    }
    return 0;
}



template<class ImageBarrier, class Copy, class Barrier>
bool RecordGen5QueuedDepthSample(VkCommandBuffer command, VkImage source,
        VkImageAspectFlags aspect, VkBuffer staging, VkDeviceSize offset, VkDeviceSize bytes,
        std::uint32_t width, std::uint32_t height,
        ImageBarrier&& image_barrier, Copy&& copy, Barrier&& barrier,
        VkImageAspectFlags source_aspects = 0) {
    const auto dependency_aspect = source_aspects ? source_aspects : aspect;
    if (!command || !source || !staging || !width || !height || !bytes || offset % 4 ||
            (aspect != VK_IMAGE_ASPECT_DEPTH_BIT && aspect != VK_IMAGE_ASPECT_STENCIL_BIT) ||
            !(dependency_aspect & aspect) ||
            (dependency_aspect & ~(VK_IMAGE_ASPECT_DEPTH_BIT | VK_IMAGE_ASPECT_STENCIL_BIT))) return false;
    image_barrier(command, source, VK_IMAGE_LAYOUT_GENERAL, VK_IMAGE_LAYOUT_GENERAL,
        VK_ACCESS_MEMORY_WRITE_BIT, VK_ACCESS_TRANSFER_READ_BIT,
        VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT, 1u, dependency_aspect);
    const VkBufferImageCopy region{offset, 0, 0, {aspect, 0, 0, 1}, {0, 0, 0}, {width, height, 1}};
    copy(command, source, VK_IMAGE_LAYOUT_GENERAL, staging, 1u, &region);
    const VkBufferMemoryBarrier dependency{VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER, nullptr,
        VK_ACCESS_TRANSFER_WRITE_BIT, VK_ACCESS_TRANSFER_READ_BIT,
        VK_QUEUE_FAMILY_IGNORED, VK_QUEUE_FAMILY_IGNORED, staging, offset, bytes};
    barrier(command, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT,
        0u, 0u, nullptr, 1u, &dependency, 0u, nullptr);
    return true;
}
}
#endif

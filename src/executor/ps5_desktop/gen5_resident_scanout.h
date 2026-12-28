// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_queued_color_admission.h"
#include "agc_video_scanout.h"

namespace Lsx4::Ps5Desktop {



template<class Resource>
bool Gen5ResidentScanoutMatches(const Gen5PublishedSampledKey& key,
        const Resource& resource, std::uint64_t address, std::uint32_t width,
        std::uint32_t height, std::uint64_t video_format) noexcept {
    const auto bytes = AgcVideoOut32StorageBytes(width, height);
    if (!address || (address & 0xffffu) || !bytes || address > UINT64_MAX - bytes ||
            !AgcVideoOut32Format(video_format) || !resource.image ||
            resource.retired_layout != VK_IMAGE_LAYOUT_GENERAL ||
            !(resource.creation_usage & VK_IMAGE_USAGE_TRANSFER_SRC_BIT)) return false;



    constexpr VkFormat formats[]{VK_FORMAT_R8G8B8A8_UNORM, VK_FORMAT_R8G8B8A8_SRGB,
        VK_FORMAT_R8G8B8A8_UINT, VK_FORMAT_R8G8B8A8_SINT, VK_FORMAT_R8G8B8A8_SNORM,
        VK_FORMAT_B8G8R8A8_UNORM, VK_FORMAT_B8G8R8A8_SRGB,
        VK_FORMAT_A2R10G10B10_UNORM_PACK32, VK_FORMAT_A2B10G10R10_UNORM_PACK32};
    for (const auto format : formats) {
        const Gen5PublishedSampledImage shape{address,width,height,27u,4u,format,
            bytes,std::size_t(width)*height*4u};
        Gen5PublishedSampledKey expected;
        if (TryMakeGen5PublishedSampledShapeKey(shape,expected) && key == expected) return true;
        if (TryMakeGen5QueuedPublicationKey(shape,resource.creation_usage,expected) &&
                key == expected) return true;
    }
    return false;
}
}
#endif

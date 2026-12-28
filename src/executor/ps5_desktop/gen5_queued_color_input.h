// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_queued_color_admission.h"
#include <utility>

namespace Lsx4::Ps5Desktop {


inline bool Gen5QueuedColorSampledShapeEligible(const Gen5PublishedSampledImage& shape) noexcept {
    constexpr auto usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_SAMPLED_BIT |
        VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT;
    Gen5PublishedSampledKey key;
    return TryMakeGen5QueuedPublicationKey(shape, usage, key);
}


inline bool Gen5QueuedColorSampledBindingCompatible(VkImageUsageFlags actual_usage,
        VkFormatFeatureFlags features, bool linear) noexcept {
    constexpr auto usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_SAMPLED_BIT |
        VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT;
    const auto required = VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT |
        (linear ? VkFormatFeatureFlags(VK_FORMAT_FEATURE_SAMPLED_IMAGE_FILTER_LINEAR_BIT) : 0u);
    return actual_usage == usage && (features & required) == required;
}



template<class Cache, class Validate>
typename Cache::Pin FindGen5QueuedColorInput(const Cache& cache,
        const Gen5PublishedSampledImage& shape, std::uint64_t generation,
        Validate&& validate, bool include_sampled = false) {
    return cache.FindCopySourceMatching(generation, [&](const auto& key, const auto& resource) {
        if (!resource.image || resource.retired_layout != VK_IMAGE_LAYOUT_GENERAL ||
                !(resource.creation_usage & VK_IMAGE_USAGE_TRANSFER_SRC_BIT)) return false;
        Gen5PublishedSampledKey expected;
        if (TryMakeGen5QueuedPublicationKey(shape, resource.creation_usage, expected) && key == expected)
            return true;
        return include_sampled && (resource.creation_usage & VK_IMAGE_USAGE_SAMPLED_BIT) &&
            TryMakeGen5PublishedSampledShapeKey(shape, expected) && key == expected;
    }, std::forward<Validate>(validate));
}

template<class Barrier, class Copy>
bool RecordGen5QueuedColorInput(VkCommandBuffer command, VkImage source,
        VkImage destination, std::uint32_t width, std::uint32_t height,
        Barrier&& barrier, Copy&& copy) {
    if (!command || !source || !destination || source == destination ||
            !width || !height || width > 8192u || height > 8192u) return false;
    barrier(command, source, VK_IMAGE_LAYOUT_GENERAL, VK_IMAGE_LAYOUT_GENERAL,
        VK_ACCESS_MEMORY_WRITE_BIT, VK_ACCESS_TRANSFER_READ_BIT,
        VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT,
        1u, VK_IMAGE_ASPECT_COLOR_BIT);
    const VkImageCopy region{{VK_IMAGE_ASPECT_COLOR_BIT,0,0,1},{0,0,0},
        {VK_IMAGE_ASPECT_COLOR_BIT,0,0,1},{0,0,0},{width,height,1}};
    copy(command, source, VK_IMAGE_LAYOUT_GENERAL, destination,
        VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1u, &region);
    return true;
}
}
#endif

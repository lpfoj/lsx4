// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_published_sampled_image.h"
#include <utility>

namespace Lsx4::Ps5Desktop {



template<class Cache, class Validate>
typename Cache::Pin FindGen5ProtectedAttachmentCopy(Cache& cache,
        const Gen5PublishedSampledImage& shape, std::uint64_t generation,
        bool enabled, Validate&& validate) {
    if (!enabled) return {};
    Gen5PublishedSampledKey key;
    if (!TryMakeGen5PublishedSampledShapeKey(shape, key)) return {};
    auto pin = cache.Find(key, generation, std::forward<Validate>(validate));
    if (!pin) return {};
    const auto& image = pin->ResourceValue();
    if (!image.image || !image.memory || !image.view ||
            image.retired_layout != VK_IMAGE_LAYOUT_GENERAL ||
            !(image.creation_usage & VK_IMAGE_USAGE_TRANSFER_SRC_BIT)) return {};
    return pin;
}



template<class Cache, class Compare>
typename Cache::Pin FindGen5PublishedAttachmentCopy(Cache& cache,
        const Gen5PublishedSampledImage& shape, std::uint64_t generation,
        bool enabled, Compare&& compare) noexcept {
    if (!enabled) return {};
    Gen5PublishedSampledKey key;
    if (!TryMakeGen5PublishedSampledShapeKey(shape, key)) return {};
    auto pin = cache.FindReadyCompared(key, shape.guest_bytes, generation,
        std::forward<Compare>(compare));
    if (!pin) return {};
    const auto& image = pin->ResourceValue();
    if (!image.image || !image.memory || !image.view ||
            image.retired_layout != VK_IMAGE_LAYOUT_GENERAL ||
            !(image.creation_usage & VK_IMAGE_USAGE_TRANSFER_SRC_BIT)) return {};
    return pin;
}





template<class Barrier, class Copy>
bool RecordGen5PublishedAttachmentCopy(VkCommandBuffer command, VkImage source,
        VkImage destination, std::uint32_t width, std::uint32_t height,
        Barrier&& barrier, Copy&& copy) {
    if (!command || !source || !destination || source == destination || !width || !height)
        return false;
    barrier(command, source, VK_IMAGE_LAYOUT_GENERAL, VK_IMAGE_LAYOUT_GENERAL,
        VK_ACCESS_MEMORY_WRITE_BIT, VK_ACCESS_TRANSFER_READ_BIT,
        VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT);
    const VkImageCopy region{{VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, {0, 0, 0},
        {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1}, {0, 0, 0}, {width, height, 1}};
    copy(command, source, VK_IMAGE_LAYOUT_GENERAL, destination,
        VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &region);
    return true;
}
}
#endif

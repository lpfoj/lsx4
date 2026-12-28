// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace Vulkan {

// Even a guest 1x color target may need a multisampled host backing to
// accompany a 2x/4x depth target on a device without mixed attachments. Do not
// permanently remove that option merely by speculatively requesting Storage.
// This only selects usage; the actual backing keeps its requested sample count,
// and a later storage bind still goes through EnsureBackingRole.
constexpr bool NeedsRoleScopedColorSamples(std::uint8_t requested,
                                          std::uint32_t universal,
                                          std::uint32_t render_target) {
    if (requested == 1) {
        return (render_target & 1u) && (render_target & ~universal & 0x7eu);
    }
    return requested != 0 && !(universal & requested) && (render_target & requested);
}

// Masks come from the exact image format/usage/flags query, not framebuffer limits.
// Zero requested samples denotes an inactive color attachment.
struct AttachmentSampleRequest {
    std::uint8_t requested{};
    std::uint32_t supported{};
};

template <std::size_t N>
struct AttachmentSampleCounts {
    std::array<std::uint8_t, N> color{};
    std::uint8_t depth{1};
    std::uint8_t raster{1};
};

constexpr std::uint8_t SupportedAttachmentSamples(std::uint8_t requested,
                                                 std::uint32_t supported) {
    for (auto count = requested; count != 0; count >>= 1) {
        if ((supported & count) != 0) {
            return count;
        }
    }
    return 0;
}

// Depth backings cannot be resampled by Image::SetBackingSamples. Preserve the
// actual depth image and reconcile colors with it when mixed samples are absent.
template <std::size_t N>
constexpr std::optional<AttachmentSampleCounts<N>> ResolveAttachmentSampleCounts(
    const std::array<AttachmentSampleRequest, N>& requests,
    std::optional<std::uint8_t> depth_backing, bool mixed_attachment_samples) {
    AttachmentSampleCounts<N> result{};
    result.depth = depth_backing.value_or(1);
    result.raster = result.depth;
    std::uint32_t common = 0x7f;
    std::uint8_t color_limit = 64;
    bool has_color = false;
    for (std::size_t i = 0; i < N; ++i) {
        const auto& request = requests[i];
        if (!request.requested) {
            continue;
        }
        const auto count = SupportedAttachmentSamples(request.requested, request.supported);
        if (!count) {
            return std::nullopt;
        }
        result.color[i] = count;
        common &= request.supported;
        color_limit = std::min(color_limit, count);
        has_color = true;
    }
    if (!mixed_attachment_samples && has_color) {
        const auto count = depth_backing.value_or(
            SupportedAttachmentSamples(color_limit, common));
        if (!count || !(common & count)) {
            return std::nullopt;
        }
        for (auto& color : result.color) {
            if (color) {
                color = count;
            }
        }
    }
    for (const auto color : result.color) {
        result.raster = std::max(result.raster, color);
    }
    return result;
}

} // namespace Vulkan

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_graphics_sampled_residency.h"
#include "gen5_pending_allocation_pool.h"
#include <vulkan/vulkan.h>
#include <bit>
#include <limits>

namespace Lsx4::Ps5Desktop {

inline constexpr std::size_t Gen5PublishedSampledSourceLimit = 32u * 1024u * 1024u;
using Gen5PublishedSampledKey = std::array<std::uint64_t, 24>;



struct Gen5PublishedSampledImage {
    std::uint64_t address{};
    std::uint32_t width{}, height{}, tile{}, element_bytes{};
    VkFormat format{VK_FORMAT_UNDEFINED};
    std::size_t guest_bytes{}, linear_bytes{};
};




struct Gen5PublishedSampledReceipt {
    bool enabled{}, final_release{}, native_color{}, exclusive_owner{}, device_failed{},
        sampled_creation_admitted{}, capture{}, depth_alias{}, metadata_alias{};
    VkDevice device{}, producer_device{};
    std::uint64_t device_generation{}, producer_generation{};
    VkImage image{};
    VkDeviceMemory memory{};
    VkImageView identity_view{};
    std::size_t allocation_bytes{};
    VkImageLayout retired_layout{VK_IMAGE_LAYOUT_UNDEFINED};
};



inline std::uint32_t Gen5PublishedSampledElementBytes(VkFormat format) noexcept {
    switch (format) {
    case VK_FORMAT_R8_UNORM: case VK_FORMAT_R8_UINT: case VK_FORMAT_R8_SRGB: return 1u;
    case VK_FORMAT_R16_UNORM: case VK_FORMAT_R16_UINT: case VK_FORMAT_R16_SFLOAT:
    case VK_FORMAT_R8G8_UNORM: case VK_FORMAT_R8G8_UINT: case VK_FORMAT_R8G8_SRGB: return 2u;
    case VK_FORMAT_R32_UINT: case VK_FORMAT_R32_SINT: case VK_FORMAT_R32_SFLOAT:
    case VK_FORMAT_R16G16_UNORM: case VK_FORMAT_R16G16_UINT: case VK_FORMAT_R16G16_SFLOAT:
    case VK_FORMAT_B10G11R11_UFLOAT_PACK32:
    case VK_FORMAT_R8G8B8A8_UNORM: case VK_FORMAT_R8G8B8A8_UINT:
    case VK_FORMAT_R8G8B8A8_SRGB: return 4u;
    case VK_FORMAT_R32G32_UINT: case VK_FORMAT_R32G32_SFLOAT:
    case VK_FORMAT_R16G16B16A16_UNORM: case VK_FORMAT_R16G16B16A16_UINT:
    case VK_FORMAT_R16G16B16A16_SFLOAT: return 8u;
    case VK_FORMAT_R32G32B32A32_UINT: case VK_FORMAT_R32G32B32A32_SFLOAT: return 16u;
    default: return 0u;
    }
}



inline std::size_t Gen5PublishedSampledStorageBytes(const Gen5PublishedSampledImage& s) noexcept {
    if (!s.width || !s.height || s.width > 8192u || s.height > 8192u ||
            !Gen5PublishedSampledElementBytes(s.format) ||
            s.element_bytes != Gen5PublishedSampledElementBytes(s.format)) return 0u;
    if (!s.tile) return static_cast<std::size_t>(
        ((std::uint64_t{s.width} * s.element_bytes + 255u) & ~UINT64_C(255)) * s.height);
    if (s.tile != 5u && s.tile != 9u && s.tile != 24u && s.tile != 27u) return 0u;
    if (s.tile == 24u && s.element_bytes > 8u) return 0u;
    const auto block = s.tile == 5u ? 4096u : 65536u;
    const auto bits = std::countr_zero(block / s.element_bytes);
    const auto width = 1u << ((bits + 1u) / 2u), height = 1u << (bits / 2u);
    return static_cast<std::size_t>(
        ((std::uint64_t{s.width} + width - 1u) / width) *
        ((std::uint64_t{s.height} + height - 1u) / height) * block);
}



inline bool Gen5PublishedSampledShapeEligible(const Gen5PublishedSampledImage& s) noexcept {
    const auto guest = Gen5PublishedSampledStorageBytes(s);
    const auto linear = std::uint64_t{s.width} * s.height * s.element_bytes;
    return s.address && s.address % 256u == 0u && guest && guest <= Gen5PublishedSampledSourceLimit &&
        s.address <= std::numeric_limits<std::uint64_t>::max() - guest &&
        s.guest_bytes == guest && s.linear_bytes == linear && linear >= 4096u;
}




inline bool TryMakeGen5PublishedSampledShapeKey(const Gen5PublishedSampledImage& s,
        Gen5PublishedSampledKey& output) noexcept {
    if (!Gen5PublishedSampledShapeEligible(s)) return false;
    const auto upload = MakeGen5ImageUploadKey(s.address, s.tile, s.width, s.height,
        s.element_bytes, 1u, s.guest_bytes, s.linear_bytes, AgcSampledMipZero{});
    const auto key = MakeGen5RetainedSampledKey(upload, s.format, 9u, s.width, s.height,
        1u, VK_IMAGE_ASPECT_COLOR_BIT, s.linear_bytes, s.guest_bytes);
    output = key;
    return true;
}

inline bool TryMakeGen5PublishedSampledKey(const Gen5PublishedSampledImage& s,
        std::span<const std::uint8_t> canonical, Gen5PublishedSampledKey& output) noexcept {
    if (canonical.size() != s.guest_bytes || !canonical.data()) return false;
    return TryMakeGen5PublishedSampledShapeKey(s, output);
}






inline bool Gen5PlannedSampledCreationCompatible(
        const Gen5PublishedSampledReceipt& r, const Gen5PublishedSampledImage& s,
        const VkImageCreateInfo& image, const VkImageViewCreateInfo& view,
        Gen5PublishedSampledKey& output) noexcept {
    constexpr auto usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_SAMPLED_BIT |
        VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT;
    if (!r.enabled || !r.final_release || !r.native_color || !r.exclusive_owner ||
            r.device_failed || !r.sampled_creation_admitted || r.capture || r.depth_alias ||
            r.metadata_alias || !r.device || r.device != r.producer_device ||
            !r.device_generation || r.device_generation != r.producer_generation ||
            !r.image || !r.memory || !r.identity_view || !r.allocation_bytes ||
            r.retired_layout != VK_IMAGE_LAYOUT_GENERAL ||
            image.sType != VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO || image.pNext || image.flags ||
            image.imageType != VK_IMAGE_TYPE_2D || image.format != s.format ||
            image.extent.width != s.width || image.extent.height != s.height || image.extent.depth != 1u ||
            image.mipLevels != 1u || image.arrayLayers != 1u || image.samples != VK_SAMPLE_COUNT_1_BIT ||
            image.tiling != VK_IMAGE_TILING_OPTIMAL || image.usage != usage ||
            image.sharingMode != VK_SHARING_MODE_EXCLUSIVE || image.queueFamilyIndexCount ||
            image.pQueueFamilyIndices || image.initialLayout != VK_IMAGE_LAYOUT_UNDEFINED ||
            view.sType != VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO || view.pNext || view.flags ||
            view.image != r.image || view.viewType != VK_IMAGE_VIEW_TYPE_2D || view.format != s.format ||
            view.components.r != VK_COMPONENT_SWIZZLE_IDENTITY ||
            view.components.g != VK_COMPONENT_SWIZZLE_IDENTITY ||
            view.components.b != VK_COMPONENT_SWIZZLE_IDENTITY ||
            view.components.a != VK_COMPONENT_SWIZZLE_IDENTITY ||
            view.subresourceRange.aspectMask != VK_IMAGE_ASPECT_COLOR_BIT ||
            view.subresourceRange.baseMipLevel || view.subresourceRange.levelCount != 1u ||
            view.subresourceRange.baseArrayLayer || view.subresourceRange.layerCount != 1u) return false;
    return TryMakeGen5PublishedSampledShapeKey(s, output);
}
inline bool Gen5RetiredSampledCreationCompatible(bool retired,
        const Gen5PublishedSampledReceipt& r, const Gen5PublishedSampledImage& s,
        const VkImageCreateInfo& image, const VkImageViewCreateInfo& view,
        Gen5PublishedSampledKey& output) noexcept {
    return retired && Gen5PlannedSampledCreationCompatible(r,s,image,view,output);
}
inline bool Gen5CanSeedPublishedSampledImage(const Gen5PendingPoolReleaseProof& proof,
        const Gen5PublishedSampledReceipt& r, const Gen5PublishedSampledImage& s,
        const VkImageCreateInfo& image, const VkImageViewCreateInfo& view,
        std::span<const std::uint8_t> canonical, Gen5PublishedSampledKey& output) noexcept {
    if (!Gen5PendingPoolPublicationCompleted(proof) ||
            proof.publishes_before == std::numeric_limits<std::uint64_t>::max() ||
            canonical.size() != s.guest_bytes || !canonical.data()) return false;
    return Gen5RetiredSampledCreationCompatible(true, r, s, image, view, output);
}

}
#endif                         

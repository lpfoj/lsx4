// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_published_sampled_image.h"

namespace Lsx4::Ps5Desktop {





inline std::uint32_t Gen5QueuedNativeColorElementBytes(VkFormat format) noexcept {
    if (const auto bytes = Gen5PublishedSampledElementBytes(format)) return bytes;
    switch (format) {
    case VK_FORMAT_R8_SNORM: case VK_FORMAT_R8_SINT: return 1u;
    case VK_FORMAT_R8G8_SNORM: case VK_FORMAT_R8G8_SINT:
    case VK_FORMAT_R16_SNORM: case VK_FORMAT_R16_SINT: return 2u;
    case VK_FORMAT_R8G8B8A8_SNORM: case VK_FORMAT_R8G8B8A8_SINT:
    case VK_FORMAT_B8G8R8A8_UNORM: case VK_FORMAT_B8G8R8A8_SRGB:
    case VK_FORMAT_A2R10G10B10_UNORM_PACK32: case VK_FORMAT_A2B10G10R10_UNORM_PACK32:
    case VK_FORMAT_R16G16_SNORM: case VK_FORMAT_R16G16_SINT: return 4u;
    case VK_FORMAT_R16G16B16A16_SNORM: case VK_FORMAT_R16G16B16A16_SINT:
    case VK_FORMAT_R32G32_SINT: return 8u;
    case VK_FORMAT_R32G32B32A32_SINT: return 16u;
    default: return 0u;
    }
}

inline std::size_t Gen5QueuedNativeColorStorageBytes(const Gen5PublishedSampledImage& s) noexcept {
    const auto bytes = Gen5QueuedNativeColorElementBytes(s.format);
    if (!s.width || !s.height || s.width > 8192u || s.height > 8192u ||
            !bytes || s.element_bytes != bytes) return 0u;


    if (!s.tile) return static_cast<std::size_t>(
        ((std::uint64_t{s.width} * bytes + 255u) & ~UINT64_C(255)) * s.height);
    if (s.tile != 5u && s.tile != 9u && s.tile != 24u && s.tile != 27u) return 0u;
    if (s.tile == 24u && bytes > 8u) return 0u;
    const auto block = s.tile == 5u ? 4096u : 65536u;
    const auto bits = std::countr_zero(block / bytes);
    const auto width = 1u << ((bits + 1u) / 2u), height = 1u << (bits / 2u);
    return static_cast<std::size_t>(
        ((std::uint64_t{s.width} + width - 1u) / width) *
        ((std::uint64_t{s.height} + height - 1u) / height) * block);
}




inline bool TryMakeGen5QueuedPublicationKey(const Gen5PublishedSampledImage& s,
        VkImageUsageFlags usage, Gen5PublishedSampledKey& output) noexcept {
    const auto guest = Gen5QueuedNativeColorStorageBytes(s);
    const auto linear = std::uint64_t{s.width} * s.height * s.element_bytes;
    if (!s.address || s.address % 256u || !guest || guest > Gen5PublishedSampledSourceLimit ||
            s.address > UINT64_MAX - guest || !linear ||
            s.guest_bytes != guest || s.linear_bytes != linear) return false;
    output = {UINT64_C(0x5155455545445241),s.address,s.width,s.height,s.tile,
        s.element_bytes,static_cast<std::uint64_t>(s.format),guest,linear,usage};
    return true;
}





inline bool Gen5QueuedColorCreationCompatible(
        const Gen5PublishedSampledReceipt& r, const Gen5PublishedSampledImage& s,
        const VkImageCreateInfo& image, const VkImageViewCreateInfo& view,
        Gen5PublishedSampledKey& output, bool& sampleable) noexcept {
    sampleable = false;
    if (Gen5PlannedSampledCreationCompatible(r,s,image,view,output)) {
        sampleable = true;
        return true;
    }
    constexpr auto transfer_usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT |
        VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT;
    constexpr auto sampled_usage = transfer_usage | VK_IMAGE_USAGE_SAMPLED_BIT;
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
            image.tiling != VK_IMAGE_TILING_OPTIMAL ||
            (image.usage != transfer_usage && image.usage != sampled_usage) ||
            image.sharingMode != VK_SHARING_MODE_EXCLUSIVE || image.queueFamilyIndexCount ||
            image.pQueueFamilyIndices || image.initialLayout != VK_IMAGE_LAYOUT_UNDEFINED ||
            view.sType != VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO || view.pNext || view.flags ||
            view.image != r.image || view.viewType != VK_IMAGE_VIEW_TYPE_2D || view.format != s.format ||
            view.components.r != VK_COMPONENT_SWIZZLE_IDENTITY || view.components.g != VK_COMPONENT_SWIZZLE_IDENTITY ||
            view.components.b != VK_COMPONENT_SWIZZLE_IDENTITY || view.components.a != VK_COMPONENT_SWIZZLE_IDENTITY ||
            view.subresourceRange.aspectMask != VK_IMAGE_ASPECT_COLOR_BIT ||
            view.subresourceRange.baseMipLevel || view.subresourceRange.levelCount != 1u ||
            view.subresourceRange.baseArrayLayer || view.subresourceRange.layerCount != 1u) return false;
    const auto guest = Gen5QueuedNativeColorStorageBytes(s);
    const auto linear = std::uint64_t{s.width} * s.height * s.element_bytes;


    if (!s.address || s.address % 256u || !guest || guest > Gen5PublishedSampledSourceLimit ||
            s.address > UINT64_MAX - guest || !linear ||
            s.guest_bytes != guest || s.linear_bytes != linear) return false;



    output = {UINT64_C(0x5155455545445241),s.address,s.width,s.height,s.tile,
        s.element_bytes,static_cast<std::uint64_t>(s.format),guest,linear,image.usage};
    return true;
}
}
#endif

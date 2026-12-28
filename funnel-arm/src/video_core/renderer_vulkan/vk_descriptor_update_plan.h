// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <cstddef>
#include <cstring>
#include <span>
#include <vector>
#include "video_core/renderer_vulkan/vk_common.h"

namespace Vulkan {

// Cache ONLY the immutable update schema, never descriptors, handles or content.
// Every invocation repacks the current late-resolved descriptor payload. The
// existing heap still allocates a fresh, fence-owned set and every draw binds it.
struct DescriptorUpdatePlan {
    static constexpr size_t MaxDescriptors = 256;
    struct alignas(vk::DescriptorBufferInfo) Slot {
        std::array<std::byte, sizeof(vk::DescriptorBufferInfo)> bytes;
    };
    static_assert(sizeof(vk::DescriptorImageInfo) <= sizeof(Slot));
    static_assert(sizeof(vk::BufferView) <= sizeof(Slot));
    static_assert(alignof(vk::DescriptorImageInfo) <= alignof(Slot));
    using Payload = std::array<Slot, MaxDescriptors>;
    std::vector<vk::DescriptorUpdateTemplateEntry> entries;

    static const void* Source(const vk::WriteDescriptorSet& write, size_t& stride) {
        if (write.pNext || write.descriptorCount == 0) return nullptr;
        switch (write.descriptorType) {
        case vk::DescriptorType::eUniformBuffer:
        case vk::DescriptorType::eStorageBuffer:
        case vk::DescriptorType::eUniformBufferDynamic:
        case vk::DescriptorType::eStorageBufferDynamic:
            stride = sizeof(vk::DescriptorBufferInfo);
            return write.pBufferInfo;
        case vk::DescriptorType::eSampler:
        case vk::DescriptorType::eCombinedImageSampler:
        case vk::DescriptorType::eSampledImage:
        case vk::DescriptorType::eStorageImage:
        case vk::DescriptorType::eInputAttachment:
            stride = sizeof(vk::DescriptorImageInfo);
            return write.pImageInfo;
        case vk::DescriptorType::eUniformTexelBuffer:
        case vk::DescriptorType::eStorageTexelBuffer:
            stride = sizeof(vk::BufferView);
            return write.pTexelBufferView;
        default:
            return nullptr; // Extension/inline/mutable descriptors stay legacy.
        }
    }

    bool Initialize(std::span<const vk::WriteDescriptorSet> writes) {
        entries.clear();
        size_t offset = 0;
        for (const auto& write : writes) {
            size_t stride = 0;
            if (!Source(write, stride) || write.descriptorCount > MaxDescriptors - offset) {
                entries.clear();
                return false;
            }
            entries.push_back({
                .dstBinding = write.dstBinding,
                .dstArrayElement = write.dstArrayElement,
                .descriptorCount = write.descriptorCount,
                .descriptorType = write.descriptorType,
                .offset = offset * sizeof(Slot),
                .stride = sizeof(Slot),
            });
            offset += write.descriptorCount;
        }
        return !entries.empty();
    }

    bool Pack(std::span<const vk::WriteDescriptorSet> writes, Payload& payload) const {
        if (writes.size() != entries.size() || entries.empty()) return false;
        size_t offset = 0;
        for (size_t i = 0; i < writes.size(); ++i) {
            const auto& write = writes[i];
            const auto& entry = entries[i];
            size_t stride = 0;
            const auto* source = static_cast<const std::byte*>(Source(write, stride));
            if (!source || write.dstBinding != entry.dstBinding ||
                write.dstArrayElement != entry.dstArrayElement ||
                write.descriptorCount != entry.descriptorCount ||
                write.descriptorType != entry.descriptorType) return false;
            for (size_t j = 0; j < write.descriptorCount; ++j) {
                std::memcpy(payload[offset++].bytes.data(), source + j * stride, stride);
            }
        }
        return true;
    }
};

} // namespace Vulkan

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <vulkan/vulkan.h>
#include <array>
#include <atomic>
#include <cstdint>
#include <mutex>
#include <unordered_map>
#include <utility>

namespace Lsx4::Ps5Desktop {




class Gen5RetiredImageMemory {
public:
    static constexpr VkDeviceSize ByteLimit = 128ull << 20;
    static constexpr VkDeviceSize BlockLimit = 64ull << 20;
    static constexpr std::size_t IdleLimit = 128, OwnerLimit = 2048;
    struct Statistics {
        std::uint64_t requests{}, hits{}, registered{}, returns{}, direct{}, evictions{};
        VkDeviceSize idle_bytes{};
        std::size_t idle_entries{}, live_entries{};
        bool open{};
    };
    struct Destruction {
        VkDevice device{};
        VkImage image{};
        VkDeviceMemory memory{};
        std::uint64_t sequence{};
        PFN_vkDestroyImage destroy{};
    };
private:
    struct Block { VkDeviceMemory memory{}; VkDeviceSize bytes{}; std::uint32_t type{}; };
    struct Owner { Block block; VkImage image{}; std::uint64_t sequence{}; bool destroyed{}; };
    mutable std::mutex mutex_;
    std::atomic<bool> intercept_{};
    VkDevice device_{};
    std::uint64_t generation_{}, sequence_{};
    PFN_vkDestroyImage destroy_{};
    PFN_vkFreeMemory free_{};
    std::unordered_map<VkDeviceMemory, Owner> owners_;
    std::unordered_map<VkImage, VkDeviceMemory> images_;
    std::array<Block, IdleLimit> idle_{};
    std::size_t cursor_{};
    Statistics stats_{};
public:
    bool Intercepts() const noexcept { return intercept_.load(std::memory_order_acquire); }
    bool Open(VkDevice device, std::uint64_t generation,
              PFN_vkDestroyImage destroy, PFN_vkFreeMemory free) noexcept {
        if (!device || !generation || !destroy || !free) return false;
        try {
            const std::lock_guard lock(mutex_);
            if (stats_.open) return device_ == device && generation_ == generation;
            if (!owners_.empty() || stats_.idle_entries) return false;
            owners_.reserve(OwnerLimit); images_.reserve(OwnerLimit);
            device_ = device; generation_ = generation; destroy_ = destroy; free_ = free;
            stats_ = {}; stats_.open = true; cursor_ = 0;
            intercept_.store(true, std::memory_order_release);
            return true;
        } catch (...) { return false; }
    }
    VkDeviceMemory Take(VkDevice device, std::uint64_t generation,
                        VkDeviceSize bytes, std::uint32_t type) noexcept {
        if (!Intercepts() || !bytes || bytes > BlockLimit) return {};
        const std::lock_guard lock(mutex_); ++stats_.requests;
        if (!stats_.open || device != device_ || generation != generation_) return {};
        for (auto& slot : idle_) if (slot.memory && slot.bytes == bytes && slot.type == type) {
            const auto block = std::exchange(slot, {});
            stats_.idle_bytes -= block.bytes; --stats_.idle_entries; ++stats_.hits;
            return block.memory;
        }
        return {};
    }


    bool Bound(VkDevice device, std::uint64_t generation, VkImage image,
               VkDeviceMemory memory, VkDeviceSize bytes, std::uint32_t type) noexcept {
        if (!Intercepts() || !image || !memory || !bytes || bytes > BlockLimit) return false;
        try {
            const std::lock_guard lock(mutex_);
            if (!stats_.open || device != device_ || generation != generation_ ||
                owners_.size() >= OwnerLimit || owners_.contains(memory) || images_.contains(image) ||
                sequence_ == UINT64_MAX) return false;
            const auto sequence = ++sequence_;
            owners_.emplace(memory, Owner{{memory, bytes, type}, image, sequence, false});
            try { images_.emplace(image, memory); }
            catch (...) { owners_.erase(memory); return false; }
            ++stats_.registered; stats_.live_entries = owners_.size(); return true;
        } catch (...) { return false; }
    }
    Destruction BeforeDestroy(VkDevice device, VkImage image,
                              const VkAllocationCallbacks* callbacks) noexcept {
        if (!Intercepts() || callbacks) return {};
        const std::lock_guard lock(mutex_);
        if (device != device_) return {};
        const auto it = images_.find(image); if (it == images_.end()) return {};
        const auto owner = owners_.find(it->second); if (owner == owners_.end()) return {};
        return {device, image, it->second, owner->second.sequence, destroy_};
    }
    void AfterDestroy(const Destruction& ticket) noexcept {
        if (!ticket.sequence) return;
        const std::lock_guard lock(mutex_);
        const auto it = owners_.find(ticket.memory);
        if (ticket.device != device_ || it == owners_.end() ||
            it->second.sequence != ticket.sequence || it->second.image != ticket.image) return;
        it->second.destroyed = true;
        const auto image = images_.find(ticket.image);
        if (image != images_.end() && image->second == ticket.memory) images_.erase(image);
    }


    bool Free(VkDevice device, VkDeviceMemory memory,
              const VkAllocationCallbacks* callbacks) noexcept {
        if (!Intercepts()) return false;
        std::array<Block, IdleLimit> victims{}; std::size_t count{};
        PFN_vkFreeMemory direct{}; bool retained{};
        {
            const std::lock_guard lock(mutex_);
            if (device != device_) return false;
            const auto it = owners_.find(memory); if (it == owners_.end()) return false;
            const auto owner = it->second; owners_.erase(it);
            const auto image = images_.find(owner.image);
            if (image != images_.end() && image->second == memory) images_.erase(image);
            stats_.live_entries = owners_.size(); direct = free_;
            if (stats_.open && owner.destroyed && !callbacks) {

                for (std::size_t attempt = 0; attempt < IdleLimit; ++attempt) {
                    if (stats_.idle_entries < IdleLimit && stats_.idle_bytes <= ByteLimit - owner.block.bytes) {
                        for (auto& slot : idle_) if (!slot.memory) {
                            slot = owner.block; stats_.idle_bytes += slot.bytes;
                            ++stats_.idle_entries; ++stats_.returns; retained = true; break;
                        }
                        break;
                    }
                    for (std::size_t i = 0; i < IdleLimit; ++i) {
                        auto& slot = idle_[(cursor_ + i) % IdleLimit]; if (!slot.memory) continue;
                        victims[count++] = std::exchange(slot, {});
                        stats_.idle_bytes -= victims[count-1].bytes; --stats_.idle_entries;
                        ++stats_.evictions; cursor_ = (cursor_ + i + 1) % IdleLimit; break;
                    }
                }
            }
            if (!retained) ++stats_.direct;
            if (!stats_.open && owners_.empty() && !stats_.idle_entries)
                intercept_.store(false, std::memory_order_release);
        }
        for (std::size_t i = 0; i < count; ++i) direct(device, victims[i].memory, nullptr);
        if (!retained) direct(device, memory, callbacks);
        return true;
    }
    void Close(VkDevice device, std::uint64_t generation) noexcept {
        std::array<Block, IdleLimit> victims{}; std::size_t count{}; PFN_vkFreeMemory direct{};
        {
            const std::lock_guard lock(mutex_);
            if (device != device_ || generation != generation_) return;
            stats_.open = false; direct = free_;
            for (auto& slot : idle_) if (slot.memory) victims[count++] = std::exchange(slot, {});
            stats_.idle_bytes = 0; stats_.idle_entries = 0;
            if (owners_.empty()) intercept_.store(false, std::memory_order_release);
        }
        for (std::size_t i = 0; i < count; ++i) direct(device, victims[i].memory, nullptr);
    }
    bool DeviceHasOwners(VkDevice device) const noexcept {
        const std::lock_guard lock(mutex_); return device == device_ && !owners_.empty();
    }
    Statistics Snapshot() const noexcept { const std::lock_guard lock(mutex_); return stats_; }
};

inline VkResult Gen5AllocateRetiredImageMemory(Gen5RetiredImageMemory& pool,
        VkDevice device, std::uint64_t generation, bool selected,
        PFN_vkGetImageMemoryRequirements2 query_requirements,
        const VkImageCreateInfo& image_info, VkImage image,
        const VkMemoryRequirements& requirements, const VkMemoryAllocateInfo& allocation,
        PFN_vkAllocateMemory allocate, PFN_vkBindImageMemory bind, PFN_vkFreeMemory free,
        VkDeviceMemory& memory) noexcept {
    bool admitted{};
    if (selected && query_requirements && image_info.flags == 0 && !image_info.pNext &&
        image_info.tiling == VK_IMAGE_TILING_OPTIMAL && requirements.size && requirements.alignment &&
        requirements.size <= Gen5RetiredImageMemory::BlockLimit &&
        allocation.sType == VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO && !allocation.pNext &&
        allocation.allocationSize == requirements.size && allocation.memoryTypeIndex < 32u &&
        (requirements.memoryTypeBits & (1u << allocation.memoryTypeIndex))) {
        VkMemoryDedicatedRequirements dedicated{VK_STRUCTURE_TYPE_MEMORY_DEDICATED_REQUIREMENTS};
        VkMemoryRequirements2 queried{VK_STRUCTURE_TYPE_MEMORY_REQUIREMENTS_2, &dedicated};
        const VkImageMemoryRequirementsInfo2 query{VK_STRUCTURE_TYPE_IMAGE_MEMORY_REQUIREMENTS_INFO_2, nullptr, image};
        query_requirements(device, &query, &queried);
        admitted = !dedicated.requiresDedicatedAllocation && !dedicated.prefersDedicatedAllocation &&
            queried.memoryRequirements.size == requirements.size &&
            queried.memoryRequirements.alignment == requirements.alignment &&
            queried.memoryRequirements.memoryTypeBits == requirements.memoryTypeBits;
    }
    const auto recycled = admitted ? pool.Take(device, generation, requirements.size, allocation.memoryTypeIndex)
                                   : VkDeviceMemory{};
    auto result = VK_SUCCESS;
    if (recycled) memory = recycled;
    else result = allocate(device, &allocation, nullptr, &memory);
    if (result == VK_SUCCESS) result = bind(device, image, memory, 0);
    if (recycled && result != VK_SUCCESS && result != VK_ERROR_DEVICE_LOST) {


        free(device, memory, nullptr); memory = {};
        result = allocate(device, &allocation, nullptr, &memory);
        if (result == VK_SUCCESS) result = bind(device, image, memory, 0);
    }
    if (result == VK_SUCCESS && admitted)
        (void)pool.Bound(device, generation, image, memory, requirements.size, allocation.memoryTypeIndex);
    return result;
}
}
#endif

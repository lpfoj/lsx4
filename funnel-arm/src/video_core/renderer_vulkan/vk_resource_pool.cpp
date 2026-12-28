// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include <cstddef>
#include <optional>
#include "common/assert.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/renderer_vulkan/vk_master_semaphore.h"
#include "video_core/renderer_vulkan/vk_resource_pool.h"
#ifdef __ANDROID__
#include <android/log.h>
#endif
#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
#include "common/title_scoped_optimization_marker.h"
#endif

namespace Vulkan {

ResourcePool::ResourcePool(MasterSemaphore* master_semaphore_, std::size_t grow_step_)
    : master_semaphore{master_semaphore_}, grow_step{grow_step_} {}

std::size_t ResourcePool::CommitResource() {
    u64 gpu_tick = master_semaphore->KnownGpuTick();
    const auto search = [this](const u64 completed_tick, std::size_t begin,
                                         std::size_t end) -> std::optional<std::size_t> {
        for (std::size_t iterator = begin; iterator < end; ++iterator) {
            if (completed_tick >= ticks[iterator]) {
                ticks[iterator] = master_semaphore->CurrentTick();
                return iterator;
            }
        }
        return std::nullopt;
    };

    u64 search_tick = gpu_tick;
    auto found = search(search_tick, hint_iterator, ticks.size());
    if (!found) {
        master_semaphore->Refresh();
        gpu_tick = master_semaphore->KnownGpuTick();
#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
        static const bool use_refreshed_tick = Common::TitleScopedOptimizationMarkerEnabled(
            "run-enable-resource-pool-refreshed-tick-ab");
        if (use_refreshed_tick) {
            // Refresh may have retired a resource since the first search. The
            // old lambda captured the pre-refresh tick by value and could grow
            // the pool despite an already completed resource being available.
            // Reuse only the observed completion tick, never CurrentTick().
            search_tick = gpu_tick;
        }
#endif
        found = search(search_tick, hint_iterator, ticks.size());
    }
    if (!found) {
        found = search(search_tick, 0, hint_iterator);
        if (!found) {
            const std::size_t free_resource = ManageOverflow();

            ticks[free_resource] = master_semaphore->CurrentTick();
            found = free_resource;
        }
    }

    hint_iterator = (*found + 1) % ticks.size();
    return *found;
}

std::size_t ResourcePool::ManageOverflow() {
    const std::size_t old_capacity = ticks.size();
    ticks.resize(old_capacity + grow_step);
    Allocate(old_capacity, old_capacity + grow_step);
    return old_capacity;
}

constexpr std::size_t COMMAND_BUFFER_POOL_SIZE = 4;

CommandPool::CommandPool(const Instance& instance, MasterSemaphore* master_semaphore,
                         const vk::CommandBufferLevel level_)
    : ResourcePool{master_semaphore, COMMAND_BUFFER_POOL_SIZE}, instance{instance},
      level{level_},
      trace_exact_turnip_a750{
          instance.GetCapabilityProfile().exact_mesa_turnip_adreno750} {
    const vk::CommandPoolCreateInfo pool_create_info = {
        .flags = vk::CommandPoolCreateFlagBits::eTransient |
                 vk::CommandPoolCreateFlagBits::eResetCommandBuffer,
        .queueFamilyIndex = instance.GetGraphicsQueueFamilyIndex(),
    };
    const vk::Device device = instance.GetDevice();
    auto [pool_result, pool] = device.createCommandPoolUnique(pool_create_info);
    ASSERT_MSG(pool_result == vk::Result::eSuccess, "Failed to create command pool: {}",
               vk::to_string(pool_result));
    cmd_pool = std::move(pool);
    SetObjectName(device, *cmd_pool, "CommandPool");
}

CommandPool::~CommandPool() = default;

void CommandPool::Allocate(std::size_t begin, std::size_t end) {
    cmd_buffers.resize(end);
    ++allocation_batches;

    const vk::CommandBufferAllocateInfo buffer_alloc_info = {
        .commandPool = *cmd_pool,
        .level = level,
        .commandBufferCount = COMMAND_BUFFER_POOL_SIZE,
    };

    const vk::Device device = instance.GetDevice();
    const auto result =
        device.allocateCommandBuffers(&buffer_alloc_info, cmd_buffers.data() + begin);
    ASSERT(result == vk::Result::eSuccess);

    for (std::size_t i = begin; i < end; ++i) {
        SetObjectName(device, cmd_buffers[i], "CommandPool: Command Buffer {}", i);
    }
#ifdef __ANDROID__
    // Diagnostic-only O(1) locator for the A750 Turnip residency frontier.
    // Log initial growth and then a sparse geometric sample: no command
    // ordering, reuse rule or completion boundary changes here. A840 and Mali
    // never enter this exact resolved route.
    const bool sparse_sample = allocation_batches <= 16 ||
        (allocation_batches & (allocation_batches - 1)) == 0;
    if (trace_exact_turnip_a750 && sparse_sample) {
        __android_log_print(
            ANDROID_LOG_INFO, "LSX4Native",
            "[EXECUTOR_A750_COMMAND_POOL] pool=%p level=%u batches=%llu "
            "buffers=%zu begin=%zu end=%zu knownGpuTick=%llu currentTick=%llu",
            static_cast<const void*>(this), static_cast<unsigned>(level),
            static_cast<unsigned long long>(allocation_batches),
            cmd_buffers.size(), begin, end,
            static_cast<unsigned long long>(master_semaphore->KnownGpuTick()),
            static_cast<unsigned long long>(master_semaphore->CurrentTick()));
    }
#endif
}

vk::CommandBuffer CommandPool::Commit() {
    const std::size_t index = CommitResource();
    return cmd_buffers[index];
}

DescriptorHeap::DescriptorHeap(const Instance& instance, MasterSemaphore* master_semaphore_,
                               std::span<const vk::DescriptorPoolSize> pool_sizes_,
                               u32 descriptor_heap_count_)
    : device{instance.GetDevice()},
      pool_flags{instance.GetCapabilityProfile().descriptor_update_after_bind_pool
                     ? vk::DescriptorPoolCreateFlagBits::eUpdateAfterBind
                     : vk::DescriptorPoolCreateFlags{}},
      master_semaphore{master_semaphore_},
      descriptor_heap_count{descriptor_heap_count_},
      descriptor_set_batch{instance.GetCapabilityProfile()
                               .descriptor_binding.legacy_allocation_batch},
      trace_exact_qti_a750{instance.GetCapabilityProfile().exact_proprietary_adreno750},
      pool_sizes{pool_sizes_} {
    ASSERT(descriptor_set_batch != 0 &&
           descriptor_set_batch <= DescriptorSetBatchCapacity);
    CreateDescriptorPool();
#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
    retain_sets = Common::TitleScopedOptimizationMarkerEnabled(
        "run-enable-retired-descriptor-sets");
#endif
#ifdef __ANDROID__
    if (trace_exact_qti_a750) {
        __android_log_print(
            ANDROID_LOG_INFO, "LSX4Native",
            "[EXECUTOR_A750_DESCRIPTOR_HEAP] action=config batch=%u maxSets=%u",
            descriptor_set_batch, descriptor_heap_count);
    }
#endif
}

DescriptorHeap::~DescriptorHeap() {
#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
    for (const auto& pool : retained_pools) {
        master_semaphore->Wait(pool.last_tick);
        device.destroyDescriptorPool(pool.handle);
    }
#endif
    device.destroyDescriptorPool(curr_pool);
    for (const auto [pool, tick] : pending_pools) {
        master_semaphore->Wait(tick);
        device.destroyDescriptorPool(pool);
    }
}

#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
vk::DescriptorSet DescriptorHeap::CommitGraphics(vk::DescriptorSetLayout set_layout, u64 pipeline_identity) {
    if (retain_sets && pipeline_identity != 0) {
        ++retained_attempts;
        const auto set = TryCommitRetired(set_layout, pipeline_identity);
        if (retained_attempts == 1 || (retained_attempts & 65535u) == 0) {
            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_RETIRED_DESCRIPTOR_SETS] commits=%llu hits=%llu allocated=%llu "
                "resets=%llu fallback=%llu pools=%zu",
                static_cast<unsigned long long>(retained_attempts),
                static_cast<unsigned long long>(retained_hits),
                static_cast<unsigned long long>(retained_allocations),
                static_cast<unsigned long long>(retained_resets),
                static_cast<unsigned long long>(retained_fallbacks), retained_pools.size());
        }
        if (set) return set;
    }
    return Commit(set_layout);
}
#endif

vk::DescriptorSet DescriptorHeap::Commit(vk::DescriptorSetLayout set_layout) {
    ++commit_count;
    const u64 set_key = std::bit_cast<u64>(set_layout);
    const auto [it, _] = descriptor_sets.try_emplace(set_key);

    if (!it->second.empty()) {
        ++cached_set_hits;
        const auto desc_set = it->second.back();
        it.value().pop_back();
        return desc_set;
    }

    DescSetBatch desc_sets(descriptor_set_batch);
    std::array<vk::DescriptorSetLayout, DescriptorSetBatchCapacity> layouts;
    layouts.fill(set_layout);

    vk::DescriptorSetAllocateInfo alloc_info = {
        .descriptorPool = curr_pool,
        .descriptorSetCount = descriptor_set_batch,
        .pSetLayouts = layouts.data(),
    };

    auto result = device.allocateDescriptorSets(&alloc_info, desc_sets.data());
    if (result == vk::Result::eSuccess) {
        ++allocation_batches;
        const auto desc_set = desc_sets.back();
        desc_sets.pop_back();
        it.value() = std::move(desc_sets);
        return desc_set;
    }

    ASSERT_MSG(result == vk::Result::eErrorOutOfPoolMemory ||
                   result == vk::Result::eErrorFragmentedPool,
               "Unexpected error during descriptor set allocation: {}", vk::to_string(result));
    pending_pools.emplace_back(curr_pool, master_semaphore->CurrentTick());
    ++pool_rollovers;
    peak_pending_pools = std::max<u64>(peak_pending_pools, pending_pools.size());
    bool recycled_pool = false;
    if (const auto [pool, tick] = pending_pools.front(); master_semaphore->IsFree(tick)) {
        curr_pool = pool;
        pending_pools.pop_front();

        const auto reset_result = device.resetDescriptorPool(curr_pool);
        ASSERT_MSG(reset_result == vk::Result::eSuccess,
                   "Unexpected error resetting descriptor pool: {}", vk::to_string(reset_result));
        ++pool_resets;
        recycled_pool = true;
    } else {
        CreateDescriptorPool();
    }
#ifdef __ANDROID__
    if (trace_exact_qti_a750) {
        __android_log_print(
            ANDROID_LOG_INFO, "LSX4Native",
            "[EXECUTOR_A750_DESCRIPTOR_HEAP] action=rollover batch=%u commits=%llu "
            "cachedHits=%llu allocationBatches=%llu rollovers=%llu resets=%llu "
            "created=%llu pending=%zu peakPending=%llu recycled=%u",
            descriptor_set_batch, static_cast<unsigned long long>(commit_count),
            static_cast<unsigned long long>(cached_set_hits),
            static_cast<unsigned long long>(allocation_batches),
            static_cast<unsigned long long>(pool_rollovers),
            static_cast<unsigned long long>(pool_resets),
            static_cast<unsigned long long>(pools_created), pending_pools.size(),
            static_cast<unsigned long long>(peak_pending_pools), recycled_pool ? 1u : 0u);
    }
#endif

    alloc_info.descriptorPool = curr_pool;
    result = device.allocateDescriptorSets(&alloc_info, desc_sets.data());
    ASSERT_MSG(result == vk::Result::eSuccess,
               "Unexpected error during descriptor set allocation {}", vk::to_string(result));
    ++allocation_batches;

    descriptor_sets.clear();
    const auto desc_set = desc_sets.back();
    desc_sets.pop_back();
    descriptor_sets[set_key] = std::move(desc_sets);
    return desc_set;
}

#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
vk::DescriptorSet DescriptorHeap::TryCommitRetired(vk::DescriptorSetLayout layout, u64 identity) {
    const u64 recording = master_semaphore->CurrentTick();
    const u64 completed = master_semaphore->KnownGpuTick();
    if (master_semaphore->IsDeviceLost()) return {};
    if (auto entry = retired_sets.Acquire(identity, completed, recording, false)) {
        retained_pools[entry->pool].last_tick = recording;
        ++retained_hits;
        return entry->set;
    }

    // Bounded retention. Pool pressure falls back to the established allocator;
    // it never forces a GPU wait, drops a draw, or updates an in-flight set.
    constexpr u32 MaxRetainedPools = 16;
    for (u32 i = 0; i < retained_pools.size(); ++i) {
        auto& pool = retained_pools[i];
        if (pool.full) {
            // Keep warm, retired layouts while the bounded arena can grow.
            if (retained_pools.size() < MaxRetainedPools) continue;
            if (pool.last_tick >= recording || !master_semaphore->IsFree(pool.last_tick)) continue;
            retired_sets.ForgetPool(i);
            const auto result = device.resetDescriptorPool(pool.handle);
            ASSERT_MSG(result == vk::Result::eSuccess, "Retired descriptor pool reset: {}", vk::to_string(result));
            pool.full = false;
            ++retained_resets;
        }
        std::array<vk::DescriptorSetLayout, DescriptorSetBatchCapacity> layouts;
        std::array<vk::DescriptorSet, DescriptorSetBatchCapacity> sets;
        layouts.fill(layout);
        const vk::DescriptorSetAllocateInfo info{
            .descriptorPool = pool.handle, .descriptorSetCount = descriptor_set_batch,
            .pSetLayouts = layouts.data(),
        };
        const auto result = device.allocateDescriptorSets(&info, sets.data());
        if (result == vk::Result::eErrorOutOfPoolMemory || result == vk::Result::eErrorFragmentedPool) {
            pool.full = true;
            continue;
        }
        ASSERT_MSG(result == vk::Result::eSuccess, "Retained descriptor set allocation: {}", vk::to_string(result));
        for (u32 j = 0; j < descriptor_set_batch; ++j) retired_sets.Add(identity, sets[j], i);
        retained_allocations += descriptor_set_batch;
        const auto entry = retired_sets.Acquire(identity, completed, recording, false);
        ASSERT(entry.has_value());
        pool.last_tick = recording;
        return entry->set;
    }
    if (retained_pools.size() < MaxRetainedPools) {
        const vk::DescriptorPoolCreateInfo info{
            .flags = pool_flags,
            .maxSets = descriptor_heap_count, .poolSizeCount = u32(pool_sizes.size()),
            .pPoolSizes = pool_sizes.data(),
        };
        auto [result, pool] = device.createDescriptorPool(info);
        ASSERT_MSG(result == vk::Result::eSuccess, "Retained descriptor pool creation: {}", vk::to_string(result));
        retained_pools.push_back({pool});
        return TryCommitRetired(layout, identity);
    }
    ++retained_fallbacks;
    return {};
}
#endif

void DescriptorHeap::CreateDescriptorPool() {
    const vk::DescriptorPoolCreateInfo pool_info = {
        .flags = pool_flags,
        .maxSets = descriptor_heap_count,
        .poolSizeCount = static_cast<u32>(pool_sizes.size()),
        .pPoolSizes = pool_sizes.data(),
    };
    auto [pool_result, pool] = device.createDescriptorPool(pool_info);
    ASSERT_MSG(pool_result == vk::Result::eSuccess, "Failed to create descriptor pool: {}",
               vk::to_string(pool_result));
    curr_pool = pool;
    ++pools_created;
}

}

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <vulkan/vulkan.h>
#include <array>
#include <cmath>
#include <cstdint>
#include <limits>

namespace Lsx4::Ps5Desktop {



inline bool Gen5GpuStageIntervals(const std::array<std::uint64_t, 8>& values,
        unsigned valid_bits, double period_ns, std::array<double, 3>& us) {
    if (!valid_bits || valid_bits > 64u || !std::isfinite(period_ns) || period_ns <= 0) return false;
    const auto mask = valid_bits == 64u ? UINT64_MAX : ((UINT64_C(1) << valid_bits) - 1u);
    for (unsigned i = 0; i < 4u; ++i) if (!values[i * 2u + 1u]) return false;
    std::array<double, 3> candidate{};
    for (unsigned i = 0; i < 3u; ++i) {


        const auto ticks = (values[(i + 1u) * 2u] - values[i * 2u]) & mask;
        candidate[i] = double(ticks) * period_ns / 1000.0;
        if (!std::isfinite(candidate[i])) return false;
    }
    us = candidate;
    return true;
}





template<class Api> class Gen5GpuStageProbe {
    const Api& api_;
    VkDevice device_{};
    VkQueryPool pool_{};
    unsigned bits_{}, marks_{};
    double period_{};
public:
    Gen5GpuStageProbe(const Api& api, VkDevice device, VkCommandBuffer command,
            bool enabled, unsigned valid_bits, double period_ns, unsigned& uses) noexcept
        : api_(api), device_(device), bits_(valid_bits), period_(period_ns) {
        if (!enabled || uses >= 256u || !valid_bits || valid_bits > 64u ||
            !std::isfinite(period_ns) || period_ns <= 0 ||
            !api.vkCreateQueryPool || !api.vkDestroyQueryPool ||
            !api.vkCmdResetQueryPool || !api.vkCmdWriteTimestamp || !api.vkGetQueryPoolResults) return;
        const VkQueryPoolCreateInfo info{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO,
            nullptr, 0, VK_QUERY_TYPE_TIMESTAMP, 4u, 0};
        if (api.vkCreateQueryPool(device, &info, nullptr, &pool_) != VK_SUCCESS) {
            pool_ = VK_NULL_HANDLE;

            uses = 256u;
            return;
        }
        ++uses;
        api.vkCmdResetQueryPool(command, pool_, 0u, 4u);
        api.vkCmdWriteTimestamp(command, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, pool_, 0u);
        marks_ = 1u;
    }
    Gen5GpuStageProbe(const Gen5GpuStageProbe&) = delete;
    Gen5GpuStageProbe& operator=(const Gen5GpuStageProbe&) = delete;
    bool Active() const noexcept { return pool_ != VK_NULL_HANDLE; }
    ~Gen5GpuStageProbe() {
        if (pool_) api_.vkDestroyQueryPool(device_, pool_, nullptr);
    }
    void Mark(VkCommandBuffer command, unsigned index) noexcept {
        if (!pool_ || index < 1u || index > 3u || marks_ != ((1u << index) - 1u)) return;
        api_.vkCmdWriteTimestamp(command, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, pool_, index);
        marks_ |= 1u << index;
    }
    bool RetiredIntervals(bool successfully_retired, double host_interval_us,
            std::array<double, 3>& us) noexcept {
        if (!successfully_retired || !pool_ || marks_ != 15u) return false;


        if (!std::isfinite(host_interval_us) || host_interval_us < 0 ||
            host_interval_us >= std::ldexp(period_, int(bits_)) / 1000.0) return false;
        std::array<std::uint64_t, 8> values{};


        const auto result = api_.vkGetQueryPoolResults(device_, pool_, 0u, 4u,
            sizeof(values), values.data(), sizeof(std::uint64_t) * 2u,
            VK_QUERY_RESULT_64_BIT | VK_QUERY_RESULT_WITH_AVAILABILITY_BIT);
        return result == VK_SUCCESS && Gen5GpuStageIntervals(values, bits_, period_, us);
    }
};
}

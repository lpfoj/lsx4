// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#ifdef __ANDROID__
#include <android/log.h>
#include "common/title_scoped_optimization_marker.h"
#include <vk_mem_alloc.h>

namespace Vulkan {
// Short diagnostic captures only. No allocation or capability policy changes.
inline bool AllocationDiagnosticEnabled() {
    static const bool enabled = Common::TitleScopedOptimizationMarkerEnabled(
        "run-diagnostic-gpu-memory");
    return enabled;
}
inline void TraceAllocation(VmaAllocator allocator, const char* kind, const char* phase,
                            unsigned long long requested, int result = 0) {
    VmaTotalStatistics stats{};
    vmaCalculateStatistics(allocator, &stats);
    __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
        "[EXECUTOR_ALLOCATION_DIAGNOSTIC] kind=%s phase=%s requested=%llu result=%d "
        "blocks=%u allocations=%u blockBytes=%llu allocationBytes=%llu",
        kind, phase, requested, result, stats.total.statistics.blockCount,
        stats.total.statistics.allocationCount,
        static_cast<unsigned long long>(stats.total.statistics.blockBytes),
        static_cast<unsigned long long>(stats.total.statistics.allocationBytes));
}
} // namespace Vulkan
#endif

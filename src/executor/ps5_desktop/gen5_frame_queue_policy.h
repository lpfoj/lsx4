// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_deferred_draw_admission.h"
#include "gen5_frame_resource_budget.h"

namespace Lsx4::Ps5Desktop {




class Gen5FrameQueuePolicy {
    bool qualified_{};
    std::size_t qualified_draws_{QualifiedDrawsDefault()};
    static constexpr std::size_t QualifiedDrawsDefault() noexcept { return 256u; }
public:

    void WidenQueuedDraws(std::size_t draws) noexcept { if (qualified_) qualified_draws_ = draws; }
    static constexpr std::size_t QualifiedBytes = 512u * 1024u * 1024u;
    static constexpr std::size_t QualifiedDraws = 256u;
    static Gen5FrameQueuePolicy Select(bool selected, const Gen5FrameResourceBudget& memory) noexcept {
        Gen5FrameQueuePolicy result; result.qualified_ = selected && memory.Qualified(); return result;
    }
    bool Qualified() const noexcept { return qualified_; }
    std::size_t qualified_bytes_{QualifiedBytes};
    void WidenQueuedBytes(std::size_t bytes) noexcept { if (qualified_) qualified_bytes_ = bytes; }
    std::size_t ByteLimit() const noexcept { return qualified_ ? qualified_bytes_ : Gen5DeferredDrawBytes; }
    unsigned DelayMs() const noexcept { return qualified_ ? 16u : 4u; }
    std::size_t AggregateDrawLimit(std::size_t active_limit) const noexcept {
        return qualified_ ? qualified_draws_ : active_limit;
    }
    bool Fits(std::size_t queued_count, std::size_t queued_bytes, std::size_t draws,
              std::size_t bytes, std::size_t added_bytes, std::size_t active_limit) const noexcept {
        const auto limit = ByteLimit();
        const auto aggregate_limit = AggregateDrawLimit(active_limit);
        return active_limit && active_limit <= Gen5DeferredDrawLimit &&
            draws <= active_limit && queued_count <= aggregate_limit && draws <= aggregate_limit - queued_count &&
            bytes <= Gen5DeferredDrawBytes && added_bytes <= Gen5DeferredDrawBytes - bytes &&
            queued_bytes <= limit && bytes <= limit - queued_bytes &&
            added_bytes <= limit - queued_bytes - bytes;
    }
};
}
#endif

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "ps5_bounded_stage_accounting.h"

namespace Lsx4::Ps5Desktop {




struct Ps5StageAccountingState {
    Ps5BoundedStageAccounting accounting;
    std::atomic<bool> eligible{}, arm_attempted{};
    std::atomic<std::uint64_t> stamp_reads{}, stamp_failures{}, arm_failures{};
};
extern "C" Ps5StageAccountingState g_ps5_stage_accounting;



Ps5StageStamp Ps5ReadStageAccountingClock() noexcept;
struct Ps5StageAccountingClock {
    static Ps5StageStamp Read() noexcept { return Ps5ReadStageAccountingClock(); }
};

inline void Ps5SetStageAccountingSelection(bool selected) noexcept {
    auto& state = g_ps5_stage_accounting;
    const bool was_selected = state.eligible.exchange(selected, std::memory_order_relaxed);


    if (was_selected && !selected && state.accounting.MayBegin()) {
        const auto stamp = Ps5StageAccountingClock::Read();
        if (stamp.valid) (void)state.accounting.Stop(stamp.wall_ns);
    }
}





inline void Ps5ArmStageAccountingAtDcb() noexcept {
    auto& state = g_ps5_stage_accounting;
    if (!state.eligible.load(std::memory_order_relaxed)) return;
    bool expected{};
    if (!state.arm_attempted.compare_exchange_strong(expected, true, std::memory_order_relaxed)) return;
    const auto stamp = Ps5StageAccountingClock::Read();



    if (!state.eligible.load(std::memory_order_relaxed)) return;
    if (!stamp.valid || !state.accounting.Arm(true, stamp.wall_ns))
        state.arm_failures.fetch_add(1u, std::memory_order_relaxed);
}

class Ps5StageScope {
    Ps5BoundedStageAccounting::Token token_;
public:
    explicit Ps5StageScope(Ps5StageKey key, bool enabled = true,
            const Ps5BoundedStageAccounting::Token* parent = nullptr) noexcept {
        auto& accounting = g_ps5_stage_accounting.accounting;
        if (enabled && g_ps5_stage_accounting.eligible.load(std::memory_order_relaxed) && accounting.MayBegin()) {
            const auto stamp = Ps5StageAccountingClock::Read();
            if (g_ps5_stage_accounting.eligible.load(std::memory_order_relaxed))
                token_ = accounting.Begin(key, stamp, parent);
        }
    }
    Ps5StageScope(const Ps5StageScope&) = delete;
    Ps5StageScope& operator=(const Ps5StageScope&) = delete;
    ~Ps5StageScope() { (void)Finish(); }
    const Ps5BoundedStageAccounting::Token& Receipt() const noexcept { return token_; }
    bool Finish() noexcept {
        return token_ ? g_ps5_stage_accounting.accounting.End(token_, Ps5StageAccountingClock::Read()) : false;
    }
};




class Ps5StageCursor {
    Ps5BoundedStageAccounting::Token token_;
    const Ps5BoundedStageAccounting::Token* parent_{};
public:
    explicit Ps5StageCursor(Ps5StageKey first,
            const Ps5BoundedStageAccounting::Token* parent = nullptr) noexcept : parent_(parent) {
        auto& accounting = g_ps5_stage_accounting.accounting;
        if (g_ps5_stage_accounting.eligible.load(std::memory_order_relaxed) && accounting.MayBegin()) {
            const auto stamp = Ps5StageAccountingClock::Read();
            if (g_ps5_stage_accounting.eligible.load(std::memory_order_relaxed))
                token_ = accounting.Begin(first, stamp, parent_);
        }
    }
    Ps5StageCursor(const Ps5StageCursor&) = delete;
    Ps5StageCursor& operator=(const Ps5StageCursor&) = delete;
    ~Ps5StageCursor() { (void)Finish(); }
    void Advance(Ps5StageKey next) noexcept {
        if (!token_) return;
        auto& accounting = g_ps5_stage_accounting.accounting;
        const auto stamp = Ps5StageAccountingClock::Read();
        if (accounting.End(token_, stamp) && stamp.valid &&
                g_ps5_stage_accounting.eligible.load(std::memory_order_relaxed) && accounting.MayBegin())
            token_ = accounting.Begin(next, stamp, parent_);
    }
    bool Finish() noexcept {
        return token_ ? g_ps5_stage_accounting.accounting.End(token_, Ps5StageAccountingClock::Read()) : false;
    }
};

static_assert(sizeof(Ps5StageAccountingState) <= 4096u);
}
#endif

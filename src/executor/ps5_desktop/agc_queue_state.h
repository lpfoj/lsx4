// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>
#include <stdexcept>
#include <optional>
#include <unordered_map>
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(LSX4_PS5_COMPACT_AGC_REGISTERS)
#include "gen5_register_bank.h"
#endif

namespace Lsx4::Ps5Desktop {




struct NativeAgcQueueState {
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(LSX4_PS5_COMPACT_AGC_REGISTERS)
    Gen5RegisterBank context, shader, uconfig;
    std::optional<Gen5RegisterBank> saved_context;
#else
    std::unordered_map<std::uint32_t, std::uint32_t> context, shader, uconfig;
    std::optional<std::unordered_map<std::uint32_t, std::uint32_t>> saved_context;
#endif
    std::uint64_t index_base{}, indirect_dispatch_base{};
    std::uint32_t index_capacity{}, index_type{}, instances{1};
};
class NativeAgcQueues {
public:
    static constexpr bool Valid(std::uint32_t queue) {
        return queue == 0 || (queue >= 0x20 && queue < 0x58);
    }
    NativeAgcQueueState& Begin(std::uint32_t queue) {
        if (!Valid(queue)) throw std::invalid_argument("invalid native AGC queue");
        if (queue == 0 && reset_graphics_) {
            states_.erase(0);
            reset_graphics_ = false;
        }
        return states_[queue];
    }
    void SuspendGraphics() { reset_graphics_ = true; }
    void Clear() { states_.clear(); reset_graphics_ = false; }
private:
    std::unordered_map<std::uint32_t, NativeAgcQueueState> states_;
    bool reset_graphics_{};
};
}

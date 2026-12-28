// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>

namespace Lsx4::Ps5Desktop {


constexpr bool AgcWaitComparison(std::uint64_t value, std::uint64_t reference,
                                 std::uint64_t mask, std::uint32_t function) noexcept {
    const auto observed = value & mask;
    switch (function) {
    case 0: return true;
    case 1: return observed < reference;
    case 2: return observed <= reference;
    case 3: return observed == reference;
    case 4: return observed != reference;
    case 5: return observed >= reference;
    case 6: return observed > reference;
    default: return false;
    }
}
}

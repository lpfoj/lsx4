// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>
#include <limits>

namespace Lsx4::Ps5Desktop {


template <typename Reader>
bool CompareGuestStrings(std::uint64_t left, std::uint64_t right,
                         std::uint64_t limit, Reader&& read,
                         std::int32_t& result) {
    result = 0;
    if (left == right) return true;
    for (std::uint64_t index = 0; index < limit; ++index) {
        std::uint8_t a{}, b{};
        if (!read(left, &a, 1) || !read(right, &b, 1)) return false;
        if (a != b) {
            result = static_cast<std::int32_t>(a) - static_cast<std::int32_t>(b);
            return true;
        }
        if (a == 0 || index == limit - 1) return true;
        if (left == std::numeric_limits<std::uint64_t>::max() ||
            right == std::numeric_limits<std::uint64_t>::max()) return false;
        ++left;
        ++right;
    }
    return true;
}
}

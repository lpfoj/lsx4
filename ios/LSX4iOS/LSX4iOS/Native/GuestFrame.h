// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>
#include <functional>
#include <vector>
namespace Lsx4::Apple {
struct GuestFrame {
    std::uint32_t width{},height{};

    std::vector<std::uint8_t> rgba;
};

using GuestFrameSink=std::function<bool(const GuestFrame&)>;
}

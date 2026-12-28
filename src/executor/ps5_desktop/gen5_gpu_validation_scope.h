// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <charconv>
#include <cstdint>
#include <string_view>

namespace Lsx4::Ps5Desktop {


struct Gen5GpuValidationScope {
    std::uint64_t vertex{}, pixel{};
    bool all_shaders{};
    bool Selects(std::uint64_t vs, std::uint64_t ps) const {
        return (all_shaders && vs && ps) ||
            (vertex && pixel && vertex == vs && pixel == ps);
    }
};
inline bool ParseGen5GpuValidationScope(std::string_view text,
                                      Gen5GpuValidationScope& output) {
    if (text.empty() || text.size() > 64u) return false;


    auto trimmed = text;
    while (!trimmed.empty() && (trimmed.back() == ' ' || trimmed.back() == '\n' || trimmed.back() == '\r'))
        trimmed.remove_suffix(1);
    if (trimmed == "all-shaders") {
        output = {0u, 0u, true};
        return true;
    }
    std::array<std::uint64_t, 2> values{};
    for (auto& value : values) {
        while (!text.empty() && (text.front() == ' ' || text.front() == '\n' || text.front() == '\r'))
            text.remove_prefix(1);
        const auto length = text.find_first_of(" \n\r");
        auto token = text.substr(0, length);
        if (token.starts_with("0x")) token.remove_prefix(2);
        if (token.empty() || token.size() > 12u) return false;
        const auto parsed = std::from_chars(token.data(), token.data() + token.size(), value, 16);
        if (parsed.ec != std::errc{} || parsed.ptr != token.data() + token.size() ||
            !value || (value & 0xffu)) return false;
        text.remove_prefix(length == std::string_view::npos ? text.size() : length);
    }
    while (!text.empty() && (text.front() == ' ' || text.front() == '\n' || text.front() == '\r'))
        text.remove_prefix(1);
    if (!text.empty()) return false;
    output = {values[0], values[1]};
    return true;
}
}

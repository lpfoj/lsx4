// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <charconv>
#include <cstdint>
#include <string_view>
#include <vector>

namespace Executor::Jit::Diagnostics {

struct RipProbeEntry {
    std::uint64_t rip{};
    std::uint64_t expected_return{};
    unsigned object_register{16};
    std::uint64_t object_offset{};
    std::uint64_t expected_qword{};
};




inline bool ParseRipProbeSpec(std::string_view input, std::vector<RipProbeEntry>& result) {
    if (input.empty() || input.size() > 1024) return false;
    auto number = [](std::string_view token, std::uint64_t& value) {
        int base = 10;
        if (token.starts_with("0x") || token.starts_with("0X")) {
            token.remove_prefix(2);
            base = 16;
        }
        const auto parsed = std::from_chars(token.data(), token.data() + token.size(), value, base);
        return !token.empty() && parsed.ec == std::errc{} &&
               parsed.ptr == token.data() + token.size();
    };
    auto next = [&]() -> std::string_view {
        const auto first = input.find_first_not_of(" \t\r\n");
        if (first == std::string_view::npos) { input = {}; return {}; }
        input.remove_prefix(first);
        const auto token = input.substr(0, input.find_first_of(" \t\r\n"));
        input.remove_prefix(token.size());
        return token;
    };
    std::vector<RipProbeEntry> parsed;
    while (true) {
        const auto pc = next();
        if (pc.empty()) break;
        RipProbeEntry entry;
        if (parsed.size() == 32 || !number(pc, entry.rip) ||
            entry.rip == 0 || entry.rip > 0xffffffffffffull) return false;
        auto token = next();
        const auto slash = token.find('/');
        if (!number(token.substr(0, slash), entry.expected_return) ||
            entry.expected_return > 0xffffffffffffull) return false;
        if (slash != std::string_view::npos) {
            token.remove_prefix(slash + 1);
            std::array<std::uint64_t, 3> fields{};
            for (unsigned i = 0; i < fields.size(); ++i) {
                const auto end = token.find('/');
                if ((i < 2) != (end != std::string_view::npos) ||
                    !number(token.substr(0, end), fields[i])) return false;
                if (i < 2) token.remove_prefix(end + 1);
            }
            if (fields[0] > 15 || fields[1] > 256) return false;
            entry.object_register = static_cast<unsigned>(fields[0]);
            entry.object_offset = fields[1];
            entry.expected_qword = fields[2];
        }
        parsed.push_back(entry);
    }
    if (parsed.empty()) return false;
    result = std::move(parsed);
    return true;
}

}

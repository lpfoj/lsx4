// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstdint>
#include <span>
#include <vector>

namespace Lsx4::Ps5Desktop {




inline bool ZeroGen5UnwrittenFragmentInputs(std::span<const std::uint32_t> source,
                                            std::uint32_t missing,
                                            std::vector<std::uint32_t>& output) {
    using Words = std::vector<std::uint32_t>;
    if (source.size() < 5 || source.size() > 1048576 || source[0] != 0x07230203u ||
        source[3] == 0 || source[3] > 1048576) return false;
    std::vector<Words> instructions;
    std::vector<std::array<std::uint32_t, 3>> pointers, variables;
    std::vector<std::array<std::uint32_t, 2>> locations;
    std::vector<std::uint32_t> numeric;
    bool function = false, fragment = false;
    for (std::size_t at = 5; at < source.size();) {
        const auto count = source[at] >> 16, op = source[at] & 0xffff;
        if (!count || count > source.size() - at) return false;
        Words w(source.begin() + at, source.begin() + at + count); at += count;
        if (op == 15) {
            if (count < 5 || w[1] != 4 || fragment) return false;
            fragment = true;
        }
        if ((op == 21 && count == 4 && w[2] == 32) ||
            (op == 22 && count == 3 && w[2] == 32)) numeric.push_back(w[1]);
        if (op == 23 && count == 4 && w[3] >= 2 && w[3] <= 4) {
            for (const auto type : numeric) if (type == w[2]) {numeric.push_back(w[1]); break;}
        }
        if (op == 32 && count == 4) pointers.push_back({w[1], w[2], w[3]});
        if (op == 54) function = true;
        if (op == 59 && !function && count == 4 && w[3] == 1)
            variables.push_back({w[1], w[2], w[3]});
        if (op == 71 && count == 4 && w[2] == 30) locations.push_back({w[1], w[3]});
        instructions.push_back(std::move(w));
    }
    if (!fragment) return false;
    const auto includes = [](const auto& values, std::uint32_t id) {
        for (const auto value : values) if (value == id) return true;
        return false;
    };
    std::vector<std::array<std::uint32_t, 4>> zeroed;
    std::uint32_t found = 0, next = source[3];
    for (const auto location : locations) {
        if (location[1] >= 32 || !(missing & (1u << location[1]))) continue;
        std::uint32_t type = 0;
        for (const auto variable : variables) if (variable[1] == location[0]) {
            for (const auto pointer : pointers)
                if (pointer[0] == variable[0] && pointer[1] == 1) type = pointer[2];
        }
        if (!type) continue;
        if (!includes(numeric, type)) return false;
        for (const auto entry : zeroed) if (entry[0] == location[0]) return false;
        const auto constant = next++, pointer = next++;
        zeroed.push_back({location[0], type, constant, pointer});
        found |= 1u << location[1];
    }
    if (found != missing || next > 1048576) return false;
    const auto selected = [&](std::uint32_t id) {
        for (const auto entry : zeroed) if (entry[0] == id) return true;
        return false;
    };
    Words result(source.begin(), source.begin() + 5);
    bool declared = false;
    for (auto w : instructions) {
        const auto op = w[0] & 0xffff;
        if (op == 15) {

            std::size_t end = 3;
            bool name_ended = false;
            for (; end < w.size(); ++end) {
                const auto word = w[end];
                if ((word & 0xffu) == 0 || (word & 0xff00u) == 0 ||
                    (word & 0xff0000u) == 0 || (word & 0xff000000u) == 0) {++end; name_ended = true; break;}
            }
            if (!name_ended) return false;
            Words filtered(w.begin(), w.begin() + end);
            for (auto at = end; at < w.size(); ++at) if (!selected(w[at])) filtered.push_back(w[at]);
            filtered[0] = (std::uint32_t(filtered.size()) << 16) | op;
            w = std::move(filtered);
        } else if (op == 71 && w.size() > 2 && selected(w[1])) {
            if (w[2] == 11) return false;
            if (!(w[2] == 0 || w[2] == 13 || w[2] == 14 ||
                  w[2] == 16 || w[2] == 17 || w[2] == 18 || w[2] == 30)) return false;
            continue;
        } else if (op == 59 && w.size() == 4 && selected(w[2])) {
            for (const auto entry : zeroed) if (entry[0] == w[2]) {
                w = {(5u << 16) | 59u, entry[3], entry[0], 6u, entry[2]};
                break;
            }
        } else if (op == 61 && w.size() == 4 && selected(w[3])) {
            for (const auto entry : zeroed) if (entry[0] == w[3]) {
                if (w[1] != entry[1]) return false;
                w = {(4u << 16) | 83u, w[1], w[2], entry[2]};
                break;
            }
        } else {



            if ((op == 65 || op == 66 || op == 67 || op == 70 || op == 83) &&
                w.size() > 3 && selected(w[3])) return false;
            if (op == 61 && w.size() > 3 && selected(w[3])) return false;
            if ((op == 62 || op == 63 || op == 64) && w.size() > 2 &&
                (selected(w[1]) || selected(w[2]))) return false;
            if (op == 57) for (std::size_t at = 4; at < w.size(); ++at)
                if (selected(w[at])) return false;
            if (op == 169) for (std::size_t at = 3; at < w.size(); ++at)
                if (selected(w[at])) return false;
            if (op == 245) for (std::size_t at = 3; at < w.size(); at += 2)
                if (selected(w[at])) return false;
            if (op == 74 || op == 75 || op == 332) return false;
        }
        if (!declared && (op == 59 || op == 54)) {
            for (const auto entry : zeroed) {
                result.insert(result.end(), {(4u << 16) | 32u, entry[3], 6u, entry[1]});
                result.insert(result.end(), {(3u << 16) | 46u, entry[1], entry[2]});
            }
            declared = true;
        }
        result.insert(result.end(), w.begin(), w.end());
    }
    if (!declared) return false;
    result[3] = next;
    output = std::move(result);
    return true;
}
}

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstdint>
#include <cstring>
#include <initializer_list>
#include <span>
#include <vector>

namespace Lsx4::Ps5Desktop {







inline bool AddGen5VertexPointSize(std::span<const std::uint32_t> source, const float size,
                                   std::vector<std::uint32_t>& output) {
    if (source.size() < 5 || source.size() > 1048576 || source[0] != 0x07230203u ||
        source[3] == 0 || source[3] > 1048576) return false;
    std::uint32_t entry = 0, block = 0, float_type = 0, int_type = 0;
    std::vector<std::array<std::uint32_t, 3>> pointers;
    std::vector<std::array<std::uint32_t, 2>> outputs;
    bool in_function = false;
    std::size_t block_type_at = 0;
    for (std::size_t at = 5; at < source.size();) {
        const auto count = source[at] >> 16, op = source[at] & 0xffffu;
        if (!count || count > source.size() - at) return false;
        const auto* w = source.data() + at;
        if (op == 15) {
            if (count < 4 || w[1] != 0 || entry) return false;
            entry = w[2];
        }
        if (op == 71 && count == 4 && w[2] == 11 && w[3] == 1) return false;
        if (op == 72 && count == 5 && w[3] == 11) {
            if (w[4] == 1) return false;
            if (w[4] == 0) {
                if (block || w[2] != 0) return false;
                block = w[1];
            }
        }
        if (op == 22 && count == 3 && w[2] == 32) float_type = w[1];
        if (op == 21 && count == 4 && w[2] == 32 && !int_type) int_type = w[1];
        if (op == 32 && count == 4) pointers.push_back({w[1], w[2], w[3]});
        if (op == 54) in_function = true;
        if (op == 59 && !in_function && count == 4 && w[3] == 3) outputs.push_back({w[1], w[2]});
        at += count;
    }
    if (!entry || !block || !float_type) return false;
    std::uint32_t variable = 0, float_output_pointer = 0;
    for (const auto& [type, id] : outputs) {
        for (const auto& pointer : pointers) {
            if (pointer[0] == type && pointer[1] == 3 && pointer[2] == block) {
                if (variable) return false;
                variable = id;
            }
        }
    }
    for (const auto& pointer : pointers)
        if (pointer[1] == 3 && pointer[2] == float_type) float_output_pointer = pointer[0];
    for (std::size_t at = 5; at < source.size(); at += source[at] >> 16) {
        const auto count = source[at] >> 16, op = source[at] & 0xffffu;
        const auto* w = source.data() + at;
        if (op == 30 && w[1] == block) {
            if (count != 3) return false;
            block_type_at = at;
        }

        if ((op == 1 || op == 44 || op == 46 || op == 61 || op == 80 || op == 82 || op == 83) &&
            count > 1 && w[1] == block) return false;
    }
    if (!variable || !block_type_at) return false;
    std::uint32_t next = source[3];
    const auto append = [](std::vector<std::uint32_t>& words, std::uint32_t op,
                           std::initializer_list<std::uint32_t> args) {
        words.push_back((std::uint32_t(args.size() + 1) << 16) | op);
        words.insert(words.end(), args.begin(), args.end());
    };
    std::vector<std::uint32_t> declarations;
    if (!int_type) {
        int_type = next++;
        append(declarations, 21, {int_type, 32, 1});
    }
    if (!float_output_pointer) {
        float_output_pointer = next++;
        append(declarations, 32, {float_output_pointer, 3, float_type});
    }
    std::uint32_t size_bits{};
    std::memcpy(&size_bits, &size, sizeof(size_bits));
    const auto member_index = next++, size_constant = next++;
    append(declarations, 43, {int_type, member_index, 1});
    append(declarations, 43, {float_type, size_constant, size_bits});
    std::vector<std::uint32_t> lowered;
    lowered.reserve(source.size() + declarations.size() + 64u);
    lowered.insert(lowered.end(), source.begin(), source.begin() + 5);
    bool declared = false, decorated = false;
    std::uint32_t function = 0, stores = 0;
    for (std::size_t at = 5; at < source.size(); at += source[at] >> 16) {
        const auto count = source[at] >> 16, op = source[at] & 0xffffu;
        const auto* w = source.data() + at;
        if (op == 54) {
            if (!declared) {
                lowered.insert(lowered.end(), declarations.begin(), declarations.end());
                declared = true;
            }
            function = w[2];
        }
        if (op == 253 && function == entry) {
            const auto pointer = next++;
            append(lowered, 65, {float_output_pointer, pointer, variable, member_index});
            append(lowered, 62, {pointer, size_constant});
            ++stores;
        }
        if (op == 56) function = 0;
        if (at == block_type_at) {
            append(lowered, 30, {w[1], w[2], float_type});
        } else {
            lowered.insert(lowered.end(), w, w + count);
        }
        if (op == 72 && w[1] == block && w[2] == 0 && w[3] == 11 && !decorated) {
            append(lowered, 72, {block, 1, 11, 1});
            decorated = true;
        }
    }
    if (!declared || !decorated || !stores) return false;
    lowered[3] = next;
    output = std::move(lowered);
    return true;
}
}

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>
#include <cstdint>
#include <span>

namespace Lsx4::Ps5Desktop {






template<class Instruction, class IsIndirect, class IsBranch, class IsEnd>
std::size_t Gen5DecodedShaderFootprint(std::size_t input_words,
        std::span<const Instruction> instructions, IsIndirect indirect,
        IsBranch branch, IsEnd end) noexcept {
    if (!input_words || input_words > 32768u || instructions.empty()) return 0u;
    std::size_t words{};
    for (const auto& inst : instructions) {
        if (indirect(inst) || inst.pc != words * 4u || !inst.word_count ||
            inst.word_count > input_words - words) return 0u;
        words += inst.word_count;
    }
    if (!end(instructions.back())) return 0u;
    for (const auto& inst : instructions)
        if (branch(inst) && ((inst.branch_target & 3u) || inst.branch_target >= words * 4u)) return 0u;
    return words;
}
}

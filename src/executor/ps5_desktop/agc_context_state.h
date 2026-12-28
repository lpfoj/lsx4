// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <unordered_map>
#include <utility>
#include "agc_context_defaults.h"
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(LSX4_PS5_COMPACT_AGC_REGISTERS)
#include "gen5_register_bank.h"
#endif

namespace Lsx4::Ps5Desktop {


inline bool BuildNativeAgcContextState(std::uint64_t operation,
    std::array<std::uint32_t, 32>& output, std::uint32_t& count) {
    if (operation > 3) return false;
    std::array<std::uint32_t, 32> words{};
    std::uint32_t cursor{};
    const auto append = [&](std::uint32_t n) {
        words[cursor] = 0xc0001000u | ((n - 2u) << 16u);
        cursor += n;
    };
    if (operation == 0) append(5);
    else {
        if (operation == 2) append(3);
        append(5); append(8); append(9);
        if (operation != 2) append(3);
        append(2);
        if (operation == 3) append(5);
    }
    words[0] |= 0x68u;
    words[1] = static_cast<std::uint32_t>(operation);
    output = words; count = cursor;
    return true;
}
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(LSX4_PS5_COMPACT_AGC_REGISTERS)
using NativeAgcContext = Gen5RegisterBank;
#else
using NativeAgcContext = std::unordered_map<std::uint32_t, std::uint32_t>;
#endif
inline bool ApplyNativeAgcContextState(std::span<const std::uint32_t> words,
    NativeAgcContext& context, std::optional<NativeAgcContext>& saved,
    bool graphics_queue) {
    if (!graphics_queue || (words.size() != 3 && words.size() != 5) ||
        words[0] != (0xc0001068u | ((words.size() - 2u) << 16u)) || words[1] > 3)
        return false;
    for (std::size_t i = 2; i < words.size(); ++i) if (words[i] != 0) return false;
    const auto op = words[1];
    if (((op == 1 || op == 3) && saved.has_value()) ||
        (op == 2 && !saved.has_value())) return false;
    if (op == 1 || op == 3) saved = context;
    if (op == 0 || op == 3) SeedNativeAgcContext(context, true);
    if (op == 2) { context = std::move(*saved); saved.reset(); }
    return true;
}
}

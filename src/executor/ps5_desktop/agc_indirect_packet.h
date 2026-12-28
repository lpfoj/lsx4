// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <cstdint>
#include <limits>
#include <vector>

namespace Lsx4::Ps5Desktop {




enum class AgcIndirectClass : std::uint8_t { Invalid, Context, Shader, Uconfig };




template<class Read, class Registers>
bool ApplyNativeAgcDirectRegisters(std::uint64_t packet, std::uint32_t length,
                                  Read read, Registers& registers) {
    if (length < 3u || length > 0x4001u ||
        packet > std::numeric_limits<std::uint64_t>::max() - std::uint64_t(length) * 4u) return false;
    std::vector<std::uint32_t> snapshot(length - 1u);
    if (!read(packet + 4u, snapshot.data(), snapshot.size() * 4u)) return false;
    const auto start = snapshot[0] & ~0x70000000u;
    if (start > 0xffffu || snapshot.size() - 2u > 0xffffu - start) return false;
    for (std::size_t i = 1; i < snapshot.size(); ++i) registers[start + i - 1u] = snapshot[i];
    return true;
}



inline constexpr AgcIndirectClass NativeAgcIndexedRegisterClass(std::uint32_t opcode) {
    return opcode == 0x7au ? AgcIndirectClass::Uconfig : AgcIndirectClass::Invalid;
}

inline constexpr std::array<std::uint32_t, 3> MakeNativeAgcIndexSize(
    std::uint8_t size, std::uint8_t cache_policy) {
    return {0xc0017a00u, 0x20000243u,
            0x400u | (size & 3u) | ((cache_policy & 3u) << 6u)};
}

template<class Read, class Registers>
bool ApplyNativeAgcIndexedRegisters(std::uint64_t packet, std::uint32_t length,
                                   Read read, Registers& registers) {
    if (length < 3u || length > 0x4001u ||
        packet > std::numeric_limits<std::uint64_t>::max() - std::uint64_t(length) * 4u) return false;
    std::vector<std::uint32_t> snapshot(length - 1u);
    if (!read(packet + 4u, snapshot.data(), snapshot.size() * 4u)) return false;
    const auto start = snapshot[0] & 0x0fffffffu;
    if (start > 0xffffu || snapshot.size() - 2u > 0xffffu - start) return false;

    for (std::size_t i = 1; i < snapshot.size(); ++i) registers[start + i - 1u] = snapshot[i];
    return true;
}

inline constexpr AgcIndirectClass NativeAgcIndirectClass(std::uint32_t header) {
    if ((header & 0xc0000000u) != 0xc0000000u ||
        ((header >> 16u) & 0x3fffu) + 2u != 5u) {
        return AgcIndirectClass::Invalid;
    }
    switch ((header >> 8u) & 0xffu) {
    case 0x9f: return AgcIndirectClass::Context;
    case 0x63: return AgcIndirectClass::Shader;
    case 0x64: return AgcIndirectClass::Uconfig;
    default: return AgcIndirectClass::Invalid;
    }
}

struct NativeAgcIndirectInfo {
    AgcIndirectClass kind{AgcIndirectClass::Invalid};
    std::uint64_t address{};
    std::uint32_t count{};
};

inline constexpr std::array<std::uint32_t, 5> MakeNativeAgcIndirect(
    AgcIndirectClass kind, std::uint64_t address, std::uint32_t count) {
    if (kind == AgcIndirectClass::Invalid) {
        return {};
    }
    const auto opcode = kind == AgcIndirectClass::Context ? 0x9fu
        : (kind == AgcIndirectClass::Shader ? 0x63u : 0x64u);
    return {0xc0030000u | (opcode << 8u),
            static_cast<std::uint32_t>(address) & ~3u,
            static_cast<std::uint32_t>(address >> 32u),
            0x80000000u, count & 0x3fffu};
}

inline constexpr NativeAgcIndirectInfo DecodeNativeAgcIndirect(
    const std::array<std::uint32_t, 5>& words) {
    return {NativeAgcIndirectClass(words[0]),
            std::uint64_t(words[1] & ~3u) | (std::uint64_t(words[2]) << 32u),
            words[4] & 0x3fffu};
}

inline constexpr bool SetNativeAgcIndirectCount(
    std::array<std::uint32_t, 5>& words, AgcIndirectClass expected,
    std::uint32_t count) {
    if (expected == AgcIndirectClass::Invalid || NativeAgcIndirectClass(words[0]) != expected) {
        return false;
    }
    words[4] = (words[4] & ~0x3fffu) | (count & 0x3fffu);
    return true;
}

}

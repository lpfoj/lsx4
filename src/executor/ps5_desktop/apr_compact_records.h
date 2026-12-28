// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstdint>
#include <unordered_map>

namespace Lsx4::Ps5Desktop {


struct AprCompactRecord {
    std::array<std::uint8_t, 48> payload{};
    std::uint32_t guest_size{};
    std::uint32_t guest_opcode{};
};
struct AprCompactState {
    std::unordered_map<std::uint64_t, AprCompactRecord> records;
    bool read_context_valid{};
    std::uint32_t file_id{};
    std::uint64_t next_destination{}, next_file_offset{};
};
inline constexpr bool AprReadRangeValid(std::uint64_t destination, std::uint64_t size) {
    constexpr auto limit = UINT64_C(0xf00000000000);
    return size != 0 && size <= UINT64_C(0x100000000) &&
        destination <= limit && size <= limit - destination;
}
inline constexpr bool AprFileOffsetValid(std::uint64_t offset) {
    return offset < UINT64_C(0x10000000000);
}
inline constexpr std::uint32_t AprCompactReadSize(unsigned mode, std::uint64_t offset) {
    switch (mode) {
    case 0: return offset >> 32 ? 24 : 20;
    case 1: return offset > 0x3ffff ? 12 : 8;
    case 2: return 12;
    case 3: return offset >> 32 ? 20 : 16;
    default: return 0;
    }
}
}

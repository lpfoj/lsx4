// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>
#include <vector>

namespace Lsx4::Ps5Desktop::VersionedAgcDefaults {



struct ShaderRegister { std::uint32_t offset, value; };
static_assert(sizeof(ShaderRegister) == 8);
struct CompactBank {
    ShaderRegister* registers;
    std::uint32_t registerCount;
    const std::uint16_t* offsets;
    std::uint32_t pointerCount;
};
struct CompactRegisterDefaults {
    CompactBank banks[4];
    std::uint32_t* types;
    std::uint32_t count;
};
namespace Data {
#include "agc_versioned_defaults_data.inc"
}

inline const CompactRegisterDefaults* Select(std::uint32_t version, bool internal) {
    if (version >= 14) return nullptr;
    return internal ? Data::agcInternalRegDefaultsByVersion[version]
                    : Data::agcPublicRegDefaultsByVersion[version];
}

struct Layout {
    std::array<std::size_t, 4> tables{}, registers{};
    std::size_t types{}, bytes{};
};

inline bool Plan(const CompactRegisterDefaults& source, Layout& result) {
    Layout candidate{};
    std::size_t cursor = 0x40;


    if (!source.count || source.count > 4096 || !source.types) return false;
    for (std::size_t bank = 0; bank < 4; ++bank) {
        const auto& input = source.banks[bank];
        if (input.registerCount > 65536 || input.pointerCount > 4096 ||
            (input.registerCount && !input.registers) ||
            (input.pointerCount && (!input.registers || !input.offsets))) return false;
        for (std::uint32_t index = 0; index < input.pointerCount; ++index)
            if (input.offsets[index] >= input.registerCount) return false;
        candidate.tables[bank] = cursor;
        cursor += static_cast<std::size_t>(input.pointerCount) * 8;
    }
    candidate.types = cursor;
    cursor += static_cast<std::size_t>(source.count) * 12;
    cursor = (cursor + 7) & ~std::size_t{7};
    for (std::size_t bank = 0; bank < 4; ++bank) {
        candidate.registers[bank] = cursor;
        cursor += static_cast<std::size_t>(source.banks[bank].registerCount) * 8;
    }
    candidate.bytes = cursor;
    result = candidate;
    return true;
}

inline bool Build(const CompactRegisterDefaults& source, std::uint64_t address,
                  std::vector<std::uint8_t>& result) {
    Layout layout{};
    if (!Plan(source, layout) || address == 0 || (address & 7) != 0 ||
        layout.bytes > std::numeric_limits<std::uint64_t>::max() - address) return false;
    std::vector<std::uint8_t> candidate(layout.bytes, 0);
    const auto u32 = [&](std::size_t at, std::uint32_t value) {
        std::memcpy(candidate.data() + at, &value, 4);
    };
    const auto u64 = [&](std::size_t at, std::uint64_t value) {
        std::memcpy(candidate.data() + at, &value, 8);
    };
    for (std::size_t bank = 0; bank < 4; ++bank) {
        const auto& input = source.banks[bank];
        u64(bank * 8, input.pointerCount ? address + layout.tables[bank] : 0);
        u32(0x20 + bank * 4, input.registerCount);
        for (std::uint32_t index = 0; index < input.pointerCount; ++index)
            u64(layout.tables[bank] + index * 8,
                address + layout.registers[bank] + static_cast<std::size_t>(input.offsets[index]) * 8);
        if (input.registerCount)
            std::memcpy(candidate.data() + layout.registers[bank], input.registers,
                        static_cast<std::size_t>(input.registerCount) * 8);
    }
    u64(0x30, address + layout.types);
    u32(0x38, source.count);
    std::memcpy(candidate.data() + layout.types, source.types,
                static_cast<std::size_t>(source.count) * 12);

    result.swap(candidate);
    return true;
}
}

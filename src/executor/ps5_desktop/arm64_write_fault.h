// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstdint>
#include <cstring>
#include <span>
namespace Lsx4::Ps5Desktop {



enum class Arm64DataFault { Unknown, Read, Write };
inline Arm64DataFault DecodeArm64DataFault(std::span<const std::uint8_t> records) noexcept {
    while (records.size() >= 8) {
        std::uint32_t magic{}, size{};
        std::memcpy(&magic, records.data(), 4);
        std::memcpy(&size, records.data() + 4, 4);
        if (!magic || size < 16 || (size & 15) || size > records.size()) return Arm64DataFault::Unknown;
        if (magic == 0x45535201u) {
            std::uint64_t esr{};
            std::memcpy(&esr, records.data() + 8, 8);
            const auto ec = (esr >> 26) & 0x3fu;
            if (ec != 0x24u && ec != 0x25u) return Arm64DataFault::Unknown;
            return (esr & 0x40u) ? Arm64DataFault::Write : Arm64DataFault::Read;
        }
        records = records.subspan(size);
    }
    return Arm64DataFault::Unknown;
}
inline bool IsArm64DataWriteFault(std::span<const std::uint8_t> records) noexcept {
    return DecodeArm64DataFault(records) == Arm64DataFault::Write;
}
}
#endif

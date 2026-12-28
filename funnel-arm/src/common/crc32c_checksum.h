// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#if defined(__aarch64__) && defined(__linux__)
#include <arm_acle.h>
#include <asm/hwcap.h>
#include <sys/auxv.h>
#endif

namespace Common::Crc32c {
inline constexpr auto Table = [] {
    std::array<std::uint32_t, 256> result{};
    for (std::uint32_t i = 0; i < result.size(); ++i) {
        auto crc = i;
        for (unsigned bit = 0; bit < 8; ++bit)
            crc = (crc >> 1) ^ ((0u - (crc & 1u)) & 0x82f63b78u);
        result[i] = crc;
    }
    return result;
}();

inline std::uint32_t Byte(std::uint32_t crc, std::uint8_t value) noexcept {
    return Table[(crc ^ value) & 255u] ^ (crc >> 8);
}
inline std::uint32_t Word(std::uint32_t crc, std::uint64_t value, unsigned bytes = 8) noexcept {
    for (unsigned i = 0; i < bytes; ++i) {
        crc = Byte(crc, static_cast<std::uint8_t>(value));
        value >>= 8;
    }
    return crc;
}
inline std::uint64_t ReadWord(const std::uint8_t* p) noexcept {
    std::uint64_t value;
    std::memcpy(&value, p, sizeof(value));
    return value;
}

inline std::uint64_t RangePortable(const void* data, std::size_t size) noexcept {
    const auto* p = static_cast<const std::uint8_t*>(data);
    std::uint32_t a = 0xffffffffu, b = 0xffffffffu;
    std::size_t i = 0;
    for (; size - i >= 16; i += 16) {
        a = Word(a, ReadWord(p + i)); b = Word(b, ReadWord(p + i + 8));
    }
    for (; i < size; ++i) a = Byte(a, p[i]);
    return (std::uint64_t(a) << 32) | (b ^ std::uint32_t(size));
}

// Same four chains and combination as the retained tracker-page checksum.
// The caller's fixed page size is a multiple of 64 bytes.
inline std::uint64_t PagePortable(const void* data, std::size_t size) noexcept {
    const auto* p = static_cast<const std::uint8_t*>(data);
    const auto quarter = size / 4;
    std::uint32_t a = 0xffffffffu, b = a, c = a, d = a;
    for (std::size_t i = 0; i < quarter; i += 8) {
        a = Word(a, ReadWord(p + i)); b = Word(b, ReadWord(p + quarter + i));
        c = Word(c, ReadWord(p + quarter * 2 + i)); d = Word(d, ReadWord(p + quarter * 3 + i));
    }
    return (std::uint64_t(Word(a, b, 4)) << 32) | Word(c, d, 4);
}

inline bool HardwareAvailable() noexcept {
#if defined(__aarch64__) && defined(__linux__) && defined(HWCAP_CRC32)
    static const bool supported = (getauxval(AT_HWCAP) & HWCAP_CRC32) != 0;
    return supported;
#else
    return false;
#endif
}

#if defined(__aarch64__) && defined(__linux__)
// Only these functions may contain CRC instructions. The baseline caller
// selects them once from HWCAP, not from CPU names or the Android API level.
__attribute__((target("crc"))) inline std::uint64_t RangeHardware(const void* data, std::size_t size) noexcept {
    const auto* p = static_cast<const std::uint8_t*>(data);
    std::uint32_t a = 0xffffffffu, b = a;
    std::size_t i = 0;
    for (; size - i >= 16; i += 16) {
        a = __crc32cd(a, ReadWord(p + i)); b = __crc32cd(b, ReadWord(p + i + 8));
    }
    for (; i < size; ++i) a = __crc32cb(a, p[i]);
    return (std::uint64_t(a) << 32) | (b ^ std::uint32_t(size));
}

__attribute__((target("crc"))) inline std::uint64_t PageHardware(const void* data, std::size_t size) noexcept {
    const auto* p = static_cast<const std::uint8_t*>(data);
    const auto quarter = size / 4;
    std::uint32_t a = 0xffffffffu, b = a, c = a, d = a;
    for (std::size_t i = 0; i < quarter; i += 16) {
        a = __crc32cd(a, ReadWord(p + i)); b = __crc32cd(b, ReadWord(p + quarter + i));
        c = __crc32cd(c, ReadWord(p + quarter * 2 + i)); d = __crc32cd(d, ReadWord(p + quarter * 3 + i));
        a = __crc32cd(a, ReadWord(p + i + 8)); b = __crc32cd(b, ReadWord(p + quarter + i + 8));
        c = __crc32cd(c, ReadWord(p + quarter * 2 + i + 8)); d = __crc32cd(d, ReadWord(p + quarter * 3 + i + 8));
    }
    return (std::uint64_t(__crc32cw(a, b)) << 32) | __crc32cw(c, d);
}
#endif

using Checksum = std::uint64_t (*)(const void*, std::size_t) noexcept;
inline std::uint64_t Range(const void* data, std::size_t size) noexcept {
    static const Checksum selected = []() -> Checksum {
#if defined(__aarch64__) && defined(__linux__)
        if (HardwareAvailable()) return RangeHardware;
#endif
        return RangePortable;
    }();
    return selected(data, size);
}
template<std::size_t PageSize> inline std::uint64_t Page(const void* data) noexcept {
    static_assert(PageSize != 0 && PageSize % 64 == 0);
    static const Checksum selected = []() -> Checksum {
#if defined(__aarch64__) && defined(__linux__)
        if (HardwareAvailable()) return PageHardware;
#endif
        return PagePortable;
    }();
    return selected(data, PageSize);
}
} // namespace Common::Crc32c

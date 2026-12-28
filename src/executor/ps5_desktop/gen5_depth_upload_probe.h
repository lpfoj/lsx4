// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <bit>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <span>

namespace Lsx4::Ps5Desktop {
struct Gen5DepthUploadProbe {
    bool complete{}, invalid{};
    std::size_t texels{}, byte_offset{};
    std::uint32_t bits{};
};



inline Gen5DepthUploadProbe ProbeGen5D32Upload(std::span<const std::uint8_t> bytes) {
    Gen5DepthUploadProbe result;
    if (bytes.empty() || bytes.size() % 4u) return result;
    result.complete = true;
    result.texels = bytes.size() / 4u;
    for (std::size_t offset = 0; offset < bytes.size(); offset += 4u) {
        std::uint32_t bits{};
        std::memcpy(&bits, bytes.data() + offset, sizeof(bits));
        const auto depth = std::bit_cast<float>(bits);
        if (!std::isfinite(depth) || depth < 0.0f || depth > 1.0f) {
            result.invalid = true;
            result.byte_offset = offset;
            result.bits = bits;
            break;
        }
    }
    return result;
}
}

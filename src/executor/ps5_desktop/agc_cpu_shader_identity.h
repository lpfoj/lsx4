// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "common/content_fingerprint.h"
#include <array>
#include <cstdint>
#include <cstring>
#include <limits>
#include <span>

namespace Lsx4::Ps5Desktop {



enum class AgcCpuShaderKind : std::uint8_t { Unknown, Fill, Sprite, Water };
struct AgcCpuShaderSignature {
    std::uint32_t size;
    std::uint64_t code_hash;
    std::uint64_t second_hash;
    AgcCpuShaderKind kind;
};



inline constexpr std::array AgcCpuShaderSignatures{
    AgcCpuShaderSignature{176, 0xb97d600b0db15412ull, 0x9073664d8550fed5ull,
                          AgcCpuShaderKind::Fill},
    AgcCpuShaderSignature{256, 0x8281ea555ee2f807ull, 0x12ceea8fc23e8a49ull,
                          AgcCpuShaderKind::Sprite},
    AgcCpuShaderSignature{1472, 0x8fb607b7a8a3d905ull, 0xd9b1089385493ad1ull,
                          AgcCpuShaderKind::Water},
};

template <typename Reader>
AgcCpuShaderKind ResolveAgcCpuShaderKind(
    const std::uint64_t header_address, const std::uint64_t code_address,
    Reader&& read,
    const std::span<const AgcCpuShaderSignature> signatures = AgcCpuShaderSignatures) {
    constexpr auto MaxAddress = std::numeric_limits<std::uint64_t>::max();
    std::array<std::uint8_t, 0x60> header{};
    if (!header_address || !code_address ||
        header_address > MaxAddress - header.size() ||
        !read(header_address, header.data(), header.size())) {
        return AgcCpuShaderKind::Unknown;
    }
    auto word = [&](std::size_t offset) {
        return std::uint32_t(header[offset]) | (std::uint32_t(header[offset + 1]) << 8) |
               (std::uint32_t(header[offset + 2]) << 16) |
               (std::uint32_t(header[offset + 3]) << 24);
    };
    if (word(0) != 0x34333231u || word(4) != 0x18u || header[0x5a] != 1u) {
        return AgcCpuShaderKind::Unknown;
    }
    const auto size = word(0x44);
    bool known_size = false;
    for (const auto& signature : signatures) known_size |= size == signature.size;
    std::array<std::uint8_t, 1472> code{};
    if (!known_size || !size || size > code.size() || code_address > MaxAddress - size ||
        !read(code_address, code.data(), size)) {
        return AgcCpuShaderKind::Unknown;
    }
    const std::span<const std::uint8_t> bytes{code.data(), size};
    const auto first = Common::FingerprintBytes(bytes, Common::FingerprintDomain::GuestCode);
    const auto second = Common::FingerprintBytes(bytes, Common::FingerprintDomain::RenderWaveWords);
    for (const auto& signature : signatures) {
        if (size == signature.size && first == signature.code_hash &&
            second == signature.second_hash) return signature.kind;
    }
    return AgcCpuShaderKind::Unknown;
}

}

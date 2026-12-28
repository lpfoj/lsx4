// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "gen5_image_upload_cache.h"

namespace Lsx4::Ps5Desktop {
inline std::array<std::uint64_t, 24> MakeGen5RetainedSampledKey(
        const Gen5ImageUploadKey& upload, std::uint64_t format, std::uint32_t type,
        std::uint32_t width, std::uint32_t height, std::uint32_t depth,
        std::uint32_t aspect, std::size_t linear, std::size_t guest) {
    std::array<std::uint64_t, 24> key{};
    for (unsigned i = 0; i < 16u; ++i) key[i] = upload[i];
    const std::array<std::uint64_t, 8> view{format,type,width,height,depth,aspect,linear,guest};
    for (unsigned i = 0; i < 8u; ++i) key[16u+i] = view[i];
    return key;
}
template<class Binding> bool Gen5CanRetainGraphicsSampled(bool enabled,
        const Binding& binding, bool depth_alias, bool capture,
        std::size_t source_size, std::size_t linear_size, std::size_t transient_bytes,
        bool small_readonly_shared = false) {
    constexpr std::size_t TransientLimit = 128u * 1024u * 1024u;
    return enabled && !capture && !depth_alias && binding.guest_address &&
        binding.type && binding.depth && binding.read && !binding.written && !binding.atomic &&
        source_size && linear_size && (linear_size >= 4096u ||
            (small_readonly_shared && binding.type == 9u && binding.depth == 1u)) &&
        transient_bytes <= TransientLimit &&
        source_size <= TransientLimit - transient_bytes;
}
}

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "agc_sampled_mip_zero.h"
#include <cstddef>

namespace Lsx4::Ps5Desktop {



struct Gen5SampledSourceWindow {
    std::size_t parent_bytes{}, offset{}, bytes{};
    explicit operator bool() const noexcept {
        return parent_bytes && bytes && bytes < parent_bytes &&
            offset <= parent_bytes && bytes <= parent_bytes - offset;
    }
    static Gen5SampledSourceWindow MipZero(const AgcSampledMipZero& mip,
                                         std::size_t parent_bytes) noexcept {
        if (!mip.active || mip.total_bytes != parent_bytes ||
                mip.offset > parent_bytes || mip.bytes > parent_bytes - mip.offset ||
                !mip.bytes || mip.bytes >= parent_bytes) return {};
        return {parent_bytes, static_cast<std::size_t>(mip.offset),
                static_cast<std::size_t>(mip.bytes)};
    }
    template<class Key> Key KeyForView(Key key) const noexcept {


        if (*this && key[8] == 1u && key[9] == parent_bytes &&
                key[10] == offset && key[11] == bytes) key[8] = 2u;
        return key;
    }
};
}
#endif

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "agc_htile_uniform.h"
#include "agc_native_swizzle.h"
#include <bit>
#include <cstddef>
#include <cstdint>
#include <span>

namespace Lsx4::Ps5Desktop {

enum class Gen5HtileDepthUploadResult { Success, UploadLayout, ClearLayout };




inline bool Gen5HtileClearCanSkipDetile(std::uint32_t mode, std::uint32_t width,
        std::uint32_t height, std::uint32_t bytes, bool native,
        std::size_t guest_size, std::size_t linear_size) {
    if (!native || mode != 24u || !width || !height || width > 8192u || height > 8192u ||
        (bytes != 1u && bytes != 2u && bytes != 4u) ||
        AgcNativeSwizzleEquation(mode, bytes) == nullptr ||
        std::uint64_t{width} * height * bytes != linear_size) return false;
    constexpr std::uint64_t BlockBytes = 65536u;
    const auto bits = static_cast<unsigned>(std::countr_zero(BlockBytes / bytes));
    const auto block_width = UINT64_C(1) << ((bits + 1u) / 2u);
    const auto block_height = UINT64_C(1) << (bits / 2u);
    const auto required = ((width + block_width - 1u) / block_width) *
        ((height + block_height - 1u) / block_height) * BlockBytes;
    return required <= guest_size;
}





template<class Detile, class Retile>
Gen5HtileDepthUploadResult PrepareGen5HtileDepthUpload(bool direct_enabled,
        bool uniform_clear, std::uint32_t mode, std::uint32_t width,
        std::uint32_t height, std::uint32_t bytes, std::uint32_t clear_value,
        bool native, std::span<std::uint8_t> snapshot,
        std::span<std::uint8_t> linear, Detile&& detile, Retile&& retile,
        bool* direct_used = nullptr) {
    if (direct_used) *direct_used = false;
    const bool skip_detile = direct_enabled && uniform_clear &&
        Gen5HtileClearCanSkipDetile(mode, width, height, bytes, native,
            snapshot.size(), linear.size());
    if (!skip_detile && !detile()) return Gen5HtileDepthUploadResult::UploadLayout;
    if (uniform_clear &&
        (!FillAgcDepthClearPlane(linear, bytes, clear_value) || !retile()))
        return Gen5HtileDepthUploadResult::ClearLayout;
    if (direct_used) *direct_used = skip_detile;
    return Gen5HtileDepthUploadResult::Success;
}

}

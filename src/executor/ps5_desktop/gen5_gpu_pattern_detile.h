// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_gpu_detile_plan.h"

namespace Lsx4::Ps5Desktop {
using Gen5DetilePatternReader = bool (*)(std::uint32_t, std::uint32_t,
    std::array<std::uint32_t, 16>&, std::array<std::uint32_t, 16>&,
    std::uint32_t&, std::uint32_t&, bool);





inline bool MakeGen5PatternDetilePlan(std::uint32_t mode, std::uint32_t width,
        std::uint32_t height, std::uint32_t bytes, std::size_t source_bytes,
        std::size_t destination_bytes, Gen5GpuDetilePlan& out, std::uint32_t depth,
        Gen5DetilePatternReader read_pattern) {
    out = {};
    if ((mode != 5u && mode != 9u) || !read_pattern || !std::has_single_bit(bytes) ||
            bytes > 16u || !width || !height || width > 16384u || height > 16384u ||
            !depth || depth > 256u || source_bytes > 0x20000000u ||
            source_bytes % depth || (source_bytes / depth) % 4u ||
            (std::uint64_t(width) * bytes) % 4u) return false;
    std::array<std::uint32_t, 16> xm{}, ym{};
    std::uint32_t bits{}, block{};
    if (!read_pattern(mode, bytes, xm, ym, bits, block, true) ||
            bits != (mode == 5u ? 12u : 16u) || block != (1u << bits)) return false;
    const auto bpp = std::countr_zero(bytes);
    const auto xb = (bits - bpp + 1u) / 2u, yb = (bits - bpp) / 2u;
    std::uint32_t xs{}, ys{};
    for (unsigned i = 0; i < 16u; ++i) {
        if (i < bpp || i >= bits) {
            if (xm[i] || ym[i]) return false;
        } else if (xm[i]) {
            if (ym[i] || !std::has_single_bit(xm[i]) || xm[i] >= (1u << xb) ||
                    (xs & xm[i])) return false;
            xs |= xm[i];
        } else {
            if (!std::has_single_bit(ym[i]) || ym[i] >= (1u << yb) ||
                    (ys & ym[i])) return false;
            ys |= ym[i];
        }
    }
    if (xs != (1u << xb) - 1u || ys != (1u << yb) - 1u) return false;
    const auto wide = (width + (1u << xb) - 1u) >> xb;
    const auto high = (height + (1u << yb) - 1u) >> yb;
    const auto tiled = std::uint64_t(wide) * high * block;
    const auto linear = std::uint64_t(width) * height * bytes;
    if (tiled > source_bytes / depth || linear * depth > destination_bytes ||
            linear * depth > 0x20000000u) return false;
    Gen5GpuDetilePlan plan;
    plan.width = width; plan.height = height; plan.element_bytes = bytes;
    plan.depth = depth; plan.mode = mode;
    plan.linear_slice_bytes = static_cast<std::uint32_t>(linear);
    plan.source_slice_bytes = static_cast<std::uint32_t>(source_bytes / depth);
    plan.table_word = static_cast<std::uint32_t>(source_bytes / 4u);
    plan.word_count = static_cast<std::uint32_t>(linear * depth / 4u);
    plan.source_bytes = source_bytes; plan.linear_bytes = linear * depth;
    plan.tables.resize(std::size_t(width) + 2u * height + depth);
    const auto term = [&](std::uint32_t coordinate, const auto& masks) {
        std::uint32_t value{};
        for (unsigned bit = bpp; bit < bits; ++bit)
            if (coordinate & masks[bit]) value |= 1u << bit;
        return value;
    };
    for (unsigned x = 0; x < width; ++x)
        plan.tables[x] = (x >> xb) * block + term(x, xm);
    for (unsigned y = 0; y < height; ++y) {
        plan.tables[width + y] = term(y, ym);
        plan.tables[width + height + y] = (y >> yb) * wide * block;
    }

    out = std::move(plan);
    return true;
}
}
#endif

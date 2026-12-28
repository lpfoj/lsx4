// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <cstdint>
#include <span>

namespace Lsx4::Ps5Desktop {


inline bool Gen5StripeShaderSafe(std::span<const std::uint32_t> words) {
    if (words.size()<5 || words[0]!=0x07230203u) return false;
    for (std::size_t i=5; i<words.size();) {
        const auto count=words[i]>>16u, op=words[i]&0xffffu;
        if (!count || count>words.size()-i) return false;


        if (op==99u || op==224u || op==225u || (op>=227u && op<=242u) ||
            op==318u || op==319u || op>=4000u) return false;
        if (op==59u && (count<4u || words[i+3]==4u)) return false;
        i+=count;
    }
    return true;
}
template<class Program> bool Gen5StripeResourcesReadOnly(const Program& program) {
    const auto clean=[](const auto& resources) {
        return std::all_of(resources.begin(),resources.end(),[](const auto& r){return !r.written&&!r.atomic;});
    };
    return clean(program.buffers)&&clean(program.images)&&clean(program.addresses);
}
struct Gen5RasterStripe { std::uint32_t x{},y{},width{},height{}; };
inline Gen5RasterStripe Gen5RasterStripeAt(Gen5RasterStripe whole,
        std::uint32_t rows, std::uint32_t index) {
    const auto offset=std::uint64_t(rows)*index;
    if (!rows || offset>=whole.height || std::uint64_t(whole.y)+offset>UINT32_MAX) return {};
    return {whole.x,static_cast<std::uint32_t>(whole.y+offset),whole.width,
        std::min(rows,static_cast<std::uint32_t>(whole.height-offset))};
}
}

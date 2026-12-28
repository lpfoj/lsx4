// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "agc_depth_attachment.h"
#include <algorithm>
#include <bit>
#include <cmath>
#include <cstring>
#include <span>

namespace Lsx4::Ps5Desktop {



inline std::size_t AgcHtileStorageBytes(std::uint32_t width,std::uint32_t height) {
    if (!width||!height||width>8192||height>8192) return 0;
    return std::size_t((width+1023u)/1024u)*((height+511u)/512u)*32768u;
}
struct AgcHtileUniform {
    bool clear_depth{},clear_stencil{};
    std::uint32_t depth_bits{},stencil_value{},expanded_word{};
};
inline const char* DecodeAgcHtileUniform(const AgcDepthRegisters& regs,
    const AgcDepthAttachment& depth,std::span<const std::uint8_t> bytes,
    AgcHtileUniform& output) {
    if (!depth.active||!depth.htile_address||(depth.htile_address&0x7fffu)||
        depth.depth_tile!=24u||(depth.stencil_address&&depth.stencil_tile!=24u))
        return "htile-surface-layout";

    if (!(regs.present&(1u<<22u))||(regs.words[22]&~0x40000u))
        return "htile-encoding-contract";
    if (bytes.size()!=AgcHtileStorageBytes(depth.width,depth.height)||bytes.empty())
        return "htile-footprint";
    std::uint32_t pattern{};
    std::memcpy(&pattern,bytes.data(),4);
    for (std::size_t i=4;i<bytes.size();i+=4) {
        std::uint32_t word{};std::memcpy(&word,bytes.data()+i,4);
        if (word!=pattern) return "htile-mixed-compression";
    }
    const auto zmask=pattern&15u;
    if (zmask!=0u&&zmask!=15u) return "htile-depth-compression";
    const bool stencil_metadata=depth.stencil_address&&!(regs.words[9]&(1u<<29u));
    const auto smem=stencil_metadata?(pattern>>8u)&3u:3u;
    if (smem!=0u&&smem!=3u) return "htile-stencil-compression";
    AgcHtileUniform result;
    result.clear_depth=zmask==0u;result.clear_stencil=smem==0u;


    result.expanded_word=stencil_metadata?0xfffff3ffu:0xfffc000fu;
    if (result.clear_depth) {
        if (!(regs.present&(1u<<7u))) return "htile-depth-clear-missing";
        const auto value=std::bit_cast<float>(regs.words[7]);
        if (!std::isfinite(value)) return "htile-depth-clear-nonfinite";
        const auto clamped=std::clamp(value,0.0f,1.0f);
        result.depth_bits=depth.depth_format==1u
            ?std::uint32_t(std::lround(clamped*65535.0f)):std::bit_cast<std::uint32_t>(clamped);
    }
    if (result.clear_stencil) {
        if (!(regs.present&(1u<<6u))) return "htile-stencil-clear-missing";
        result.stencil_value=regs.words[6]&255u;
    }
    output=result;return nullptr;
}
inline bool FillAgcDepthClearPlane(std::span<std::uint8_t> plane,
    std::uint32_t element_bytes,std::uint32_t value
#if defined(LSX4_PS5_DESKTOP_PATH)
    ,bool bulk = false
#endif
    ) {
    if ((element_bytes!=1u&&element_bytes!=2u&&element_bytes!=4u)||plane.size()%element_bytes)
        return false;
#if defined(LSX4_PS5_DESKTOP_PATH)
    if (bulk) {
        if (plane.empty()) return true;


        std::array<std::uint8_t,4> seed{};
        for (std::uint32_t byte=0;byte<element_bytes;++byte)
            seed[byte]=std::uint8_t(value>>(byte*8u));
        if (std::all_of(seed.begin(),seed.begin()+element_bytes,
                [&](auto byte){return byte==seed[0];})) {
            std::memset(plane.data(),seed[0],plane.size());
        } else {
            std::memcpy(plane.data(),seed.data(),element_bytes);
            for (std::size_t filled=element_bytes;filled<plane.size();) {
                const auto count=std::min(filled,plane.size()-filled);

                std::memcpy(plane.data()+filled,plane.data(),count);filled+=count;
            }
        }
        return true;
    }
#endif
    for (std::size_t i=0;i<plane.size();i+=element_bytes)
        for (std::uint32_t byte=0;byte<element_bytes;++byte)
            plane[i+byte]=std::uint8_t(value>>(byte*8u));
    return true;
}
inline bool AgcDepthRangesOverlap(std::uint64_t a,std::size_t an,
                                 std::uint64_t b,std::size_t bn) {
    if (!a||!b||!an||!bn) return false;
    if (a>UINT64_MAX-an||b>UINT64_MAX-bn) return true;
    return a<b+bn&&b<a+an;
}
}

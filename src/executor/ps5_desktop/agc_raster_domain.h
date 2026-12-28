// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>

namespace Lsx4::Ps5Desktop {



struct AgcRasterDomain {
    std::uint32_t screen_br{}, window_offset{};
    std::array<std::uint32_t, 8> scissors{};
    bool viewport_scissor{}, complete{}, depth_stencil_active{};
};
struct AgcScissor {std::uint32_t x{}, y{}, width{}, height{};};
template<class Read, class Has>
AgcRasterDomain ReadAgcRasterDomain(Read read, Has has) {
    AgcRasterDomain result;
    result.complete = has(0x80u) && has(0x292u);
    constexpr std::array<std::uint32_t, 4> bases{0xcu, 0x81u, 0x90u, 0x94u};
    result.viewport_scissor = (read(0x292u) & 2u) != 0u;
    result.window_offset = read(0x80u);
    for (unsigned i=0; i<bases.size(); ++i) {
        if (i != 3u || result.viewport_scissor)
            result.complete &= has(bases[i]) && has(bases[i]+1u);
        result.scissors[2u*i] = read(bases[i]);
        result.scissors[2u*i+1u] = read(bases[i]+1u);
    }
    result.screen_br = result.scissors[1];


    const auto dc=read(0x200u), rc=read(0u);
    result.depth_stencil_active = ((read(0x10u)&3u) && ((dc&0xeu)||(rc&1u))) ||
        ((read(0x11u)&1u) && ((dc&1u)||(rc&2u)));
    return result;
}
inline bool ResolveAgcScreenExtent(const AgcRasterDomain& domain,
    std::uint32_t& width, std::uint32_t& height) {
    const auto w=domain.screen_br & 0xffffu, h=domain.screen_br >> 16u;
    if (!domain.complete || domain.depth_stencil_active ||
        !w || !h || w>8192u || h>8192u) return false;
    width=w; height=h;
    return true;
}
inline bool ResolveAgcScissor(const AgcRasterDomain& domain,
    std::uint32_t width, std::uint32_t height, AgcScissor& output) {
    if (!domain.complete || domain.window_offset != 0u ||
        !width || !height || width>8192u || height>8192u) return false;
    AgcScissor scissor{0,0,width,height};
    for (unsigned i=0; i<(domain.viewport_scissor ? 4u : 3u); ++i) {
        const auto tl=domain.scissors[2u*i], br=domain.scissors[2u*i+1u];
        if (i && ((tl & 0x8000u) || (br & 0x80008000u))) return false;
        const auto x=tl&0xffffu, y=(tl>>16u)&(i ? 0x7fffu : 0xffffu);
        const auto right=br&0xffffu, bottom=br>>16u;
        if (x>right || y>bottom) return false;
        const auto clipped_right=std::min(scissor.x+scissor.width,right);
        const auto clipped_bottom=std::min(scissor.y+scissor.height,bottom);
        scissor.x=std::max(scissor.x,x); scissor.y=std::max(scissor.y,y);
        scissor.width=clipped_right>scissor.x ? clipped_right-scissor.x : 0u;
        scissor.height=clipped_bottom>scissor.y ? clipped_bottom-scissor.y : 0u;
    }
    output=scissor;
    return true;
}
template<class Read, class Has>
bool IsAgcDepthMetadataBlit(Read read, Has has) {
    constexpr std::array<std::uint32_t, 9> required{
        0u,0x200u,0x202u,0x203u,0x1c4u,0x1c5u,0x2dcu,0x8eu,0x8fu};
    for (const auto reg:required) if (!has(reg)) return false;
    const auto render=read(0u);
    if (!(render&0x70u) || (render&~0x70u) || (read(0x200u)&0xfu)) return false;
    if (((read(0x202u)>>4u)&7u) && (read(0x8eu)&read(0x8fu))) return false;
    return !(read(0x203u)&0x547u) && !read(0x1c4u) && !read(0x1c5u) &&
        !(read(0x2dcu)&1u);
}
}

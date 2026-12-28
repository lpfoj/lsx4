// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <bit>
#include <cstdint>
#include <cstring>
#include <span>
#include "agc_native_swizzle.h"

namespace Lsx4::Ps5Desktop {



inline bool AgcVideoOut32Format(std::uint64_t format) {
    return format==0x8000000022000000ull||format==0x8000000000000000ull||
           format==0x8100000022000000ull||format==0x8100000000000000ull;
}
inline std::size_t AgcVideoOut32StorageBytes(std::uint32_t width,std::uint32_t height) {
    if (!width||!height||width>8192||height>8192) return 0;
    return std::size_t((width+127u)/128u)*((height+127u)/128u)*65536u;
}
inline std::size_t AgcVideoOut32ByteOffset(std::uint32_t width,std::uint32_t x,std::uint32_t y) {
    const auto& equation=*AgcNativeSwizzleEquation(27u,4u);
    const auto offset=AgcNativeSwizzleTerm(equation,x,0)^AgcNativeSwizzleTerm(equation,y,12);
    return (std::size_t(y/128u)*((width+127u)/128u)+x/128u)*65536u+offset;
}
inline bool ConvertAgcVideoOut32Texel(std::uint32_t pixel,std::uint64_t format,std::uint32_t& rgba) {
    if (!AgcVideoOut32Format(format)) return false;
    const bool rgb_order=(format&0x22000000ull)!=0;
    if ((format>>56u)==0x80u) {
        rgba=rgb_order?pixel:(pixel&0xff00ff00u)|((pixel&255u)<<16u)|((pixel>>16u)&255u);
    } else {
        const auto to8=[](std::uint32_t v){return (v*255u+511u)/1023u;};
        const auto low=to8(pixel&1023u),green=to8((pixel>>10u)&1023u),high=to8((pixel>>20u)&1023u);
        rgba=(rgb_order?low:high)|(green<<8u)|((rgb_order?high:low)<<16u)|((pixel>>30u)*85u<<24u);
    }
    return true;
}


using AgcVideoOutRowSplitter = void (*)(std::uint32_t rows, void* context,
    void (*body)(void* context, std::uint32_t first, std::uint32_t last));
inline bool DecodeAgcVideoOut32Rgba(std::span<const std::uint8_t> tiled,
    std::span<std::uint8_t> rgba,std::uint32_t width,std::uint32_t height,std::uint64_t format,
    AgcVideoOutRowSplitter split=nullptr) {
    const auto required=AgcVideoOut32StorageBytes(width,height);


    if (!required||!AgcVideoOut32Format(format)||tiled.size()<required||
        rgba.size()!=std::size_t(width)*height*4u) return false;

    std::array<std::uint32_t,128> x_terms{},y_terms{};
    const auto& equation=*AgcNativeSwizzleEquation(27u,4u);
    for (unsigned i=0;i<128;++i) {
        x_terms[i]=AgcNativeSwizzleTerm(equation,i,0);
        y_terms[i]=AgcNativeSwizzleTerm(equation,i,12);
    }

    const auto rows=[&](std::uint32_t first,std::uint32_t last) {
        for (std::uint32_t y=first;y<last;++y)
            for (std::uint32_t x=0;x<width;++x) {
                std::uint32_t pixel{},converted{};
                const auto offset=(std::size_t(y/128u)*((width+127u)/128u)+x/128u)*65536u+
                    (x_terms[x%128u]^y_terms[y%128u]);
                std::memcpy(&pixel,tiled.data()+offset,4);
                ConvertAgcVideoOut32Texel(pixel,format,converted);
                std::memcpy(rgba.data()+(std::size_t(y)*width+x)*4u,&converted,4);
            }
    };
    if (split) {
        split(height,const_cast<void*>(static_cast<const void*>(&rows)),
            [](void* context,std::uint32_t first,std::uint32_t last) {
                (*static_cast<const decltype(rows)*>(context))(first,last);
            });
    } else {
        rows(0u,height);
    }
    return true;
}
}

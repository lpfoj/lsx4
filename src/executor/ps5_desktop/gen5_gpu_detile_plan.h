// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "agc_native_swizzle.h"
#include <cstddef>
#include <array>
#include <algorithm>
#include <span>
#include <vector>

namespace Lsx4::Ps5Desktop {
struct Gen5GpuDetilePlan {
    std::uint32_t width{},height{},element_bytes{},table_word{},word_count{};
    std::uint32_t linear_slice_bytes{},source_slice_bytes{},depth{},mode{};
    std::size_t source_bytes{},linear_bytes{};
    std::vector<std::uint32_t> tables;
};
struct Gen5GpuDetileDispatch {
    std::array<std::uint32_t,3> groups{};
    bool rows{};
    explicit operator bool() const { return groups[0]&&groups[1]&&groups[2]; }
};



inline Gen5GpuDetileDispatch MakeGen5GpuDetileDispatch(
        const Gen5GpuDetilePlan& p, const std::array<std::uint32_t,3>& limits,
        bool prefer_rows) {
    if(!p.word_count||!limits[0]||!limits[1]||!limits[2])return {};
    const auto row_bytes=std::uint64_t(p.width)*p.element_bytes;
    const auto row_groups=(row_bytes/4u+127u)/128u;
    if(prefer_rows&&row_bytes&&row_bytes%4u==0u&&p.height&&p.depth&&
       row_groups<=limits[0]&&p.height<=limits[1]&&p.depth<=limits[2]&&
       row_bytes*p.height==p.linear_slice_bytes&&
       row_bytes*p.height*p.depth==std::uint64_t(p.word_count)*4u)
        return {{{static_cast<std::uint32_t>(row_groups),p.height,p.depth}},true};
    const auto count=(p.word_count+127u)/128u;
    const auto gx=std::min(count,limits[0]);
    const auto gy=(count+gx-1u)/gx;
    if(gy>limits[1])return {};
    return {{{gx,gy,1u}},false};
}



inline bool MakeGen5GpuDetilePlan(std::uint32_t mode,std::uint32_t width,
        std::uint32_t height,std::uint32_t bytes,std::size_t source_bytes,
        std::size_t destination_bytes,Gen5GpuDetilePlan& out,std::uint32_t depth=1) {
    out={};
    if((mode!=24u&&mode!=27u) || !std::has_single_bit(bytes) || bytes>16u || !width || !height ||
       !depth || depth>256u || width>16384u || height>16384u ||
       source_bytes>0x20000000u || source_bytes%depth || (source_bytes/depth)%4u ||
       (std::uint64_t(width)*bytes)%4u) return false;
    const auto* equation=AgcNativeSwizzleEquation(mode,bytes);
    if(!equation)return false;
    const auto bits=16u-std::countr_zero(bytes);
    const auto xb=(bits+1u)/2u, yb=bits/2u;
    const auto wide=(width+(1u<<xb)-1u)>>xb, high=(height+(1u<<yb)-1u)>>yb;
    const auto tiled=std::uint64_t(wide)*high*65536u;
    const auto linear=std::uint64_t(width)*height*bytes;
    if(tiled>source_bytes/depth || linear*depth>destination_bytes || linear*depth>0x20000000u)return false;
    out.width=width;out.height=height;out.element_bytes=bytes;out.depth=depth;out.mode=mode;
    out.linear_slice_bytes=static_cast<std::uint32_t>(linear);
    out.source_slice_bytes=static_cast<std::uint32_t>(source_bytes/depth);
    out.table_word=static_cast<std::uint32_t>(source_bytes/4);
    out.word_count=static_cast<std::uint32_t>(linear*depth/4);
    out.source_bytes=source_bytes;out.linear_bytes=static_cast<std::size_t>(linear*depth);
    out.tables.resize(std::size_t(width)+2u*height+depth);
    for(std::uint32_t x=0;x<width;x++)
        out.tables[x]=(x>>xb)*65536u+AgcNativeSwizzleTerm(*equation,x,0);
    for(std::uint32_t y=0;y<height;y++){
        out.tables[width+y]=AgcNativeSwizzleTerm(*equation,y,12);
        out.tables[width+height+y]=(y>>yb)*wide*65536u;
    }
    for(std::uint32_t z=0;z<depth;++z)
        out.tables[width+2u*height+z]=AgcNativeSwizzleTerm(*equation,z,24);
    return true;
}
inline std::uint32_t Gen5DetileSourceByte(const Gen5GpuDetilePlan& p,std::uint32_t byte){
    const auto z=byte/p.linear_slice_bytes,local=byte%p.linear_slice_bytes;
    const auto pixel=local/p.element_bytes,x=pixel%p.width,y=pixel/p.width;
    return z*p.source_slice_bytes+(p.tables[x]^p.tables[p.width+y]^p.tables[p.width+2u*p.height+z])+
        p.tables[p.width+p.height+y]+local%p.element_bytes;
}
}

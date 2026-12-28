// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "agc_native_swizzle.h"
#include <cstddef>
#include <cstring>
#include <span>

namespace Lsx4::Ps5Desktop {




inline bool SeedGen5ColorRetilePadding(std::span<std::uint8_t> destination,
        std::span<const std::uint8_t> fresh,std::uint32_t mode,std::uint32_t width,
        std::uint32_t height,std::uint32_t bytes,std::size_t& copied) {
    copied=0;
    if(destination.size()!=fresh.size() || (mode!=24u && mode!=27u) ||
            !width || !height || width>16384u || height>16384u ||
            !std::has_single_bit(bytes) || bytes<4u || bytes>16u)return false;
    const auto* equation=AgcNativeSwizzleEquation(mode,bytes);
    if(!equation)return false;
    constexpr unsigned bits=16,block=65536;
    const auto byte_bits=static_cast<unsigned>(std::countr_zero(bytes));
    const auto n=bits-byte_bits,xb=(n+1u)/2u,yb=n-xb;
    const auto bw=1u<<xb,bh=1u<<yb;
    const auto wide=(std::uint64_t(width)+bw-1u)/bw,high=(std::uint64_t(height)+bh-1u)/bh;
    const auto required=wide*high*block;
    if(required>destination.size() || destination.size()>0x20000000u)return false;
    for(unsigned bit=0;bit<byte_bits;++bit)if((*equation)[bit])return false;
    std::array<std::uint32_t,16> basis{};
    unsigned rank{};
    for(unsigned variable=0;variable<n;++variable) {
        std::uint32_t value{};
        for(unsigned bit=0;bit<bits;++bit) {
            const auto mask=(*equation)[bit]>>(variable<xb?0u:12u);
            const auto coordinate_bit=variable<xb?variable:variable-xb;
            value|=((mask>>coordinate_bit)&1u)<<bit;
        }
        for(unsigned bit=bits;bit-->0u;)if(value&(1u<<bit)) {
            if(basis[bit])value^=basis[bit];
            else {basis[bit]=value;++rank;break;}
        }
    }
    if(rank!=n)return false;
    const auto copy=[&](std::size_t offset,std::size_t size) {
        std::memmove(destination.data()+offset,fresh.data()+offset,size);copied+=size;
    };
    const bool edge_row=height%bh!=0u,edge_column=width%bw!=0u;
    if(edge_row)copy(static_cast<std::size_t>((high-1u)*wide*block),static_cast<std::size_t>(wide*block));
    if(edge_column)for(std::uint64_t row=0;row<high-(edge_row?1u:0u);++row)
        copy(static_cast<std::size_t>((row*wide+wide-1u)*block),block);
    if(required<destination.size())copy(static_cast<std::size_t>(required),destination.size()-required);
    return true;
}
}

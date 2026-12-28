// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstring>
#include <cstdint>
#include <span>
#include <vector>

namespace Lsx4::Ps5Desktop {


enum class AgcColorMode { Legacy, Disabled, Normal, Metadata, Unsupported };
struct AgcColorMetadata {
    AgcColorMode mode{AgcColorMode::Legacy};
    std::uint32_t raw_control{}, raw_info{};
    std::uint64_t dcc_address{}, cmask_address{};
    std::array<std::uint32_t, 2> clear_words{};
    bool dcc{}, cmask{}, cmask_layout{}, full_surface{}, simple_surface{};
};
template<class Read, class Has>
AgcColorMetadata ReadAgcColorMetadata(Read read, Has has, std::uint32_t slot,
                                      std::uint32_t width, std::uint32_t height) {
    AgcColorMetadata r;
    if (!has(0x202u)) return r;
    r.raw_control=read(0x202u);
    const auto mode=(r.raw_control>>4u)&7u;
    r.mode=mode==0 ? AgcColorMode::Disabled : mode==1 ? AgcColorMode::Normal
        : (mode==2 || mode==6) ? AgcColorMode::Metadata : AgcColorMode::Unsupported;
    if (slot>=8 || !has(0x31cu+slot*15u)) return r;
    const auto base=slot*15u;
    r.raw_info=read(0x31cu+base);
    r.dcc=(r.raw_info&(1u<<28u))!=0;
    r.cmask=(r.raw_info&(1u<<13u))!=0;
    r.cmask_address=(std::uint64_t(read(0x31fu+base))<<8u) |
        (std::uint64_t(read(0x398u+slot)&0xffu)<<40u);
    r.cmask_layout=has(0x3b8u+slot) &&
        ((read(0x3b8u+slot)>>19u)&31u)==24u &&
        (read(0x3b8u+slot)&0x4000000u)!=0 &&
        (read(0x398u+slot)&~0xffu)==0;
    r.dcc_address=(std::uint64_t(read(0x325u+base))<<8u) |
        (std::uint64_t(read(0x3a8u+slot)&0xffu)<<40u);
    r.clear_words={read(0x323u+base),read(0x324u+base)};
    r.simple_surface=has(0x31bu+base) && read(0x31bu+base)==0 &&
        has(0x3b0u+slot) && (read(0x3b0u+slot)>>28u)==0 &&
        has(0x3b8u+slot) && ((read(0x3b8u+slot)>>24u)&3u)!=2u &&
        has(0x31du+base) && read(0x31du+base)==0;
    if (!width || !height || !r.simple_surface ||
        !has(0x8eu) || (read(0x8eu)&~(0xfu<<(slot*4u)))!=0 ||
        (r.raw_control&~0x70u)!=0xcc0000u ||
        !has(0x200u) || (read(0x200u)&15u)!=0 ||
        !has(0u) || (read(0u)&15u)!=0 ||
        !has(0x2f8u) || read(0x2f8u)!=0 ||
        !has(0x80u) || read(0x80u)!=0 ||
        !has(0x206u) || read(0x206u)!=0x43fu) return r;
    std::array<float,4> v{};
    for (unsigned i=0;i<4;++i) {
        if (!has(0x10fu+i)) return r;
        v[i]=std::bit_cast<float>(read(0x10fu+i));
        if (!std::isfinite(v[i])) return r;
    }
    if (v[1]-std::abs(v[0])>0 || v[1]+std::abs(v[0])<width ||
        v[3]-std::abs(v[2])>0 || v[3]+std::abs(v[2])<height) return r;
    for (const auto start : {0xcu,0x81u,0x90u,0x94u}) {
        if (start==0x94u) {
            if (!has(0x292u)) return r;
            if ((read(0x292u)&2u)==0) continue;
        }
        if (!has(start)||!has(start+1u)) return r;
        const auto tl=read(start), br=read(start+1u);
        const auto mask=start==0xcu ? 0xffffu : 0x7fffu;
        if ((tl&mask)!=0 || ((tl>>16u)&mask)!=0 ||
            (br&mask)<width || ((br>>16u)&mask)<height) return r;
    }
    r.full_surface=true;
    return r;
}
enum class Gen5DccKey { Unsupported, Uncompressed, Zero, ZeroOne, OneZero, One, Register };



inline bool FillGen5ClearTexels(std::span<std::uint8_t> output,
                               std::span<const std::uint8_t> texel) {
    if (texel.empty() || texel.size()>16u || output.size()%texel.size()) return false;
    if(output.empty())return true;

    std::array<std::uint8_t,16> seed{};
    std::memcpy(seed.data(),texel.data(),texel.size());
    std::memcpy(output.data(),seed.data(),texel.size());
    for(std::size_t filled=texel.size();filled<output.size();) {
        const auto count=std::min(filled,output.size()-filled);
        std::memcpy(output.data()+filled,output.data(),count);
        filled+=count;
    }
    return true;
}
inline std::size_t Gen5CmaskBytes(std::uint32_t width,std::uint32_t height) {
    if (!width || !height || width>8192 || height>8192) return 0;
    return std::size_t((width+1023u)/1024u)*((height+511u)/512u)*4096u;
}
inline std::size_t Gen5CmaskNibble(std::uint32_t tile_x,std::uint32_t tile_y,
                                  std::uint32_t width) {
    constexpr std::array<std::uint32_t,13> xm{
        8,0,64,0,128,0,256,0,512,8,16,64,32};
    constexpr std::array<std::uint32_t,13> ym{
        0,16,0,64,0,128,0,256,0,8,16,32,64};
    const auto x=tile_x*8u,y=tile_y*8u;
    std::size_t nibble=0;
    for (unsigned bit=0;bit<13;++bit)
        nibble|=std::size_t(std::popcount((x&xm[bit])^(y&ym[bit]))&1u)<<bit;
    return (std::size_t(y/512u)*((width+1023u)/1024u)+x/1024u)*8192u+nibble;
}


inline bool ExpandGen5Cmask(std::uint32_t width,std::uint32_t height,
    std::uint32_t bytes,std::span<const std::uint8_t> mask,
    std::span<std::uint8_t> linear,std::array<std::uint32_t,2> clear,
    bool dcc,bool& changed) {
    changed=false;
    if (!Gen5CmaskBytes(width,height) || mask.size()!=Gen5CmaskBytes(width,height) ||
        !bytes || bytes>8 || linear.size()!=std::uint64_t(width)*height*bytes) return false;
    const auto code=[&](unsigned x,unsigned y) {
        const auto nibble=Gen5CmaskNibble(x,y,width);
        return (mask[nibble/2u]>>((nibble%2u)*4u))&15u;
    };
    for (unsigned y=0;y<(height+7u)/8u;++y)for(unsigned x=0;x<(width+7u)/8u;++x) {
        const auto c=code(x,y);
        if (c!=15u && (c!=0u || dcc)) return false;
        changed|=c==0u;
    }
    if (!changed) return true;


    std::array<std::uint8_t,64> row{};
    for(unsigned x=0;x<8u;++x)for(unsigned b=0;b<bytes;++b)
        row[x*bytes+b]=std::uint8_t(clear[b/4u]>>((b%4u)*8u));
    for(unsigned ty=0;ty<(height+7u)/8u;++ty)for(unsigned tx=0;tx<(width+7u)/8u;++tx) {
        if(code(tx,ty)!=0u)continue;
        const auto x=tx*8u,y=ty*8u;
        const auto count=std::min(8u,width-x)*bytes;
        for(unsigned dy=0;dy<std::min(8u,height-y);++dy)
            std::memcpy(linear.data()+(std::size_t(y+dy)*width+x)*bytes,row.data(),count);
    }
    return true;
}
inline Gen5DccKey ClassifyUniformGen5Dcc(std::span<const std::uint8_t> keys) {
    if (keys.empty() || !std::ranges::all_of(keys,[&](auto value){return value==keys[0];}))
        return Gen5DccKey::Unsupported;
    switch(keys[0]) {
    case 0xff:return Gen5DccKey::Uncompressed;
    case 0x00:return Gen5DccKey::Zero;
    case 0x40:return Gen5DccKey::ZeroOne;
    case 0x80:return Gen5DccKey::OneZero;
    case 0xc0:return Gen5DccKey::One;
    case 0x20:return Gen5DccKey::Register;
    default:return Gen5DccKey::Unsupported;
    }
}

inline bool MakeGen5DccClearTexel(Gen5DccKey key, std::uint32_t format,
    std::uint32_t number, std::uint32_t order, std::uint32_t bytes,
    std::array<std::uint32_t,2> words, std::array<std::uint8_t,16>& output) {
    if (!bytes || bytes>16 || key==Gen5DccKey::Unsupported || key==Gen5DccKey::Uncompressed)
        return false;
    std::array<std::uint8_t,16> next{};
    if (key==Gen5DccKey::Register) {
        if (bytes>8) return false;
        for (unsigned i=0;i<bytes;++i) next[i]=std::uint8_t(words[i/4]>>((i%4)*8));
    } else if (key!=Gen5DccKey::Zero) {
        if (order!=0) return false;
        const auto rgb=key==Gen5DccKey::OneZero || key==Gen5DccKey::One;
        const auto alpha=key==Gen5DccKey::ZeroOne || key==Gen5DccKey::One;
        if (format==10 && number==0 && bytes==4) {
            for(unsigned i=0;i<4;++i) next[i]=(i==3 ? alpha : rgb) ? 0xff : 0;
        } else if (format==12 && bytes==8 && (number==7 || number==0)) {
            for(unsigned i=0;i<4;++i) {
                const std::uint16_t value=(i==3 ? alpha : rgb) ? (number==7 ? 0x3c00 : 0xffff) : 0;
                next[i*2]=std::uint8_t(value);next[i*2+1]=std::uint8_t(value>>8);
            }
        } else return false;
    }
    output=next;
    return true;
}
}

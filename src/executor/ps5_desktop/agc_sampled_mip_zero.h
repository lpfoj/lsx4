// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <cstring>
#include <span>

namespace Lsx4::Ps5Desktop {





struct AgcSampledMipZero {
    bool active{};
    std::uint64_t total_bytes{}, offset{}, bytes{};
    std::uint32_t decode_width{}, decode_height{}, x{}, y{};
};

inline bool PlanAgcSampledMipZero(std::uint32_t width, std::uint32_t height,
        std::uint32_t bytes, std::uint32_t levels, std::uint32_t tile,
        AgcSampledMipZero& out) {

    if (!width || !height || width > 8192 || height > 8192 || !levels || levels > 16 ||
        !std::has_single_bit(bytes) || bytes > 16) return false;
    if (tile != 0 && tile != 5 && tile != 9 && tile != 24 && tile != 27) return false;
    if (tile == 24 && bytes > 8) return false;
    const auto ceil_shift = [](std::uint32_t v, unsigned l) { return (v + (1u << l) - 1u) >> l; };
    const auto align = [](std::uint64_t v, std::uint64_t a) { return (v + a - 1u) & ~(a - 1u); };
    AgcSampledMipZero p{.active=true, .decode_width=width, .decode_height=height};
    if (!tile) {
        for (unsigned l = levels; l-- > 0;) {
            const auto size = align(std::uint64_t(ceil_shift(width,l))*bytes,256)*ceil_shift(height,l);
            if (!l) { p.offset=p.total_bytes; p.bytes=size; }
            p.total_bytes+=size;
        }
    } else {
        const auto block = tile == 5 ? 4096u : 65536u;
        const auto bits = std::countr_zero(block/bytes);
        const auto bw=1u<<((bits+1u)/2u), bh=1u<<(bits/2u);
        auto tw=bw/2, th=bh;
        if (tile==24 && bytes<4) { tw=64; th=128; }
        unsigned tail=levels;
        if (levels>1) for (unsigned l=0;l<levels;++l) {
            if (ceil_shift(width,l)<=tw && ceil_shift(height,l)<=th &&
                levels-l<=(block==4096?8u:12u)) { tail=l; break; }
        }
        p.total_bytes=tail<levels?block:0;
        for (unsigned l=tail;l-- > 0;) {
            const auto size=align(ceil_shift(width,l),bw)*align(ceil_shift(height,l),bh)*bytes;
            if (!l) { p.offset=p.total_bytes; p.bytes=size; }
            p.total_bytes+=size;
        }
        if (!tail) {



            p.bytes=block; p.decode_width=bw; p.decode_height=bh;
            p.x=bw/2;
            if (p.x+width>bw || height>bh) return false;
        }
    }
    if (!p.bytes || p.total_bytes>0x20000000ull || p.offset>p.total_bytes ||
        p.bytes>p.total_bytes-p.offset) return false;
    out=p;
    return true;
}

template<class Binding>
bool PrepareAgcSampledMipZero(const Binding& image, bool native,
        std::uint32_t element_width, std::uint32_t element_height,
        std::uint32_t bytes, AgcSampledMipZero& out) {
    out={};


    if (!native || image.type!=9 || image.depth!=1 || !image.read || image.written ||
        image.atomic || image.descriptor_dword_count<6 || !(image.descriptor[5]&0xf0u)) return true;
    const unsigned base=(image.descriptor[3]>>12)&15u;
    const unsigned last=(image.descriptor[3]>>16)&15u;
    const unsigned max=(image.descriptor[5]>>4)&15u;
    if (base || last>max || (image.descriptor[4]>>16 & 0x1fffu)) return false;
    if (image.guest_address==0 || !PlanAgcSampledMipZero(
            element_width,element_height,bytes,max+1,image.tile_mode,out)) return false;
    return image.guest_address<=UINT64_MAX-out.total_bytes;
}

inline bool CropAgcMipZero(std::span<const std::uint8_t> source,
        std::span<std::uint8_t> destination, const AgcSampledMipZero& p,
        std::uint32_t width, std::uint32_t height, std::uint32_t bytes) {
    if (!p.active || !bytes || bytes>16 || p.x>p.decode_width || p.y>p.decode_height ||
        width>p.decode_width-p.x || height>p.decode_height-p.y ||
        std::uint64_t(p.decode_width)*p.decode_height*bytes>source.size() ||
        std::uint64_t(width)*height*bytes>destination.size()) return false;
    for (unsigned row=0;row<height;++row)
        std::memcpy(destination.data()+std::size_t(row)*width*bytes,
            source.data()+(std::size_t(row+p.y)*p.decode_width+p.x)*bytes,
            std::size_t(width)*bytes);
    return true;
}
}

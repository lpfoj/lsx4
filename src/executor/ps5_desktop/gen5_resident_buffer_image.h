// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstdint>
#include <limits>

namespace Lsx4::Ps5Desktop {



struct Gen5ResidentBufferImageRows {
    std::uint64_t row_bytes{}, source_pitch{}, rows{}, layers{}, source_offset{}, destination_offset{};
    static Gen5ResidentBufferImageRows Plan(std::uint32_t mode,std::uint32_t width,
            std::uint32_t height,std::uint32_t element_bytes,std::uint32_t layers,
            std::uint64_t guest_bytes,std::uint64_t linear_bytes,std::uint64_t source_offset,
            std::uint64_t destination_offset,std::uint64_t source_size,std::uint64_t destination_size) noexcept {
        if(mode || !width || !height || !layers || layers>256 || !element_bytes || element_bytes>16 ||
                width>16384 || height>16384 || (source_offset|destination_offset)%4) return {};
        const auto row=std::uint64_t(width)*element_bytes,pitch=(row+255u)&~UINT64_C(255);
        const auto rows=std::uint64_t(height)*layers;
        if(row%4 || rows*row!=linear_bytes || rows*pitch!=guest_bytes ||
                guest_bytes>source_size || source_offset>source_size-guest_bytes ||
                linear_bytes>destination_size || destination_offset>destination_size-linear_bytes) return {};
        return {row,pitch,height,layers,source_offset,destination_offset};
    }
    explicit operator bool() const noexcept{return row_bytes!=0;}
    template<class Copy> void Record(Copy&& copy) const {
        for(std::uint64_t layer=0;layer<layers;++layer)for(std::uint64_t row=0;row<rows;++row) {
            const auto index=layer*rows+row;
            copy(source_offset+index*source_pitch,destination_offset+index*row_bytes,row_bytes);
        }
    }
};
}
#endif

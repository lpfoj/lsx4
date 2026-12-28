// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <cstring>
#include <span>
#include <string_view>

namespace Lsx4::Ps5Desktop {
inline bool IsSonsPipelineAssetModule(std::string_view title,
                                      std::string_view filename) {
    return title == "PPSA28997" && filename == "Il2cppUserAssemblies.prx";
}






inline bool SetSonsPipelineRenderScale(std::span<std::uint8_t> image,
    std::string_view title, std::string_view filename, unsigned divisor) {
    if (!IsSonsPipelineAssetModule(title,filename) ||
        (divisor != 2 && divisor != 3 && divisor != 6)) return false;
    constexpr std::size_t offset = 0x4162822;

    constexpr std::array<std::uint8_t,55> original{
        0xc4,0xc1,0x7a,0x10,0x45,0x60,0xc4,0xe2,0x79,0x18,0x15,0xa7,0xd2,0x31,0x01,
        0xc5,0xf2,0x5c,0xc8,0xc5,0xf0,0x54,0xca,0xc5,0xf2,0xc2,0x0d,0xd6,0xcf,0x31,0x01,0x01,
        0xc4,0xe2,0x79,0x18,0x15,0x95,0xcc,0x31,0x01,0xc4,0xe3,0x79,0x4a,0xca,0x10,
        0xc5,0xfa,0x11,0x8b,0x4c,0x01,0x00,0x00};
    if (offset > image.size() || original.size() > image.size()-offset ||
        std::memcmp(image.data()+offset,original.data(),original.size())) return false;
    auto replacement=original;



    std::fill(replacement.begin()+6,replacement.begin()+47,0x90);
    replacement[6]=0xc5;replacement[7]=0xfa;replacement[8]=0x10;replacement[9]=0x0d;
    constexpr std::int32_t displacement=43-14;
    std::memcpy(replacement.data()+10,&displacement,4);
    replacement[14]=0xeb;replacement[15]=47-16;
    const auto bits=std::bit_cast<std::uint32_t>(1.0f/static_cast<float>(divisor));
    std::memcpy(replacement.data()+43,&bits,sizeof(bits));
    std::memcpy(image.data()+offset,replacement.data(),replacement.size());
    return true;
}
}

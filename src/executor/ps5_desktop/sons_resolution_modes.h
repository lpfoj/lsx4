// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <span>
#include <string_view>

namespace Lsx4::Ps5Desktop {

inline constexpr std::size_t SonsResolutionModesOffset = 0x1550a60;









inline bool HasSonsOriginalResolutionModes(std::span<const std::uint8_t> image) {
    constexpr auto offset = SonsResolutionModesOffset;
    static constexpr char original[] =
        "\x55\x48\x89\xe5\x41\x57\x41\x56\x41\x55\x41\x54"
        "\x53\x50\xbb\x40\x01\x00\x00\x41\xbe\x80\x07\x00"
        "\x00\x49\xbf\x00\x00\x00\x00\x01\x00\x00\x00\x41"
        "\xbc\xa0\x00\x00\x00\x48\xc7\x46\x10\x00\x00\x00"
        "\x00\x66\x66\x66\x66\x66\x66\x2e\x0f\x1f\x84\x00"
        "\x00\x00\x00\x00\x4c\x8b\x6e\x10\x48\x8b\x46\x18"
        "\x49\xff\xc5\x48\xd1\xe8\x49\x39\xc5\x77\x3a\x4c"
        "\x89\x6e\x10\x43\x8d\x04\xf6\x49\xc1\xe5\x04\x48"
        "\x8b\x0e\xc1\xe8\x04\x41\x81\xfe\x80\x0c\x00\x00"
        "\x41\x0f\x44\xdc\x46\x89\x74\x29\xf0\x41\x01\xde"
        "\x42\x89\x44\x29\xf4\x4e\x89\x7c\x29\xf8\x41\x81"
        "\xfe\x01\x0f\x00\x00\x72\xb5\xeb\x12\x48\x89\xf7"
        "\x48\x89\x75\xd0\xe8\x17\x08\x32\xff\x48\x8b\x75"
        "\xd0\xeb\xb4\x48\x83\xc4\x08\x5b\x41\x5c\x41\x5d"
        "\x41\x5e\x41\x5f\x5d\xc3";
    constexpr auto size = sizeof(original) - 1;
    return offset <= image.size() && size <= image.size() - offset &&
        std::memcmp(image.data() + offset, original, size) == 0;
}

inline bool AddSonsLowResolutionModes(std::span<std::uint8_t> image,
                                     std::string_view title, bool opted_in) {
    if (!opted_in || title != "PPSA28997" || !HasSonsOriginalResolutionModes(image)) return false;
    constexpr auto offset = SonsResolutionModesOffset;


    image[offset + 21] = 0x40;
    image[offset + 22] = 0x01;
    return true;
}

}

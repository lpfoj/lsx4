// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstddef>
#include <cstdint>

namespace Lsx4::Ps5Desktop {



inline std::array<std::uint64_t,24> MakeGen5RetainedColorKey(
        std::uint64_t address, std::uint32_t tile, std::uint32_t width,
        std::uint32_t height, std::uint32_t bytes, std::uint32_t format,
        std::size_t guest_size, std::size_t linear_size,
        std::uint32_t layout, std::uint32_t number, std::uint32_t order) {
    return {address,tile,width,height,bytes,format,guest_size,linear_size,
        layout,number,order,1u,1u,1u};
}
}

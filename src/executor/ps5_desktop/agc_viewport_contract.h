// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>

namespace Lsx4::Ps5Desktop {
struct AgcViewportRegisters {
    std::array<std::uint32_t, 6> scale_offset{};
    std::uint32_t transform_control{};
    std::uint32_t clip_control{};
    bool complete{};
};
struct AgcViewport {
    float x{}, y{}, width{}, height{}, min_depth{}, max_depth{};
};
template<class ReadRegister, class HasRegister>
AgcViewportRegisters ReadAgcViewportRegisters(ReadRegister read, HasRegister has) {
    AgcViewportRegisters result;
    result.complete = has(0x206u) && has(0x204u);
    for (std::uint32_t i = 0; i < 6; ++i) {
        result.complete &= has(0x10fu + i);
        result.scale_offset[i] = read(0x10fu + i);
    }
    result.transform_control = read(0x206u);
    result.clip_control = read(0x204u);
    return result;
}



inline bool ResolveAgcViewport(const AgcViewportRegisters& registers,
                              bool negative_height_available,
                              std::array<std::uint32_t, 2> max_dimensions,
                              std::array<float, 2> bounds,
                              AgcViewport& output) {


    if (!registers.complete || (registers.transform_control & 0x3fu) != 0x3fu ||
        (registers.clip_control & (1u << 16)) != 0u ||
        (registers.clip_control & (1u << 19)) == 0u) return false;
    std::array<float, 6> guest{};
    for (unsigned i = 0; i < guest.size(); ++i) {
        guest[i] = std::bit_cast<float>(registers.scale_offset[i]);
        if (!std::isfinite(guest[i])) return false;
    }
    const AgcViewport viewport{guest[1]-guest[0], guest[3]-guest[2],
        guest[0]*2.0f, guest[2]*2.0f, guest[5], guest[4]+guest[5]};
    for (float value : {viewport.x, viewport.y, viewport.width, viewport.height,
                        viewport.min_depth, viewport.max_depth})
        if (!std::isfinite(value)) return false;
    if (viewport.width <= 0.0f || viewport.width > float(max_dimensions[0]) ||
        viewport.height == 0.0f || std::abs(viewport.height) > float(max_dimensions[1]) ||
        (viewport.height < 0.0f && !negative_height_available) ||
        viewport.x < bounds[0] || viewport.x+viewport.width > bounds[1] ||
        viewport.y < bounds[0] || viewport.y > bounds[1] ||
        viewport.y+viewport.height < bounds[0] || viewport.y+viewport.height > bounds[1] ||
        viewport.min_depth < 0.0f || viewport.min_depth > 1.0f ||
        viewport.max_depth < 0.0f || viewport.max_depth > 1.0f) return false;
    output = viewport;
    return true;
}
}

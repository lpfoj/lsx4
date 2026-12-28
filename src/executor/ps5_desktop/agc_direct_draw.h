// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstdint>
#include <limits>
#include <span>

namespace Lsx4::Ps5Desktop {


inline constexpr std::uint32_t NativeAgcIndexBytes(std::uint32_t type) {
    return type == 0u ? 2u : type == 1u ? 4u : type == 2u ? 1u : 0u;
}
inline constexpr bool IsNativeAgcDirectDraw(std::uint32_t opcode) {
    return opcode == 0x27u || opcode == 0x2du || opcode == 0x35u;
}
struct NativeAgcDirectDraw {
    std::uint64_t index_base{};
    std::uint32_t index_offset{}, count{}, index_bytes{};
    bool indexed{};
    std::int32_t base_vertex{};
};
inline bool DecodeNativeAgcDirectDraw(std::span<const std::uint32_t> packet,
                                    std::uint64_t index_base,
                                    std::uint32_t index_capacity,
                                    std::uint32_t index_type,
                                    std::uint32_t vertex_offset,
                                    NativeAgcDirectDraw& out) {
    if (packet.empty() || (packet[0] & 0xc0000000u) != 0xc0000000u ||
        ((packet[0] >> 16u) & 0x3fffu) + 2u != packet.size() ||
        (packet[0] & 0xffu) != 0u) return false;
    const auto op = (packet[0] >> 8u) & 0xffu;
    NativeAgcDirectDraw draw;


    if (op == 0x2du) {
        if (packet.size() != 3u || (packet[2] & ~0x20u) != 2u ||
            (packet[1] != 0u && vertex_offset != 0u)) return false;
        draw.count = packet[1];
    } else {
        if (op != 0x27u && op != 0x35u) return false;
        const bool explicit_base = op == 0x27u;
        if (packet.size() != (explicit_base ? 6u : 5u) ||
            (packet.back() & ~0x20u) != 0u) return false;
        draw.indexed = true;
        draw.count = packet[explicit_base ? 4u : 3u];
        if (draw.count > packet[1]) return false;
        draw.index_bytes = NativeAgcIndexBytes(index_type);

        if (draw.index_bytes != 2u && draw.index_bytes != 4u) return false;
        if (explicit_base) {
            if (packet[3] > 0xffffu) return false;
            draw.index_base = packet[2] | (std::uint64_t(packet[3]) << 32u);
        } else {
            draw.index_base = index_base;
            draw.index_offset = packet[2];




            if (packet[1] == 0u && index_capacity != 0u &&
                (draw.index_offset > index_capacity ||
                 draw.count > index_capacity - draw.index_offset)) return false;
        }

        draw.base_vertex = static_cast<std::int32_t>(vertex_offset);
        if (draw.count != 0u && (draw.index_base == 0u ||
            draw.index_base % draw.index_bytes != 0u)) return false;
        const auto end = (std::uint64_t(draw.index_offset) + draw.count) * draw.index_bytes;
        if (end > std::numeric_limits<std::uint64_t>::max() - draw.index_base) return false;
    }
    out = draw;
    return true;
}
}

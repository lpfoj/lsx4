#pragma once

#include <cstdint>
#include <vector>

namespace Lsx4::Ps5Desktop {




inline constexpr std::uint32_t Gen5VertexWaveSize(std::uint32_t shader_stages) {
    return (shader_stages & 0x00400000u) != 0u ? 32u : 64u;
}

inline constexpr std::uint32_t Gen5PixelWaveSize(std::uint32_t input_control) {
    return (input_control & 0x00008000u) != 0u ? 32u : 64u;
}



inline bool CompleteGen5PushConstantRows(std::uint32_t& bytes,
                                         std::vector<std::uint32_t>& values) {
    if (bytes == 0u) return true;
    if ((bytes & 3u) != 0u || bytes > 128u || values.size() != bytes / 4u) return false;
    bytes = (bytes + 15u) & ~15u;
    values.resize(bytes / 4u, 0u);
    return true;
}

}

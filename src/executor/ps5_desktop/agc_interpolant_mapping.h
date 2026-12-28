// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstdint>
#include <limits>

namespace Lsx4::Ps5Desktop {




inline std::uint32_t AgcInterpolantValue(std::uint32_t source,
                                       const std::uint32_t* output, bool version2) {
    const bool found = output != nullptr;
    const auto mask = found ? *output : 0u;
    const auto mode = (source >> 20u) & 3u;
    auto flags = 0u;
    if (mode == 0u) {
        flags = (((source >> 24u) & 1u) | (found ? 0u : 1u)) << 5u;
    } else if (version2 && mode == 2u) {
        flags = ((source << 4u) & 0x03000000u) | 0x80000u;
        flags |= found ? ((~(mask & source) >> 16u) & 0x20u) : 0x20u;
        flags |= ((source >> 30u) & 3u) << 8u;
        flags |= ((source >> 30u) & 3u) << 21u;
    } else {
        flags = ((source << 4u) & 0x03000000u) | 0x80000u;
        if (found) {
            flags |= ((mask & source) >> 15u) & 0x20u;
            flags ^= 0x20u;
            flags |= (~(mask & source) >> 1u) & 0x100000u;
        } else {
            flags |= 0x100020u;
        }
        flags |= ((source >> 30u) & 3u) << 21u;
    }
    if (!(version2 && mode == 2u)) flags |= ((source >> 28u) & 3u) << 8u;
    if (found) {
        flags |= (mask >> 8u) & 0x1fu;
        if ((source & 0x01400000u) != 0) flags |= 0x400u;
    }
    return flags;
}

enum class AgcInterpolantResult { Success, Invalid, Unreadable };
using AgcInterpolantRegisters = std::array<std::array<std::uint32_t, 2>, 32>;

template<class Read>
AgcInterpolantResult ResolveAgcInterpolants(std::uint64_t geometry, std::uint64_t pixel,
                                          bool version2, Read&& read,
                                          AgcInterpolantRegisters& result) {
    const auto field = [&](std::uint64_t base, std::uint64_t offset, auto& value) {
        return base <= std::numeric_limits<std::uint64_t>::max() - offset &&
               read(base + offset, &value, sizeof(value));
    };
    AgcInterpolantRegisters next{};
    for (std::uint32_t i = 0; i < next.size(); ++i) next[i] = {0x191u + i, i};
    std::uint32_t input_count{};
    std::uint64_t input_pointer{};
    if (pixel != 0 && (!field(pixel, 0x50u, input_count) ||
                      !field(pixel, 0x30u, input_pointer)))
        return AgcInterpolantResult::Unreadable;
    if (input_count > 32u) return AgcInterpolantResult::Invalid;
    if (input_count != 0) {
        if (geometry == 0 || input_pointer == 0) return AgcInterpolantResult::Invalid;
        std::uint16_t output_count{};
        std::uint64_t output_pointer{};
        if (!field(geometry, 0x56u, output_count) ||
            !field(geometry, 0x38u, output_pointer)) return AgcInterpolantResult::Unreadable;
        if (output_count > 256u || (output_count != 0 && output_pointer == 0))
            return AgcInterpolantResult::Invalid;
        std::array<std::uint32_t, 32> inputs{};
        std::array<std::uint32_t, 256> outputs{};
        if (!read(input_pointer, inputs.data(), input_count * sizeof(inputs[0])) ||
            (output_count != 0 && !read(output_pointer, outputs.data(),
                                       output_count * sizeof(outputs[0]))))
            return AgcInterpolantResult::Unreadable;
        for (std::uint32_t i = 0; i < input_count; ++i) {
            const std::uint32_t* output = nullptr;
            for (std::uint32_t j = 0; j < output_count; ++j) {
                if ((outputs[j] & 0xffu) == (inputs[i] & 0xffu)) {
                    output = &outputs[j];
                    break;
                }
            }
            next[i][1] = AgcInterpolantValue(inputs[i], output, version2);
        }
    }
    result = next;
    return AgcInterpolantResult::Success;
}
}

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <bit>
#include <cstdint>

namespace Lsx4::Ps5Desktop {
struct AgcBlendContract {
    bool enabled{};
    std::uint32_t source_color{1}, destination_color{}, color_operation{};
    std::uint32_t source_alpha{1}, destination_alpha{}, alpha_operation{};
    bool dual_source{};
};
enum class AgcAlphaBlendSource : std::uint32_t { None, SourceAlpha, SourceAlphaOne, SourceAlphaZero };
inline constexpr std::uint8_t AgcColorExportMapping(std::uint32_t format,
    std::uint32_t number_type, std::uint32_t channel_order) {
    if (format == 12u && number_type == 7u) {
        if (channel_order == 1u) return 0xc6u;
        if (channel_order == 2u) return 0x1bu;
    }
    return 0xe4u;
}


inline bool ResolveAgcBlendMapping(AgcBlendContract& blend, std::uint8_t mapping,
                                  AgcAlphaBlendSource& alpha) {
    alpha = AgcAlphaBlendSource::None;
    if (!blend.enabled) return true;
    if (mapping != 0xe4u && (blend.source_color == 13u || blend.source_color == 14u ||
                            blend.destination_color == 13u || blend.destination_color == 14u)) return false;
    if ((mapping >> 6u) == 3u) return true;
    if (blend.source_color == 4u && blend.destination_color == 5u &&
        blend.destination_alpha == 5u && blend.color_operation == 0u && blend.alpha_operation == 0u &&
        (blend.source_alpha == 0u || blend.source_alpha == 1u)) {
        alpha = blend.source_alpha == 1u ? AgcAlphaBlendSource::SourceAlphaOne : AgcAlphaBlendSource::SourceAlphaZero;
        blend.source_color = 15u; blend.destination_color = 18u;
    } else {
        if (blend.source_alpha != blend.source_color || blend.destination_alpha != blend.destination_color ||
            blend.alpha_operation != blend.color_operation) return false;
        for (const auto factor : {blend.source_color, blend.destination_color}) {
            if ((factor >= 15u && factor <= 18u) || factor == 6u || factor == 7u || factor == 10u) return false;
            if (factor == 4u || factor == 5u) alpha = AgcAlphaBlendSource::SourceAlpha;
        }
        if (alpha == AgcAlphaBlendSource::None) return true;
        auto remap = [](std::uint32_t value) {return value == 4u ? 15u : value == 5u ? 16u : value;};
        blend.source_color = remap(blend.source_color);
        blend.destination_color = remap(blend.destination_color);
    }

    blend.source_alpha = blend.source_color; blend.destination_alpha = blend.destination_color;
    blend.alpha_operation = blend.color_operation; blend.dual_source = true;
    return true;
}
inline constexpr std::uint32_t MapAgcColorWriteMask(std::uint32_t logical_mask, std::uint8_t mapping) {
    std::uint32_t physical_mask{};
    for (std::uint32_t channel = 0; channel < 4u; ++channel)
        physical_mask |= ((logical_mask >> ((mapping >> (channel * 2u)) & 3u)) & 1u) << channel;
    return physical_mask;
}
inline constexpr bool AgcBlendFactorValid(std::uint32_t factor) {
    return factor <= 10 || (factor >= 13 && factor <= 20);
}
inline bool DecodeAgcBlend(std::uint32_t control, AgcBlendContract& output) {
    AgcBlendContract blend{};
    blend.enabled = (control & UINT32_C(0x40000000)) != 0;

    if (!blend.enabled) {output = blend; return true;}
    blend.source_color = control & 31;
    blend.destination_color = (control >> 8) & 31;
    blend.color_operation = (control >> 5) & 7;
    const bool separate_alpha = (control & UINT32_C(0x20000000)) != 0;
    blend.source_alpha = separate_alpha ? (control >> 16) & 31 : blend.source_color;
    blend.destination_alpha = separate_alpha ? (control >> 24) & 31 : blend.destination_color;
    blend.alpha_operation = separate_alpha ? (control >> 21) & 7 : blend.color_operation;
    if (blend.color_operation > 4 || blend.alpha_operation > 4) return false;


    auto normalize = [](std::uint32_t operation, std::uint32_t& source, std::uint32_t& destination) {
        if (operation == 2 || operation == 3) {source = 1; destination = 1;}
    };
    normalize(blend.color_operation, blend.source_color, blend.destination_color);
    normalize(blend.alpha_operation, blend.source_alpha, blend.destination_alpha);
    for (const auto factor : {blend.source_color, blend.destination_color, blend.source_alpha, blend.destination_alpha}) {
        if (!AgcBlendFactorValid(factor)) return false;
        blend.dual_source |= factor >= 15 && factor <= 18;
    }
    output = blend; return true;
}
template<class ReadRegister>
std::array<float, 4> ReadAgcBlendConstants(ReadRegister read) {


    return {std::bit_cast<float>(read(0x105u)), std::bit_cast<float>(read(0x106u)),
        std::bit_cast<float>(read(0x107u)), std::bit_cast<float>(read(0x108u))};
}
}

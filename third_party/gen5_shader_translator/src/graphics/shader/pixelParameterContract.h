#pragma once

#include <array>
#include <cstdint>
#include <span>

namespace Libs::Graphics {

// OFFSET[5] + FLAT_SHADE denotes F32 passthrough, not flat interpolation.
// Packed-F16 has separate flags and must not enter the raw vertex route.
inline bool PixelParameterIsCustom(uint32_t setting) {
    return (setting & 0x420u) == 0x420u && (setting & 0x03880000u) == 0u;
}
inline bool PixelParameterIsFlatSetting(uint32_t setting) {
    return (setting & 0x400u) != 0u && !PixelParameterIsCustom(setting);
}

// SPI_PS_INPUT_CNTL links a PS input to a VS parameter, not to its PS slot.
// Inputs with the same export and interpolation class must share a location.
// Derived from the upstream GPL-2.0 shader translator (see LICENSE-GPL-2.0.txt).
// This contract is used only by LSX4's isolated PS5 Gen5 translator.
inline uint32_t ResolvePixelParameterLocation(
    std::span<const uint32_t> settings, uint32_t input_count,
    std::span<const uint32_t> active_inputs, uint32_t input) {
    if (input_count > settings.size() || active_inputs.size() > 32u) return UINT32_MAX;
    const auto mapped = [&](uint32_t slot) {
        return slot < input_count ? settings[slot] & 0x1fu : slot;
    };
    std::array<bool, 32> used{};
    for (auto slot : active_inputs) {
        if (slot >= 32u || mapped(slot) >= 32u) return UINT32_MAX;
        used[mapped(slot)] = true;
    }
    std::array<uint32_t, 64> groups;
    groups.fill(UINT32_MAX);
    for (auto slot : active_inputs) {
        const auto source = mapped(slot);
        const auto flat = slot < input_count && PixelParameterIsFlatSetting(settings[slot]);
        const auto group = source * 2u + static_cast<uint32_t>(flat);
        auto& location = groups[group];
        if (location == UINT32_MAX) {
            location = source;
            if (groups[group ^ 1u] != UINT32_MAX) {
                location = 0u;
                while (location < used.size() && used[location]) ++location;
                if (location >= used.size()) return UINT32_MAX;
            }
            used[location] = true;
        }
        if (slot == input) return location;
    }
    return input < 32u ? mapped(input) : UINT32_MAX;
}

} // namespace Libs::Graphics

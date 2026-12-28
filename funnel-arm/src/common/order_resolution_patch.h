// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>

namespace MemoryPatcher {

// CUSA00785 01.00 port of illusion's 01.02 resolution patch. The 720p
// branch, NOT the neighbouring 1080p branch, is selected. Published addresses
// 84cef5/84cefd/84cf07 map to this image's 439cf5/439cfd/439d07 (RVA).
// The aspect store independently maps 84ce8c -> 439c8c and stays 2.4f.
// No frame-cap, QTE, aspect-ratio or game-state change.
inline constexpr std::size_t OrderResolutionOffset = 0x439cf3;
inline constexpr std::array<std::uint8_t, 69> OrderResolutionOriginal{
    0xa8,0x80,0x74,0x41,0xc7,0x85,0x84,0xfc,0xff,0xff,0x00,0x05,0x00,0x00,
    0xc7,0x85,0x88,0xfc,0xff,0xff,0xd0,0x02,0x00,0x00,0xc7,0x85,0xd0,0xfb,
    0xff,0xff,0x00,0x00,0x00,0x00,0xc7,0x85,0xd4,0xfb,0xff,0xff,0x00,0x00,
    0x00,0x00,0xc7,0x85,0xd8,0xfb,0xff,0xff,0x00,0x05,0x00,0x00,0xc7,0x85,
    0xdc,0xfb,0xff,0xff,0xd0,0x02,0x00,0x00,0xe9,0x84,0x00,0x00,0x00};
inline constexpr std::size_t OrderAspectOffset = 0x439c86;
inline constexpr std::array<std::uint8_t, 10> OrderAspectOriginal{
    0xc7,0x85,0x18,0xfc,0xff,0xff,0x9a,0x99,0x19,0x40};

inline std::optional<std::array<std::uint8_t, 69>> PrepareOrderResolutionPatch(
    std::string_view title, std::string_view app_version, std::string_view content_version,
    std::span<const std::uint8_t> image, unsigned width, unsigned height) {
    if (title != "CUSA00785" || app_version != "01.00" || content_version != "01.00" ||
        !((width == 1280 && height == 720) || (width == 1600 && height == 900))) {
        return std::nullopt;
    }
    const auto matches = [&](std::size_t offset, const auto& bytes) {
        return offset <= image.size() && bytes.size() <= image.size() - offset &&
               std::equal(bytes.begin(), bytes.end(), image.begin() + offset);
    };
    auto patched = OrderResolutionOriginal;
    patched[2] = 0x75; // JE -> JNE; displacement and original branch target unchanged.
    for (unsigned i = 0; i < 4; ++i) {
        patched[10 + i] = static_cast<std::uint8_t>(width >> (8 * i));
        patched[20 + i] = static_cast<std::uint8_t>(height >> (8 * i));
    }
    // Validate whole instructions before the single write; allow only the exact
    // same already-applied variant, never a mixed/other resolution or nearby code.
    if (!matches(OrderAspectOffset, OrderAspectOriginal) ||
        !(matches(OrderResolutionOffset, OrderResolutionOriginal) ||
          matches(OrderResolutionOffset, patched))) {
        return std::nullopt;
    }
    return patched;
}

} // namespace MemoryPatcher

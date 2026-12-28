// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstdint>
#include <cstring>
#include <span>
#include <string>
#include <vector>

namespace Lsx4::Ps5Desktop {






struct AstroRenderPresetResult {
    bool applied{};
    std::string detail;
};

inline AstroRenderPresetResult ApplyAstroRenderPreset(std::span<std::uint8_t> image,
        std::uint32_t width, std::uint32_t height) {
    AstroRenderPresetResult result;
    if (width < 320u || height < 180u || width > 1920u || height > 1080u || (width & 7u) || (height & 7u)) {
        result.detail = "invalid-size";
        return result;
    }
    const auto le32 = [](std::uint32_t v) {
        return std::array<std::uint8_t, 4>{std::uint8_t(v), std::uint8_t(v >> 8), std::uint8_t(v >> 16), std::uint8_t(v >> 24)};
    };
    const auto find_all = [&](std::span<const std::uint8_t> pattern) {
        std::vector<std::size_t> hits;
        if (pattern.empty() || image.size() < pattern.size()) return hits;
        const auto* begin = image.data();
        const auto* end = image.data() + image.size() - pattern.size() + 1u;
        for (const auto* p = begin; p < end;) {
            p = static_cast<const std::uint8_t*>(std::memchr(p, pattern[0], std::size_t(end - p)));
            if (!p) break;
            if (std::memcmp(p, pattern.data(), pattern.size()) == 0) hits.push_back(std::size_t(p - begin));
            ++p;
        }
        return hits;
    };


    static constexpr std::array<std::uint8_t, 20> width_table{
        0x80, 0x07, 0, 0, 0x80, 0x09, 0, 0, 0x80, 0x09, 0, 0, 0x00, 0x0d, 0, 0, 0x00, 0x0f, 0, 0};
    static constexpr std::array<std::uint8_t, 20> height_table{
        0x38, 0x04, 0, 0, 0x58, 0x05, 0, 0, 0x58, 0x05, 0, 0, 0x50, 0x07, 0, 0, 0x70, 0x08, 0, 0};

    static constexpr std::array<std::uint8_t, 20> float_table{
        0x00, 0x00, 0xf0, 0x44, 0x00, 0x00, 0x18, 0x45, 0x00, 0x00, 0x18, 0x45,
        0x00, 0x00, 0x50, 0x45, 0x00, 0x00, 0x70, 0x45};

    static constexpr std::array<std::uint8_t, 10> post_width{0xbb, 0x80, 0x09, 0x00, 0x00, 0xb9, 0x70, 0x08, 0x00, 0x00};

    static constexpr std::array<std::uint8_t, 6> post_height{0x41, 0xbc, 0x58, 0x05, 0x00, 0x00};



    static constexpr std::array<std::array<std::uint32_t, 2>, 4> levels{{
        {1920u, 1080u}, {2432u, 1368u}, {3328u, 1872u}, {3840u, 2160u}}};
    struct Edit { std::size_t at; std::array<std::uint8_t, 8> bytes; std::size_t length; };
    std::vector<Edit> edits;
    const auto w = le32(width), h = le32(height);
    std::array<std::uint8_t, 8> wh{};
    std::memcpy(wh.data(), w.data(), 4); std::memcpy(wh.data() + 4, h.data(), 4);
    std::size_t level0_stores{}, stores_total{}, packed_total{};
    for (std::size_t level = 0; level < levels.size(); ++level) {
        const auto lw = le32(levels[level][0]), lh = le32(levels[level][1]);

        std::array<std::uint8_t, 12> store{0xc7, 0x07, lw[0], lw[1], lw[2], lw[3], 0xc7, 0x06, lh[0], lh[1], lh[2], lh[3]};
        for (const auto at : find_all(store)) {
            Edit e{at + 2u, {}, 4u}; std::memcpy(e.bytes.data(), w.data(), 4); edits.push_back(e);
            Edit f{at + 8u, {}, 4u}; std::memcpy(f.bytes.data(), h.data(), 4); edits.push_back(f);
            ++stores_total; if (level == 0u) ++level0_stores;
        }

        for (std::uint8_t rex : {std::uint8_t(0x48), std::uint8_t(0x49)})
            for (std::uint8_t op = 0xb8; op <= 0xbf; ++op) {
                std::array<std::uint8_t, 10> packed{rex, op, lw[0], lw[1], lw[2], lw[3], lh[0], lh[1], lh[2], lh[3]};
                for (const auto at : find_all(packed)) { edits.push_back({at + 2u, wh, 8u}); ++packed_total; }
            }
    }
    const auto widths = find_all(width_table);
    const auto heights = find_all(height_table);
    const auto floats = find_all(float_table);
    const auto post_w = find_all(post_width);
    std::size_t post_h = SIZE_MAX;
    if (post_w.size() == 1u) {
        const auto start = post_w[0];
        const auto limit = std::min(image.size(), start + 0x40u);
        for (auto i = start; i + post_height.size() <= limit; ++i)
            if (std::memcmp(image.data() + i, post_height.data(), post_height.size()) == 0) { post_h = i; break; }
    }
    result.detail = "stores=" + std::to_string(stores_total) + "(l0=" + std::to_string(level0_stores) + ") packed=" +
        std::to_string(packed_total) + " widths=" + std::to_string(widths.size()) +
        " heights=" + std::to_string(heights.size()) + " floats=" + std::to_string(floats.size()) +
        " post=" + std::to_string(post_w.size()) + (post_h != SIZE_MAX ? "+h" : "-h");
    if (level0_stores != 3u || widths.size() != 1u || heights.size() != 1u || floats.size() != 2u ||
            post_w.size() != 1u || post_h == SIZE_MAX) return result;

    float fw = float(width);
    std::array<std::uint8_t, 4> f{};
    std::memcpy(f.data(), &fw, 4);

    const std::uint32_t post_width_value = ((width * 1300u / 1000u) + 15u) & ~15u;
    const std::uint32_t post_height_value = ((height * 1300u / 1000u) + 15u) & ~15u;
    const auto pw = le32(post_width_value), ph = le32(post_height_value);
    for (const auto& e : edits) std::memcpy(image.data() + e.at, e.bytes.data(), e.length);
    for (std::size_t i = 0; i < 5u; ++i) {
        std::memcpy(image.data() + widths[0] + i * 4u, w.data(), 4);
        std::memcpy(image.data() + heights[0] + i * 4u, h.data(), 4);
        for (const auto at : floats) std::memcpy(image.data() + at + i * 4u, f.data(), 4);
    }
    std::memcpy(image.data() + post_w[0] + 1u, pw.data(), 4);
    std::memcpy(image.data() + post_h + 2u, ph.data(), 4);
    result.applied = true;
    result.detail += " render=" + std::to_string(width) + "x" + std::to_string(height) +
        " post=" + std::to_string(post_width_value) + "x" + std::to_string(post_height_value);
    return result;
}




inline AstroRenderPresetResult ApplyAstroNoRtPreset(std::span<std::uint8_t> image) {
    AstroRenderPresetResult result;

    static constexpr std::array<std::uint8_t, 15> flag_load{
        0x48, 0x89, 0x45, 0xd0, 0x0f, 0xb6, 0x82, 0x80, 0x07, 0x00, 0x00, 0x88, 0x87, 0xe4, 0x05};
    static constexpr std::array<std::uint8_t, 7> flag_zero{0xb8, 0x00, 0x00, 0x00, 0x00, 0x90, 0x90};

    static constexpr std::array<std::uint8_t, 12> setup_branch{
        0xff, 0x45, 0x84, 0xf6, 0x0f, 0x84, 0xed, 0x08, 0x00, 0x00, 0x45, 0x31};
    static constexpr std::array<std::uint8_t, 6> setup_skip{0xe9, 0xee, 0x08, 0x00, 0x00, 0x90};
    const auto find_one = [&](std::span<const std::uint8_t> pattern, std::size_t& at) {
        std::size_t count{};
        const auto* begin = image.data();
        const auto* end = image.data() + (image.size() >= pattern.size() ? image.size() - pattern.size() + 1u : 0u);
        for (const auto* q = begin; q < end;) {
            q = static_cast<const std::uint8_t*>(std::memchr(q, pattern[0], std::size_t(end - q)));
            if (!q) break;
            if (std::memcmp(q, pattern.data(), pattern.size()) == 0) { at = std::size_t(q - begin); ++count; }
            ++q;
        }
        return count;
    };
    std::size_t load_at{}, branch_at{};
    const auto loads = find_one(flag_load, load_at);
    const auto branches = find_one(setup_branch, branch_at);
    result.detail = "flag=" + std::to_string(loads) + " branch=" + std::to_string(branches);
    if (loads != 1u || branches != 1u) return result;
    std::memcpy(image.data() + load_at + 4u, flag_zero.data(), flag_zero.size());
    std::memcpy(image.data() + branch_at + 4u, setup_skip.data(), setup_skip.size());
    result.applied = true;
    return result;
}
}

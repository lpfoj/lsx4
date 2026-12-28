// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <charconv>
#include <cstdint>
#include <string_view>
#include <utility>

namespace VideoCore {

// A narrow observer selector, not a rendering override. Parse a bounded list
// once per armed frame. Invalid/empty requests select nothing, never broaden
// into the default geometry capture. Each requested fragment/occurrence is
// sampled once. An optional @N selects the Nth matching draw in this frame,
// not all earlier draws. Missing @ means the original first-occurrence route.
struct TargetedFrameProbeSelection {
    std::array<std::uint64_t, 4> fragments{};
    std::array<std::uint32_t, 4> occurrences{}, seen{};
    std::size_t count{};

    bool Parse(std::string_view text) noexcept {
        *this = {};
        if (text.empty() || text.size() > 128) return false;
        TargetedFrameProbeSelection parsed;
        const auto separator = [](char c) {
            return c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == ',';
        };
        while (!text.empty()) {
            while (!text.empty() && separator(text.front())) text.remove_prefix(1);
            if (text.empty()) break;
            const auto end = text.find_first_of(" \t\r\n,");
            auto token = text.substr(0, end);
            text.remove_prefix(token.size());
            std::uint32_t occurrence = 1;
            const auto suffix = token.find('@');
            if (suffix != std::string_view::npos) {
                const auto number = token.substr(suffix + 1);
                const auto parsed_number = std::from_chars(
                    number.data(), number.data() + number.size(), occurrence, 10);
                if (number.empty() || parsed_number.ec != std::errc{} ||
                    parsed_number.ptr != number.data() + number.size() ||
                    occurrence == 0 || occurrence > 4096) return false;
                token = token.substr(0, suffix);
            }
            if (token.starts_with("0x") || token.starts_with("0X")) token.remove_prefix(2);
            std::uint64_t value{};
            const auto result = std::from_chars(token.data(), token.data() + token.size(), value, 16);
            if (token.empty() || result.ec != std::errc{} ||
                result.ptr != token.data() + token.size() || value == 0 ||
                parsed.count == parsed.fragments.size()) return false;
            for (std::size_t i = 0; i < parsed.count; ++i) {
                if (parsed.fragments[i] == value && parsed.occurrences[i] == occurrence)
                    return false;
            }
            parsed.fragments[parsed.count] = value;
            parsed.occurrences[parsed.count++] = occurrence;
        }
        if (!parsed.count) return false;
        *this = parsed;
        return true;
    }

    bool Select(std::uint64_t fragment) noexcept {
        bool selected = false;
        for (std::size_t i = 0; i < count; ++i) {
            if (fragments[i] == fragment && seen[i] < occurrences[i]) {
                ++seen[i]; // saturates; repeated draws cannot wrap/rearm a request
                selected |= seen[i] == occurrences[i];
            }
        }
        return selected;
    }
};

// Explicitly armed captures may inspect several stages without restarting the
// game. Preserve the eight-image per-frame cap AND a process lifetime cap. A
// replayed/old epoch must not replenish either budget.
struct FrameProbeBinaryBudget {
    std::uint64_t epoch{};
    std::uint32_t frame_count{}, total_count{};

    bool Claim(std::uint64_t next_epoch) noexcept {
        if (!next_epoch || next_epoch < epoch || total_count >= 32) return false;
        if (next_epoch != epoch) { epoch = next_epoch; frame_count = 0; }
        if (frame_count >= 8) return false;
        ++frame_count;
        ++total_count;
        return true;
    }
};

// Causal diagnostic, not a rendering workaround. Separate render-scope ending,
// submission and completion from an image readback. Never copy or replace data.
// Only one selected boundary per armed frame and eight per process are allowed.
enum class FrameProbeBoundaryMode { Invalid, Baseline, RenderEnd, SubmitOnly, Complete };

inline FrameProbeBoundaryMode ParseFrameProbeBoundaryMode(std::string_view text) noexcept {
    if (text.empty() || text.size() > 32) return FrameProbeBoundaryMode::Invalid;
    while (!text.empty() && (text.back() == '\n' || text.back() == '\r')) text.remove_suffix(1);
    if (text == "baseline") return FrameProbeBoundaryMode::Baseline;
    if (text == "render-end") return FrameProbeBoundaryMode::RenderEnd;
    if (text == "submit-only") return FrameProbeBoundaryMode::SubmitOnly;
    if (text == "complete") return FrameProbeBoundaryMode::Complete;
    return FrameProbeBoundaryMode::Invalid;
}

struct FrameProbeBoundaryBudget {
    std::uint64_t epoch{};
    std::uint32_t total_count{};

    bool Claim(std::uint64_t next_epoch, FrameProbeBoundaryMode mode) noexcept {
        if (mode == FrameProbeBoundaryMode::Invalid || !next_epoch ||
            next_epoch <= epoch || total_count >= 8) return false;
        epoch = next_epoch;
        ++total_count;
        return true;
    }
};

// Descriptor slots beyond the current MRT mask can retain an earlier draw's
// image ID. Observers must follow the live mask, just like BeginRendering does.
constexpr bool ProbeColorAttachmentActive(std::uint32_t index, std::uint32_t mrt_mask,
                                           bool bound) noexcept {
    return bound && index < 32 && (mrt_mask & (std::uint32_t{1} << index)) != 0;
}

// Observation policy only: at most eight distinct full-screen composition
// passes after scene geometry, reset for each explicitly armed frame.
struct CompositionProbeSelection {
    bool saw_geometry{};
    std::array<std::pair<std::uint64_t, std::uint64_t>, 8> passes{};
    std::size_t count{};

    bool Select(std::uint64_t attachment, std::uint64_t fragment,
                std::uint32_t colors, bool scene_scale, bool has_depth,
                std::uint32_t elements, bool indirect) {
        saw_geometry |= has_depth && (indirect || elements >= 64);
        if (!saw_geometry || !attachment || !fragment || colors != 1 ||
            !scene_scale || has_depth || indirect || elements != 3 || count == passes.size()) {
            return false;
        }
        const std::pair key{attachment, fragment};
        for (std::size_t i = 0; i < count; ++i) {
            if (passes[i] == key) {
                return false;
            }
        }
        passes[count++] = key;
        return true;
    }
};

// Guest sample count need not match promoted render-target storage. Buffer
// copies cannot resolve MSAA: skip it without changing the game's backing.
constexpr bool CanCopyProbeImageToBuffer(std::uint32_t guest_samples,
                                        std::uint32_t backing_samples) noexcept {
    return guest_samples == 1 && backing_samples == 1;
}

// BC formats have one 8/16-byte block per 4x4 texels, not per texel.
// Tight packing includes the partial edge block. Bound before multiplying so
// malformed UINT32 dimensions cannot wrap into a small allocation.
constexpr std::uint64_t BlockProbeByteSize(std::uint32_t width, std::uint32_t height,
                                          std::uint32_t bits) noexcept {
    if (!width || !height || (bits != 64 && bits != 128)) {
        return 0;
    }
    constexpr std::uint64_t Limit = 16ull * 1024 * 1024;
    const auto columns = (std::uint64_t{width} + 3) / 4;
    const auto rows = (std::uint64_t{height} + 3) / 4;
    const auto block_bytes = bits / 8;
    if (columns > (Limit / block_bytes) / rows) {
        return 0;
    }
    return columns * rows * block_bytes;
}

} // namespace VideoCore

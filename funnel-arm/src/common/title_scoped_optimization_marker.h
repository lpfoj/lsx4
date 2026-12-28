// SPDX-FileCopyrightText: Copyright 2026 LSX4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <array>
#include <cstdio>
#include <string_view>

#include "common/memory_patcher.h"

#if defined(__ANDROID__)
#include <unistd.h>
#endif

namespace Common {

// Performance experiment markers used to be process-global files.  That made
// an accepted Bloodborne A/B silently change every other title launched with
// the same application data.  Resolve opt-ins from a title namespace instead:
//
//   files/lsx4-home/title-markers/<TITLE_ID>/<marker>
//
// The global preserve/diagnostic markers intentionally remain separate.  This
// helper is only for run-enable optimization opt-ins whose correctness and
// performance acceptance belong to one game profile.
struct TitleOptimizationPresetEntry {
    std::string_view title;
    std::string_view marker;
};

// Accepted per-title presets. Each entry was measured on its title with the
// walking route and temporal screenshots; other titles are unaffected. A file
// named <marker>.disable in the same title-markers directory opts out of one
// preset entry without rebuilding, and an explicit <marker> file still enables
// anything not listed here.
inline constexpr std::array<TitleOptimizationPresetEntry, 14> TitleOptimizationPresets{{
    {"CUSA00556", "run-enable-natural-boundary-submit-ab"},
    {"CUSA00556", "run-enable-resource-pool-refreshed-tick-ab"},
    {"CUSA00556", "run-enable-program-clean-scratch-recycle-ab"},
    {"CUSA00556", "run-enable-exact-noncanonical-shader-identity"},
    {"CUSA00556", "run-enable-fex-architectural-tsc"},
    {"CUSA00556", "run-diagnostic-bounded-upload"},
    {"CUSA00556", "run-diagnostic-exact-dirty-upload"},
    {"CUSA00556", "run-enable-deferred-query-dump-ab"},
    {"CUSA00556", "run-enable-gpu-gds-dma-ab"},
    {"CUSA00556", "run-enable-vo-busy-label-no-wait-ab"},
    {"CUSA00556", "run-enable-retirement-spin-wait-ab"},
    {"CUSA00556", "run-enable-retirement-demand-poll-ab"},
    {"CUSA00556", "run-enable-mapped-retired-readback-ab"},
    {"CUSA00556", "run-enable-small-dma-copy-no-drain-ab"},
}};

inline bool TitleScopedOptimizationMarkerEnabled(
    const std::string_view title, const std::string_view marker) noexcept {
#if defined(__ANDROID__)
    const auto safe_component = [](const std::string_view value) {
        if (value.empty()) {
            return false;
        }
        for (const char ch : value) {
            const bool ascii_alnum =
                (ch >= '0' && ch <= '9') || (ch >= 'A' && ch <= 'Z') ||
                (ch >= 'a' && ch <= 'z');
            if (!ascii_alnum && ch != '-' && ch != '_') {
                return false;
            }
        }
        return true;
    };
    if (!safe_component(title) || !safe_component(marker)) {
        return false;
    }

    std::array<char, 512> path{};
    const int length = std::snprintf(
        path.data(), path.size(),
        "/data/data/app.lsx4.android/files/lsx4-home/title-markers/%.*s/%.*s",
        static_cast<int>(title.size()), title.data(),
        static_cast<int>(marker.size()), marker.data());
    if (length <= 0 || static_cast<size_t>(length) >= path.size()) {
        return false;
    }
    if (::access(path.data(), F_OK) == 0) {
        return true;
    }
    for (const auto& entry : TitleOptimizationPresets) {
        if (entry.title == title && entry.marker == marker) {
            std::array<char, 520> disable_path{};
            const int disable_length = std::snprintf(disable_path.data(), disable_path.size(),
                                                     "%s.disable", path.data());
            return disable_length > 0 &&
                   static_cast<size_t>(disable_length) < disable_path.size() &&
                   ::access(disable_path.data(), F_OK) != 0;
        }
    }
    return false;
#else
    (void)title;
    (void)marker;
    return false;
#endif
}

inline bool TitleScopedOptimizationMarkerEnabled(
    const std::string_view marker) noexcept {
    return TitleScopedOptimizationMarkerEnabled(
        MemoryPatcher::g_game_serial, marker);
}

} // namespace Common

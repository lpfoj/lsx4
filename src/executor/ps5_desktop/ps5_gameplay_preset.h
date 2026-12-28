// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <array>
#include <string_view>

namespace Lsx4::Ps5Desktop {





inline constexpr auto SonsGameplayPresetSwitches = std::to_array<std::string_view>({
    "diag-ps5-apr-local-read-scoped",
    "diag-ps5-async-submission-completion-scoped",
    "diag-ps5-attachment-snapshots",
    "diag-ps5-canonical-image-update-scoped",
    "diag-ps5-claude-copy-lookup-scoped",
    "diag-ps5-claude-hot-path-scoped",
    "diag-ps5-claude-output-relief-scoped",
    "diag-ps5-claude-queued-boundary-scoped",
    "diag-ps5-claude-release-keeps-run-scoped",
    "diag-ps5-claude-resident-model-scoped",
    "diag-ps5-claude-sync-keeps-run-scoped",
    "diag-ps5-claude-wait-keeps-run-scoped",
    "diag-ps5-claude-writedata-keeps-run-scoped",
    "diag-ps5-command-worker-scoped",
    "diag-ps5-compatible-descriptor-pools-scoped",
    "diag-ps5-completion-recycling-scoped",
    "diag-ps5-compute-gpu-detile",
    "diag-ps5-cpu-read-residency-scoped",
    "diag-ps5-deferred-colors-scoped",
    "diag-ps5-deferred-draw-retirement-scoped",
    "diag-ps5-direct-clock-hle-scoped",
    "diag-ps5-direct-thread-hle-scoped",
    "diag-ps5-draw-resource-recycling-scoped",
    "diag-ps5-early-deferred-submit-scoped",
    "diag-ps5-exact-inherited-handoff-scoped",
    "diag-ps5-fex-pure-rax-scoped",
    "diag-ps5-fingerprint-pipeline-scoped",
    "diag-ps5-frame-buffer-recycler-scoped",
    "diag-ps5-frame-queue-budget-scoped",
    "diag-ps5-fresh-gpu-input-scoped",
    "diag-ps5-full-gen5-graphics",
    "diag-ps5-gpu-copy-lease-scoped",
    "diag-ps5-gpu-detile",
    "diag-ps5-gpu-input-zero-source-scoped",
    "diag-ps5-graphics-cpu-linear-upload-scoped",
    "diag-ps5-graphics-pipeline-bundle-scoped",
    "diag-ps5-graphics-sampled-residency-scoped",
    "diag-ps5-graphics-sampled-shared-pins-scoped",
    "diag-ps5-handheld-display-scoped",
    "diag-ps5-immutable-geometry-scoped",
    "diag-ps5-immutable-page-watch-scoped",
    "diag-ps5-index-snapshot",
    "diag-ps5-joint-publication-scoped",
    "diag-ps5-native-texture-scan-off-scoped",
    "diag-ps5-pipeline-event-ordering-scoped",
    "diag-ps5-pipeline-event-retirement-scoped",
    "diag-ps5-protected-images128-scoped",
    "diag-ps5-protected-output-scoped",
    "diag-ps5-published-attachment-copy-scoped",
    "diag-ps5-queued-color-input-copy-scoped",
    "diag-ps5-queued-depth-binding-scoped",
    "diag-ps5-queued-depth-clear-scoped",
    "diag-ps5-queued-depth-sampled-scoped",
    "diag-ps5-queued-output-flow-scoped",
    "diag-ps5-r8-microtile-scoped",
    "diag-ps5-readonly-allocation-recycler-scoped",
    "diag-ps5-readonly-depth-attachment-scoped",
    "diag-ps5-readonly-depth-tile-pass-scoped",
    "diag-ps5-reference-allocation-capacity-scoped",
    "diag-ps5-reference-combat-flow-scoped",
    "diag-ps5-reference-memory-combination-scoped",
    "diag-ps5-resident-allocation-flow-scoped",
    "diag-ps5-resident-attachment-flow-scoped",
    "diag-ps5-resident-buffer-flow-scoped",
    "diag-ps5-resident-depth-feedback-scoped",
    "diag-ps5-resident-depth-planes-scoped",
    "diag-ps5-resident-scanout-scoped",
    "diag-ps5-retired-buffer-pool",
    "diag-ps5-retired-image-memory-scoped",
    "diag-ps5-robust-buffer-access-scoped",
    "diag-ps5-shader-compile-opt-scoped",
    "diag-ps5-sons-native-fullscreen-scoped",
    "diag-ps5-sparse-host-exposure-scoped",
    "diag-ps5-sparse-shader-lookup-scoped",
    "diag-ps5-submit-graphics-role",
    "diag-ps5-synchronous-input-watch-scoped",
    "diag-ps5-tile-pass-batch-scoped",
    "diag-ps5-vector-helper-residency-scoped",
    "diag-ps5-vertex-fetch-prefix",
    "diag-ps5-wide-draws-scoped",
});

static_assert([] {
    for (std::size_t i = 1; i < SonsGameplayPresetSwitches.size(); ++i)
        if (!(SonsGameplayPresetSwitches[i - 1] < SonsGameplayPresetSwitches[i])) return false;
    return true;
}(), "The gameplay preset must have unique sorted selectors");

constexpr bool HasBuiltinPs5GameplayPreset(std::string_view title) noexcept {


    return title == "PPSA28997";
}

constexpr bool BuiltinPs5GameplaySwitchEnabled(std::string_view title,
        std::string_view selector) noexcept {
    return HasBuiltinPs5GameplayPreset(title) &&
        std::binary_search(SonsGameplayPresetSwitches.begin(),
                           SonsGameplayPresetSwitches.end(), selector);
}
}

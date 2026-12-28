// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "executor/ps5_desktop/gen5_spirv_optimizer.h"

namespace Lsx4::Ps5Desktop {




inline bool SelectGen5ComputeSpirvCandidate(
    bool native_ps5_layout, bool enabled,
    std::span<const std::uint32_t> original,
    std::vector<std::uint32_t>& storage,
    std::span<const std::uint32_t>& effective, std::string& error) {
    effective = original;
    storage.clear();
    error.clear();
    if (!native_ps5_layout || !enabled) return false;
    if (!OptimizeGen5ComputeSpirvCandidate(original, storage, error)) {
        storage.clear();
        return false;
    }
    effective = storage;
    return true;
}
}

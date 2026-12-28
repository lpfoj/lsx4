// SPDX-FileCopyrightText: Copyright 2026 LSX4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstddef>
#include <cstdint>
#include <span>

namespace Common {

// Placement only: never changes worker admission, priority or reserved CPUs.
// Extending a homogeneous compute island cannot select a slower CPU, whereas
// extending across a heterogeneous island would defeat the preferred-core policy.
constexpr bool UseFullEqualComputeCluster(bool requested, unsigned scheduler_mode,
                                         std::size_t preferred,
                                         std::span<const std::uint64_t> scores) {
    if (!requested || scheduler_mode != 1 || preferred == 0 ||
        scores.size() <= preferred || scores.front() == 0) {
        return false;
    }
    for (const auto score : scores) {
        if (score != scores.front()) {
            return false;
        }
    }
    return true;
}

} // namespace Common

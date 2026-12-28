// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstdint>

namespace Lsx4::Ps5Desktop {




struct AgcDiagnosticTextureScanPolicy {
    bool selected{};
    bool full_native{};
    bool legacy_capture{};

    constexpr bool Omit() const {
        return selected && full_native && !legacy_capture;
    }
};



struct AgcDiagnosticTextureScanStatistics {
    std::uint64_t dcbs{};
    std::uint64_t selected_dcbs{};
    std::uint64_t capture_dcbs{};
    std::uint64_t eager_draws{};
    std::uint64_t omitted_draws{};
};

}

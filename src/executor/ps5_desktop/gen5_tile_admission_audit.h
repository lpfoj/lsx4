// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <cstddef>
#include <cstdint>
namespace Lsx4::Ps5Desktop {


struct Gen5TileAdmissionAudit {
    static constexpr std::uint64_t Limit = 8192;
    enum class Reason : unsigned { Admitted, Resident, Batch, Execute, ColorOwner,
        DepthOwner, Native, RasterCapture, Validation, Retirement, Key, Ignored };
    std::uint64_t total{}, admitted{}, no_resident{}, no_batch{}, no_execute{},
        no_color_owner{}, no_depth_owner{}, non_native{}, raster_capture{},
        validation{}, retirement{}, key{}, mismatch{};
    Reason Observe(bool selected, const std::array<bool, 10>& conditions, bool actual) noexcept {
        if (!selected || total == Limit) return Reason::Ignored;
        ++total;
        std::size_t first{};
        while (first < conditions.size() && conditions[first]) ++first;
        if (actual != (first == conditions.size())) ++mismatch;
        if (actual) { ++admitted; return Reason::Admitted; }
        const std::array<std::uint64_t*, 10> counters{&no_resident, &no_batch,
            &no_execute, &no_color_owner, &no_depth_owner, &non_native,
            &raster_capture, &validation, &retirement, &key};
        if (first == conditions.size()) return Reason::Ignored;
        ++*counters[first];
        return static_cast<Reason>(first + 1u);
    }
};
}
#endif

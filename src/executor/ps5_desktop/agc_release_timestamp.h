// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstdint>
#include <optional>

namespace Lsx4::Ps5Desktop {








template <class NanosecondClock>
std::optional<std::uint64_t> CaptureAgcReleaseTimestamp(
    bool native_queue, std::uint32_t data_selection, NanosecondClock&& clock) {
    if (!native_queue || data_selection != 3u) return std::nullopt;
    return clock() / UINT64_C(10);
}

}

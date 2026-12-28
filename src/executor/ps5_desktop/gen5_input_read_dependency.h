// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>

namespace Lsx4::Ps5Desktop {


enum class Gen5InputOrigin : std::uint8_t { Unknown, ImmutableHostUpload, QueuedGpuOutput };








constexpr bool Gen5InputNeedsDeviceReadBarrier(bool selected, bool pinned,
        Gen5InputOrigin origin) noexcept {
    return pinned && (!selected || origin != Gen5InputOrigin::ImmutableHostUpload);
}
}

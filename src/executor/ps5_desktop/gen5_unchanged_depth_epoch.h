// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstddef>
#include <cstdint>

namespace Lsx4::Ps5Desktop {




template<class Pending, class Device, class Tickets, class Validate>
bool Gen5CanRetainUnchangedDepthEpoch(const Pending& pending, Device device,
        std::uint64_t generation, const Tickets& tickets, Validate&& validate) {
    const auto& depth = pending.depth_image;
    if (!pending.active || pending.stale || !pending.depth ||
            pending.readonly_depth_input || !device || pending.device != device ||
            !pending.width || !pending.height || !pending.depth_aspect ||
            !depth.image || !depth.memory || !depth.view || !depth.allocation_bytes ||
            !generation || !depth.sampled_creation.admitted ||
            depth.sampled_creation.generation != generation ||
            pending.depth_publish[0] || pending.depth_publish[1]) return false;
    bool present{};
    for (unsigned plane = 0; plane < 3; ++plane) {
        const auto address = plane < 2 ? pending.depth_addresses[plane] : pending.htile_address;
        const auto bytes = plane < 2 ? pending.depth_guest_sizes[plane] : pending.htile_bytes;
        const auto& ticket = tickets[plane];
        if (!bytes) {
            if (ticket || address) return false;
            continue;
        }
        present = true;
        if (!address || address > UINT64_MAX - bytes || !ticket ||
                ticket.address != address || ticket.bytes != bytes || !validate(ticket)) return false;
    }
    return present;
}
}
#endif

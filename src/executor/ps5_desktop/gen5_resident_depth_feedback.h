// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstdint>
namespace Lsx4::Ps5Desktop {




template<class Attachment, class Bindings, class Match>
bool Gen5CanDeferResidentDepthFeedback(const Attachment& depth, const Bindings& bindings,
        std::uint32_t width, std::uint32_t height, Match&& match) {
    if (!depth.active || !width || !height) return false;
    bool found{};
    for (const auto& binding : bindings) {
        if (!binding.guest_address) continue;
        const bool plane = binding.guest_address == depth.depth_address ||
            binding.guest_address == depth.stencil_address;
        const bool metadata = depth.htile_address && binding.guest_address == depth.htile_address;
        if (!plane && !metadata) continue;
        if (metadata || binding.type != 9u || binding.depth != 1u || !binding.read ||
                binding.written || binding.atomic || binding.width != width || binding.height != height ||
                !match(binding)) return false;
        found = true;
    }
    return found;
}
}
#endif

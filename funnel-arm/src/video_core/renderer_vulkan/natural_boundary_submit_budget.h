// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstdint>

namespace Vulkan {

// An opt-in admission budget, not a guest completion policy. A caller may
// publish only before preparing the next work item, outside any render scope.
class NaturalBoundarySubmitBudget {
public:
    static constexpr std::uint32_t WorkItems = 128;

    bool Observe(std::uint64_t current_tick, bool rendering, bool pending) noexcept {
        if (current_tick != tick) {
            tick = current_tick;
            count = 0;
        }
        if (count < WorkItems) {
            ++count;
            return false;
        }
        // Keep a saturated budget pending until a natural boundary. Never
        // force tile-store/load changes merely because the budget was reached.
        return !rendering && pending;
    }

    void Published(std::uint64_t current_tick) noexcept {
        tick = current_tick;
        count = 1; // the new work item has not been prepared yet
    }

private:
    std::uint64_t tick{};
    std::uint32_t count{};
};

} // namespace Vulkan

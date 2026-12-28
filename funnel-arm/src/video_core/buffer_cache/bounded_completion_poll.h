// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <chrono>

namespace VideoCore {

// Policy only: completion must come from the caller's authoritative GPU oracle.
// Timeout/terminal state never synthesizes completion. The caller keeps its
// established fallback. Neither callbacks nor resource ownership move here.
template <typename Complete, typename Terminal, typename Refresh, typename Pause, typename Now>
bool PollCompletionBounded(Complete complete, Terminal terminal, Refresh refresh, Pause pause,
                           Now now, std::chrono::microseconds budget,
                           std::chrono::microseconds refresh_interval) {
    const auto start = now();
    const auto deadline = start + budget;
    auto next_refresh = start;
    while (!terminal()) {
        if (complete()) {
            return true;
        }
        const auto current = now();
        if (current >= deadline) {
            return false;
        }
        if (current >= next_refresh) {
            refresh();
            // A driver query may take longer than the interval; never compensate
            // with a burst of queries against an already expired schedule.
            next_refresh = now() + refresh_interval;
            if (terminal()) {
                return false;
            }
            if (complete()) {
                return true;
            }
        }
        pause();
    }
    return false;
}

} // namespace VideoCore

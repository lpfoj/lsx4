// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <chrono>
#include <cstddef>
#include <cstdint>

namespace Vulkan {
// Diagnostic accounting only. No timeline query, callback ownership or wait policy.
// Durations are host wall times, not GPU execution times or active CPU times.
struct RetirementPhaseDiagnostic {
    enum Phase : std::size_t { Idle, Refresh, Poll, Extract, Callbacks, Account, Count };
    struct Sample { std::uint64_t calls{}, nanoseconds{}, maximum_ns{}; };
    std::array<Sample, Count> samples{};
    std::uint64_t batches{}, callbacks{}, not_ready{};

    void Add(Phase phase, std::uint64_t ns) noexcept {
        auto& sample = samples[phase];
        ++sample.calls;
        sample.nanoseconds += ns;
        if (ns > sample.maximum_ns) sample.maximum_ns = ns;
    }
    struct Scope {
        RetirementPhaseDiagnostic* owner;
        Phase phase;
        std::chrono::steady_clock::time_point start;
        Scope(RetirementPhaseDiagnostic* owner_, Phase phase_) noexcept
            : owner{owner_}, phase{phase_},
              start{owner ? std::chrono::steady_clock::now()
                          : std::chrono::steady_clock::time_point{}} {}
        Scope(const Scope&) = delete;
        Scope& operator=(const Scope&) = delete;
        ~Scope() {
            if (owner) owner->Add(phase, static_cast<std::uint64_t>(
                std::chrono::duration_cast<std::chrono::nanoseconds>(
                    std::chrono::steady_clock::now() - start).count()));
        }
    };
};
} // namespace Vulkan

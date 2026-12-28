// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstddef>
#include <cstdint>

// Host-published constants page read by guest-inline time stubs (FEX route).
// Layout is part of the stub contract: offsets are baked into emitted x86 code.
namespace Libraries::Kernel::GuestTimePage {

inline constexpr std::uint32_t ReadyOffset = 0x00;
inline constexpr std::uint32_t InitialPtcOffset = 0x08;
inline constexpr std::uint32_t UsFactorOffset = 0x10;
inline constexpr std::uint32_t RealtimeOriginUsOffset = 0x18;
inline constexpr std::uint32_t RealtimeProcessOriginUsOffset = 0x20;
inline constexpr std::uint32_t TscShiftOffset = 0x28;
inline constexpr std::uint32_t TscFrequencyOffset = 0x30;

struct alignas(64) Page {
    std::uint64_t ready;
    std::uint64_t initial_ptc;
    std::uint64_t us_factor;
    std::uint64_t realtime_origin_us;
    std::uint64_t realtime_process_origin_us;
    std::uint64_t tsc_shift;
    std::uint64_t tsc_frequency;
};

static_assert(offsetof(Page, ready) == ReadyOffset);
static_assert(offsetof(Page, initial_ptc) == InitialPtcOffset);
static_assert(offsetof(Page, us_factor) == UsFactorOffset);
static_assert(offsetof(Page, realtime_origin_us) == RealtimeOriginUsOffset);
static_assert(offsetof(Page, realtime_process_origin_us) == RealtimeProcessOriginUsOffset);
static_assert(offsetof(Page, tsc_shift) == TscShiftOffset);
static_assert(offsetof(Page, tsc_frequency) == TscFrequencyOffset);

} // namespace Libraries::Kernel::GuestTimePage

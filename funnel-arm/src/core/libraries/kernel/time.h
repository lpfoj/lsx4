// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <cstddef>
#include <chrono>
#include <sys/types.h>
#include "common/types.h"

namespace Common {
class NativeClock;
}

namespace Core::Loader {
class SymbolsResolver;
}

namespace Libraries::Kernel {

struct OrbisKernelTimeval {
    s64 tv_sec;
    s64 tv_usec;
};

struct OrbisKernelTimezone {
    s32 tz_minuteswest;
    s32 tz_dsttime;
};

struct OrbisKernelTimespec {
    s64 tv_sec;
    s64 tv_nsec;

    std::chrono::system_clock::time_point TimePoint() const noexcept {
        using namespace std::chrono;
        const auto duration =
            duration_cast<system_clock::duration>(seconds{tv_sec} + nanoseconds{tv_nsec});
        return system_clock::time_point{duration};
    }
};

// A condition wait owns one deadline, including across unrelated wakeups.
// Guest monotonic timestamps and std::chrono::steady_clock need not share an
// epoch (for example on Windows), so translate through a sampled guest time.
class KernelWaitDeadline {
public:
    using SteadyClock = std::chrono::steady_clock;
    using SystemClock = std::chrono::system_clock;

    static KernelWaitDeadline Relative(u64 usec,
                                       SteadyClock::time_point now = SteadyClock::now()) {
        constexpr u64 max_ns = static_cast<u64>(std::chrono::nanoseconds::max().count());
        const auto delay = std::chrono::nanoseconds{
            static_cast<s64>(usec > max_ns / 1000 ? max_ns : usec * 1000)};
        return Steady(delay, now);
    }

    static KernelWaitDeadline Monotonic(
        const OrbisKernelTimespec& absolute, const OrbisKernelTimespec& guest_now,
        SteadyClock::time_point host_now = SteadyClock::now()) {
        if (absolute.tv_sec < guest_now.tv_sec ||
            (absolute.tv_sec == guest_now.tv_sec && absolute.tv_nsec <= guest_now.tv_nsec)) {
            return Steady(std::chrono::nanoseconds::zero(), host_now);
        }
        u64 seconds = static_cast<u64>(absolute.tv_sec) - static_cast<u64>(guest_now.tv_sec);
        s64 nanos = absolute.tv_nsec - guest_now.tv_nsec;
        if (nanos < 0) {
            --seconds;
            nanos += 1'000'000'000;
        }
        constexpr u64 max_ns = static_cast<u64>(std::chrono::nanoseconds::max().count());
        const u64 delay = seconds > (max_ns - static_cast<u64>(nanos)) / 1'000'000'000
                              ? max_ns
                              : seconds * 1'000'000'000 + static_cast<u64>(nanos);
        return Steady(std::chrono::nanoseconds{static_cast<s64>(delay)}, host_now);
    }

    static KernelWaitDeadline Realtime(const OrbisKernelTimespec& absolute) {
        KernelWaitDeadline result;
        result.kind = Kind::Realtime;
        using Duration = SystemClock::duration;
        const auto max_seconds =
            std::chrono::duration_cast<std::chrono::seconds>(Duration::max()).count();
        if (absolute.tv_sec > max_seconds) {
            result.realtime = SystemClock::time_point::max();
        } else {
            const auto whole =
                std::chrono::duration_cast<Duration>(std::chrono::seconds{absolute.tv_sec});
            const auto fraction =
                std::chrono::duration_cast<Duration>(std::chrono::nanoseconds{absolute.tv_nsec});
            result.realtime = SystemClock::time_point{
                whole > Duration::max() - fraction ? Duration::max() : whole + fraction};
        }
        return result;
    }

    template <typename Semaphore>
    bool Wait(Semaphore& semaphore) const {
        switch (kind) {
        case Kind::Realtime:
            return semaphore.try_acquire_until(realtime);
        case Kind::Steady:
            return semaphore.try_acquire_until(steady);
        case Kind::Infinite:
            semaphore.acquire();
            return true;
        }
        return false;
    }

private:
    enum class Kind { Infinite, Realtime, Steady };

    static KernelWaitDeadline Steady(std::chrono::nanoseconds delay,
                                     SteadyClock::time_point now) {
        KernelWaitDeadline result;
        result.kind = Kind::Steady;
        const auto duration = std::chrono::duration_cast<SteadyClock::duration>(delay);
        result.steady = now > SteadyClock::time_point::max() - duration
                            ? SteadyClock::time_point::max()
                            : now + duration;
        return result;
    }

    Kind kind{Kind::Infinite};
    SystemClock::time_point realtime{};
    SteadyClock::time_point steady{};
};

struct OrbisTimesec {
    time_t t;
    u32 west_sec;
    u32 dst_sec;
};

static_assert(sizeof(OrbisTimesec) == 16);
static_assert(offsetof(OrbisTimesec, t) == 0);
static_assert(offsetof(OrbisTimesec, west_sec) == 8);
static_assert(offsetof(OrbisTimesec, dst_sec) == 12);

constexpr int ORBIS_CLOCK_REALTIME = 0;
constexpr int ORBIS_CLOCK_VIRTUAL = 1;
constexpr int ORBIS_CLOCK_PROF = 2;
constexpr int ORBIS_CLOCK_MONOTONIC = 4;
constexpr int ORBIS_CLOCK_UPTIME = 5;
constexpr int ORBIS_CLOCK_UPTIME_PRECISE = 7;
constexpr int ORBIS_CLOCK_UPTIME_FAST = 8;
constexpr int ORBIS_CLOCK_REALTIME_PRECISE = 9;
constexpr int ORBIS_CLOCK_REALTIME_FAST = 10;
constexpr int ORBIS_CLOCK_MONOTONIC_PRECISE = 11;
constexpr int ORBIS_CLOCK_MONOTONIC_FAST = 12;
constexpr int ORBIS_CLOCK_SECOND = 13;
constexpr int ORBIS_CLOCK_THREAD_CPUTIME_ID = 14;
constexpr int ORBIS_CLOCK_PROCTIME = 15;
constexpr int ORBIS_CLOCK_EXT_NETWORK = 16;
constexpr int ORBIS_CLOCK_EXT_DEBUG_NETWORK = 17;
constexpr int ORBIS_CLOCK_EXT_AD_NETWORK = 18;
constexpr int ORBIS_CLOCK_EXT_RAW_NETWORK = 19;

namespace Dev {
u64& GetInitialPtc();

Common::NativeClock* GetClock();

// Guest-inline time stubs: host-published constants page (0 when unavailable).
// RefreshGuestTimePage re-derives every field from the current clock and CPU
// tuning policy and publishes `ready` only when the guest rdtsc scale is the
// identity scale used by the host time HLE.
u64 GetGuestTimePageAddress();
bool RefreshGuestTimePage();
bool ArchitecturalTscEnabled();

// Classify a resolved HLE native function pointer for guest-inline time stubs.
// 0=none, 1=gettimeofday, 2=process-time, 3=process-time-counter, 4=read-tsc,
// 5=tsc-frequency, 6=process-counter-frequency. Pointer-based, independent of the symbol name
// the linker happens to pass to the stub emitter.
int GuestInlineTimeKindForNative(u64 native_function);
}

u64 PS4_SYSV_ABI sceKernelGetTscFrequency();
u64 PS4_SYSV_ABI sceKernelGetProcessTime();
u64 PS4_SYSV_ABI sceKernelGetProcessTimeCounter();
u64 PS4_SYSV_ABI sceKernelGetProcessTimeCounterFrequency();
u64 PS4_SYSV_ABI sceKernelReadTsc();
s32 PS4_SYSV_ABI sceKernelClockGettime(u32 clock_id, OrbisKernelTimespec* tp);
s32 PS4_SYSV_ABI sceKernelGettimezone(OrbisKernelTimezone* tz);
s32 PS4_SYSV_ABI sceKernelConvertLocaltimeToUtc(time_t param_1, int64_t param_2, time_t* seconds,
                                                OrbisTimesec* st, s32* dst_seconds);

s32 PS4_SYSV_ABI sceKernelConvertUtcToLocaltime(time_t time, time_t* local_time, OrbisTimesec* st,
                                                u64* dst_sec);
s32 PS4_SYSV_ABI sceKernelUsleep(u32 microseconds);
s32 PS4_SYSV_ABI posix_clock_settime(s32 clock_id, OrbisKernelTimespec* tp);
s32 PS4_SYSV_ABI posix_settimeofday(OrbisKernelTimeval* _tv, OrbisKernelTimezone* _tz);
s32 PS4_SYSV_ABI sceKernelSettimeofday(OrbisKernelTimeval* _tv, OrbisKernelTimezone* _tz);

void RegisterTime(Core::Loader::SymbolsResolver* sym);

}

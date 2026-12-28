// SPDX-FileCopyrightText: Copyright 2024-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include <ctime>
#include <cstdlib>
#include <limits>
#include <mutex>
#include <thread>
#ifdef __ANDROID__
#include <android/log.h>
#include <atomic>
#endif

#include "common/assert.h"
#include "common/cpu_tuning_policy.h"
#include "common/title_scoped_optimization_marker.h"
#include "common/native_clock.h"
#include "common/thread.h"
#include "core/libraries/kernel/kernel.h"
#include "core/libraries/kernel/orbis_error.h"
#include "core/libraries/kernel/posix_error.h"
#include "core/libraries/kernel/threads/pthread.h"
#include "core/libraries/kernel/time.h"
#include "core/libraries/kernel/guest_time_page.h"
#include "common/rdtsc.h"
#include "common/uint128.h"
#include <cstring>
#include <sys/mman.h>
#include "core/libraries/libs.h"

#ifdef _WIN64
#include <windows.h>
#include "common/ntapi.h"
#else
#ifdef __APPLE__
#include <date/tz.h>
#endif
#include <ctime>
#include <sys/resource.h>
#include <sys/time.h>
#include <unistd.h>
#endif

#ifdef __ANDROID__
extern "C" void executor_live_mono_run_pending_signal_safe_point() __attribute__((weak));
extern "C" int executor_lsx4_android_fex_signal_api_active() __attribute__((weak));
extern "C" int executor_live_get_current_hle_call_site(std::uint64_t* guest_return,
                                                       std::uint64_t* return_off,
                                                       std::uint64_t* arg0, char* symbol,
                                                       std::size_t symbol_size, char* module,
                                                       std::size_t module_size)
    __attribute__((weak));
#endif

namespace Libraries::Kernel {

static u64 initial_ptc;
static std::unique_ptr<Common::NativeClock> clock;
static std::mutex clock_mutex;
#ifdef __ANDROID__
static std::once_flag realtime_origin_once;
static u64 realtime_origin_us;
static u64 realtime_process_origin_us;
static bool realtime_origin_valid;

struct AndroidLocalTimeInfo {
    s32 utc_offset_seconds;
    s32 daylight_seconds;
};

// Android's gettimeofday(2) timezone argument is obsolete and commonly reports UTC even when the
// framework timezone is not UTC. Resolve the offset for the supplied instant from bionic's timezone
// database instead. Keeping the total UTC offset and DST adjustment separate matches the two fields
// returned by the PS4 conversion APIs.
static bool ResolveAndroidUtcToLocal(const time_t utc_time, AndroidLocalTimeInfo* info) {
    std::tm local{};
    if (info == nullptr || ::localtime_r(&utc_time, &local) == nullptr) {
        return false;
    }

    const auto utc_offset = static_cast<s64>(local.tm_gmtoff);
    s64 daylight = 0;
    if (local.tm_isdst > 0) {
        std::tm standard = local;
        standard.tm_isdst = 0;
        const time_t standard_utc = ::mktime(&standard);
        const auto candidate = static_cast<s64>(standard_utc) - static_cast<s64>(utc_time);
        if (candidate > 0 && candidate <= 24 * 60 * 60) {
            daylight = candidate;
        }
    }

    if (utc_offset < std::numeric_limits<s32>::min() ||
        utc_offset > std::numeric_limits<s32>::max() ||
        daylight > std::numeric_limits<s32>::max()) {
        return false;
    }
    info->utc_offset_seconds = static_cast<s32>(utc_offset);
    info->daylight_seconds = static_cast<s32>(daylight);
    return true;
}

static bool ResolveAndroidLocalToUtc(const time_t local_time, const s64 is_dst_hint,
                                     time_t* utc_time, AndroidLocalTimeInfo* info) {
    if (utc_time == nullptr || info == nullptr) {
        return false;
    }

    // The input is a PS4 "wall-clock seconds" value. Decode its fields as UTC first, then ask
    // bionic to interpret those fields in the device timezone. This also lets mktime resolve DST
    // gaps/overlaps using the guest-provided tm_isdst hint.
    std::tm local{};
    if (::gmtime_r(&local_time, &local) == nullptr) {
        return false;
    }
    local.tm_isdst = is_dst_hint < 0 ? -1 : (is_dst_hint > 0 ? 1 : 0);
    const time_t resolved_utc = ::mktime(&local);
    if (!ResolveAndroidUtcToLocal(resolved_utc, info)) {
        return false;
    }
    *utc_time = resolved_utc;
    return true;
}
#endif

#ifdef __ANDROID__
static bool ShouldTraceLiveSleep() {
    static const bool enabled =
        std::getenv("EXECUTOR_TRACE_LIVE_WIDE") != nullptr ||
        std::getenv("EXECUTOR_TRACE_LIVE_SYNC") != nullptr ||
        std::getenv("EXECUTOR_LIGHT_ORACLE") != nullptr;
    if (!enabled) {
        return false;
    }
    if (!g_curthread) {
        return false;
    }
    const auto& name = g_curthread->name;
    return name.find("Game:Main") != std::string::npos ||
           name.find("UnityPreload") != std::string::npos ||
           name.find("mono") != std::string::npos ||
           name.find("Mono") != std::string::npos ||
           name.find("UnityGfxDeviceWorker") != std::string::npos ||
           name.find("UnityWorker") != std::string::npos ||
           name.find("Submit Done Thread") != std::string::npos;
}

static void TraceLiveSleep(const char* op, const OrbisKernelTimespec* rqtp, s32 ret) {
    if (!ShouldTraceLiveSleep()) {
        return;
    }
    static std::atomic_int budget{2048};
    if (budget.fetch_sub(1, std::memory_order_relaxed) <= 0) {
        return;
    }
    const long long sec = rqtp ? static_cast<long long>(rqtp->tv_sec) : -1;
    const long long nsec = rqtp ? static_cast<long long>(rqtp->tv_nsec) : -1;
    __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                        "[EXECUTOR_LIVE_SLEEP] op=%s thread=%s sec=%lld nsec=%lld ret=%d",
                        op, g_curthread ? g_curthread->name.c_str() : "<no-gcurthread>", sec,
                        nsec, ret);
}
#endif

static void EnsureClockInitialized() {
    if (clock) {
        return;
    }

    std::lock_guard lock{clock_mutex};
    if (!clock) {
        clock = std::make_unique<Common::NativeClock>();
        initial_ptc = clock->GetUptime();
    }
}

#ifdef __ANDROID__
static u64 GetRelaxedProcessTime() {
    EnsureClockInitialized();
    return Common::ScaleGuestDuration(clock->GetTimeUSRelaxed(initial_ptc),
                                      Common::GetCpuTuningPolicy());
}

static void EnsureRealtimeOriginInitialized() {
    std::call_once(realtime_origin_once, [] {
        timeval origin{};
        if (::gettimeofday(&origin, nullptr) == 0) {
            realtime_origin_us =
                static_cast<u64>(origin.tv_sec) * 1'000'000 +
                static_cast<u64>(origin.tv_usec);
            realtime_process_origin_us = GetRelaxedProcessTime();
            realtime_origin_valid = true;
        }
    });
}

// Guest-inline time stubs (FEX route): the guest `rdtsc` is CNTVCT_EL0 shifted
// left by the FEX TSC scale (SmallTSCScale: doubled until >= 1 GHz) and, when
// the guest clock is not the identity 100 % / cycle-skip-off policy, further
// scaled by FEX itself.  The stub reproduces the host formula only for the
// identity policy; otherwise `ready` stays 0 and the stub falls back to the
// ordinary thunk path.
static GuestTimePage::Page* g_guest_time_page;
static std::mutex g_guest_time_page_mutex;
static std::atomic<u32> g_guest_time_page_logs{0};
static std::atomic<bool> g_architectural_tsc{false};

static u32 ComputeFexTscShift() {
#if defined(__aarch64__)
    u64 frequency = 0;
    asm volatile("mrs %0, cntfrq_el0" : "=r"(frequency));
    u32 shift = 0;
    while (frequency != 0 && frequency < 1'000'000'000ULL && shift < 16) {
        frequency <<= 1;
        ++shift;
    }
    return shift;
#else
    return 0;
#endif
}

static GuestTimePage::Page* EnsureGuestTimePage() {
    if (g_guest_time_page != nullptr) {
        return g_guest_time_page;
    }
    void* mapping = mmap(nullptr, 4096, PROT_READ | PROT_WRITE,
                         MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (mapping == MAP_FAILED) {
        return nullptr;
    }
    std::memset(mapping, 0, 4096);
    g_guest_time_page = static_cast<GuestTimePage::Page*>(mapping);
    return g_guest_time_page;
}

namespace Dev {
bool ArchitecturalTscEnabled() {
#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
    return g_architectural_tsc.load(std::memory_order_relaxed);
#else
    return false;
#endif
}

bool RefreshGuestTimePage() {
    EnsureClockInitialized();
    std::lock_guard lock{g_guest_time_page_mutex};
    auto* page = EnsureGuestTimePage();
    if (page == nullptr) {
        return false;
    }
    EnsureRealtimeOriginInitialized();
    const auto policy = Common::GetCpuTuningPolicy();
    const bool identity_scale = policy.force_real_clock_sync != 0 ||
                                (policy.guest_clock_percent == 100 &&
                                 Common::CpuCycleSkipDivisor(policy) == 0);
    const u32 tsc_shift = ComputeFexTscShift();
#if !defined(LSX4_PS5_DESKTOP_PATH)
    // Opt-in is deliberately title-scoped until cross-title acceptance. No
    // marker lookup is performed by the hot HLE counter functions.
    g_architectural_tsc.store(Common::TitleScopedOptimizationMarkerEnabled(
        "run-enable-fex-architectural-tsc"), std::memory_order_relaxed);
#endif
    page->ready = 0;
    std::atomic_thread_fence(std::memory_order_release);
    page->initial_ptc = initial_ptc;
    page->us_factor = clock->GetUsFactor();
    page->realtime_origin_us = realtime_origin_us;
    page->realtime_process_origin_us = realtime_process_origin_us;
    page->tsc_shift = tsc_shift;
    page->tsc_frequency = clock->GetTscFrequency();
    std::atomic_thread_fence(std::memory_order_release);
    const bool ready = identity_scale && realtime_origin_valid;
    page->ready = ready ? 1 : 0;
    std::atomic_thread_fence(std::memory_order_release);
    if (g_guest_time_page_logs.fetch_add(1, std::memory_order_relaxed) < 4) {
        // Self-check: reproduce the guest arithmetic on the host and compare
        // with the host HLE result; both read the relaxed counter.
        const u64 raw = Common::RelaxedRDTSC();
        const u64 guest_us = Common::MultiplyHigh(raw - page->initial_ptc, page->us_factor);
        const u64 guest_rt = page->realtime_origin_us + guest_us -
                             page->realtime_process_origin_us;
        const u64 host_us = GetRelaxedProcessTime();
        const u64 host_rt = realtime_origin_us + host_us - realtime_process_origin_us;
        __android_log_print(
            ANDROID_LOG_INFO, "LSX4Native",
            "[EXECUTOR_GUEST_INLINE_TIME] page=0x%llx ready=%d identity=%d "
            "clock=%u cycleSkip=%u forceReal=%u tscShift=%u tscFreq=%llu "
            "usFactor=0x%llx initialPtc=%llu selfcheckProcessDeltaUs=%lld "
            "selfcheckRealtimeDeltaUs=%lld",
            static_cast<unsigned long long>(reinterpret_cast<u64>(page)),
            ready ? 1 : 0, identity_scale ? 1 : 0, policy.guest_clock_percent,
            policy.cycle_skip, policy.force_real_clock_sync, tsc_shift,
            static_cast<unsigned long long>(page->tsc_frequency),
            static_cast<unsigned long long>(page->us_factor),
            static_cast<unsigned long long>(page->initial_ptc),
            static_cast<long long>(host_us) - static_cast<long long>(guest_us),
            static_cast<long long>(host_rt) - static_cast<long long>(guest_rt));
    }
    return ready;
}

u64 GetGuestTimePageAddress() {
    RefreshGuestTimePage();
    return reinterpret_cast<u64>(g_guest_time_page);
}

} // namespace Dev
#endif

u64 PS4_SYSV_ABI sceKernelGetTscFrequency() {
    EnsureClockInitialized();
#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
    if (Dev::ArchitecturalTscEnabled() && executor_lsx4_android_fex_signal_api_active &&
        executor_lsx4_android_fex_signal_api_active()) {
        return clock->GetTscFrequency() << ComputeFexTscShift();
    }
#endif
    return clock->GetTscFrequency();
}

u64 PS4_SYSV_ABI sceKernelGetProcessTime() {
    EnsureClockInitialized();
    return Common::ScaleGuestDuration(clock->GetTimeUS(initial_ptc),
                                      Common::GetCpuTuningPolicy());
}

u64 PS4_SYSV_ABI sceKernelGetProcessTimeCounter() {
    EnsureClockInitialized();
    return Common::ScaleGuestDuration(clock->GetUptime() - initial_ptc,
                                      Common::GetCpuTuningPolicy());
}

u64 PS4_SYSV_ABI sceKernelGetProcessTimeCounterFrequency() {
    EnsureClockInitialized();
    return clock->GetTscFrequency();
}

u64 PS4_SYSV_ABI sceKernelReadTsc() {
    EnsureClockInitialized();
#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
    if (Dev::ArchitecturalTscEnabled() && executor_lsx4_android_fex_signal_api_active &&
        executor_lsx4_android_fex_signal_api_active()) {
        // FEX scales the absolute architectural counter, not an elapsed delta
        // added to a raw host origin. Match direct guest RDTSC in both domains.
        return Common::ScaleGuestDuration(clock->GetUptime() << ComputeFexTscShift(),
                                          Common::GetCpuTuningPolicy());
    }
#endif
    return initial_ptc +
           Common::ScaleGuestDuration(clock->GetUptime() - initial_ptc,
                                      Common::GetCpuTuningPolicy());
}

#ifdef __ANDROID__
static bool ShouldCapLongSleeps() {
    static const bool cap = [] {
        if (std::FILE* f = std::fopen(
                "/data/data/app.lsx4.android/files/lsx4-home/run-fast-sleep", "r")) {
            std::fclose(f);
            return true;
        }
        return false;
    }();
    return cap;
}
#endif

static s32 posix_nanosleep_impl(const OrbisKernelTimespec* rqtp, OrbisKernelTimespec* rmtp,
                                const bool interruptible) {
    if (!rqtp || rqtp->tv_sec < 0 || rqtp->tv_nsec < 0 || rqtp->tv_nsec >= 1'000'000'000) {
        SetPosixErrno(EINVAL);
        return -1;
    }
    auto duration = std::chrono::nanoseconds(rqtp->tv_sec * 1'000'000'000 + rqtp->tv_nsec);
#ifdef __ANDROID__
    const auto cpu_policy = Common::GetCpuTuningPolicy();
    const auto fast_timer_limit = std::chrono::microseconds(
        cpu_policy.hle_fast_timers >= 2
            ? 1000
            : (cpu_policy.function_replacements >= 2 ? 250 : 75));
    const bool fast_timer = cpu_policy.hle_fast_timers != 0 &&
                            cpu_policy.force_real_clock_sync == 0 &&
                            duration <= fast_timer_limit;
    const bool idle_skip = cpu_policy.idle_loop_skip != 0 &&
                           duration <= std::chrono::microseconds(
                               cpu_policy.idle_loop_skip >= 2 ? 250 : 25);
    if (fast_timer || idle_skip) {
        const auto deadline = std::chrono::steady_clock::now() + duration;
        if (duration.count() == 0 || cpu_policy.hle_fast_timers >= 2 ||
            cpu_policy.idle_loop_skip >= 2) {
            std::this_thread::yield();
        } else {
            do {
                std::this_thread::yield();
            } while (std::chrono::steady_clock::now() < deadline);
        }
        if (cpu_policy.sync_on_idle_skip != 0) {
            std::atomic_thread_fence(std::memory_order_seq_cst);
        }
        if (rmtp != nullptr) {
            rmtp->tv_sec = 0;
            rmtp->tv_nsec = 0;
        }
        Common::NoteCpuTuningEvent(
            fast_timer ? Common::CpuTuningEvent::HleFastTimers
                       : Common::CpuTuningEvent::IdleYields);
        return 0;
    }
    Common::NoteCpuTuningEvent(Common::CpuTuningEvent::HleAccurateTimers);
#endif
#ifdef __ANDROID__
    if (ShouldCapLongSleeps() && duration >= std::chrono::seconds(1)) {
        duration = std::chrono::milliseconds(20);
    }
#endif
#ifdef __ANDROID__
    if (executor_live_mono_run_pending_signal_safe_point) {
        executor_live_mono_run_pending_signal_safe_point();
    }
    static std::atomic_bool s_gm_poll_trace{
        std::filesystem::exists(std::filesystem::path(
            "/data/data/app.lsx4.android/files/lsx4-home/run-gamemain-poll-trace"))};
    if (s_gm_poll_trace.load(std::memory_order_relaxed) &&
        executor_live_get_current_hle_call_site && g_curthread &&
        g_curthread->name.find("Game:Main") != std::string::npos &&
        duration < std::chrono::milliseconds(1)) {
        static std::atomic_int budget{4096};
        if (budget.fetch_sub(1, std::memory_order_relaxed) > 0) {
            std::uint64_t g_ret = 0, g_off = 0, g_arg0 = 0;
            char sym[128]{};
            char mod[128]{};
            const int rc = executor_live_get_current_hle_call_site(
                &g_ret, &g_off, &g_arg0, sym, sizeof(sym), mod, sizeof(mod));
            __android_log_print(
                ANDROID_LOG_WARN, "LSX4Native",
                "[EXECUTOR_GAMEMAIN_POLL] rc=%d guestRet=0x%llx off=0x%llx arg0=0x%llx "
                "module=%s symbol=%s napNs=%lld",
                rc, static_cast<unsigned long long>(g_ret),
                static_cast<unsigned long long>(g_off),
                static_cast<unsigned long long>(g_arg0), mod[0] ? mod : "<none>",
                sym[0] ? sym : "<none>", static_cast<long long>(duration.count()));
        }
    }
#endif
    std::chrono::nanoseconds remain;
    const auto uninterrupted = Common::AccurateSleep(duration, &remain, interruptible);
    if (rmtp) {
        rmtp->tv_sec = remain.count() / 1'000'000'000;
        rmtp->tv_nsec = remain.count() % 1'000'000'000;
    }
    if (!uninterrupted) {
        SetPosixErrno(EINTR);
        return -1;
    }
    return 0;
}

s32 PS4_SYSV_ABI posix_nanosleep(const OrbisKernelTimespec* rqtp, OrbisKernelTimespec* rmtp) {
    const s32 ret = posix_nanosleep_impl(rqtp, rmtp, true);
#ifdef __ANDROID__
    TraceLiveSleep("posix_nanosleep", rqtp, ret);
#endif
    return ret;
}

s32 PS4_SYSV_ABI sceKernelNanosleep(const OrbisKernelTimespec* rqtp, OrbisKernelTimespec* rmtp) {
    if (const auto ret = posix_nanosleep_impl(rqtp, rmtp, false); ret < 0) {
#ifdef __ANDROID__
        TraceLiveSleep("sceKernelNanosleep_fail", rqtp, ret);
#endif
        return ErrnoToSceKernelError(*__Error());
    }
#ifdef __ANDROID__
    TraceLiveSleep("sceKernelNanosleep", rqtp, ORBIS_OK);
#endif
    return ORBIS_OK;
}

s32 PS4_SYSV_ABI posix_usleep(u32 microseconds) {
    const OrbisKernelTimespec ts = {
        .tv_sec = microseconds / 1'000'000,
        .tv_nsec = (microseconds % 1'000'000) * 1'000,
    };
    return posix_nanosleep(&ts, nullptr);
}

s32 PS4_SYSV_ABI sceKernelUsleep(u32 microseconds) {
    const OrbisKernelTimespec ts = {
        .tv_sec = microseconds / 1'000'000,
        .tv_nsec = (microseconds % 1'000'000) * 1'000,
    };
    return sceKernelNanosleep(&ts, nullptr);
}

u32 PS4_SYSV_ABI posix_sleep(u32 seconds) {
    const OrbisKernelTimespec ts = {
        .tv_sec = seconds,
        .tv_nsec = 0,
    };
    OrbisKernelTimespec rm;
    if (const auto ret = posix_nanosleep(&ts, &rm); ret < 0) {
        return *__Error() == POSIX_EINTR ? rm.tv_sec + (rm.tv_nsec == 0 ? 0 : 1) : seconds;
    }
    return 0;
}

s32 PS4_SYSV_ABI sceKernelSleep(u32 seconds) {
    return sceKernelUsleep(seconds * 1'000'000);
}

s32 PS4_SYSV_ABI posix_clock_gettime(u32 clock_id, OrbisKernelTimespec* ts) {
    if (ts == nullptr) {
        SetPosixErrno(EFAULT);
        return -1;
    }

    if (clock_id == ORBIS_CLOCK_PROCTIME) {
        const auto us = sceKernelGetProcessTime();
        ts->tv_sec = static_cast<s64>(us / 1'000'000);
        ts->tv_nsec = static_cast<s64>((us % 1'000'000) * 1000);
        return 0;
    }
    if (clock_id == ORBIS_CLOCK_EXT_NETWORK || clock_id == ORBIS_CLOCK_EXT_DEBUG_NETWORK ||
        clock_id == ORBIS_CLOCK_EXT_AD_NETWORK || clock_id == ORBIS_CLOCK_EXT_RAW_NETWORK) {
        LOG_ERROR(Lib_Kernel, "Unsupported clock type {}, using CLOCK_MONOTONIC", clock_id);
        clock_id = ORBIS_CLOCK_MONOTONIC;
    }

#ifdef _WIN32
    static const auto FileTimeTo100Ns = [](FILETIME& ft) { return *reinterpret_cast<u64*>(&ft); };
    switch (clock_id) {
    case ORBIS_CLOCK_REALTIME:
    case ORBIS_CLOCK_REALTIME_PRECISE: {
        FILETIME ft;
        GetSystemTimePreciseAsFileTime(&ft);
        static constexpr u64 DeltaEpochIn100ns = 116444736000000000ULL;
        const u64 ns = FileTimeTo100Ns(ft) - DeltaEpochIn100ns;
        ts->tv_sec = ns / 10'000'000;
        ts->tv_nsec = (ns % 10'000'000) * 100;
        return 0;
    }
    case ORBIS_CLOCK_SECOND:
    case ORBIS_CLOCK_REALTIME_FAST: {
        FILETIME ft;
        GetSystemTimeAsFileTime(&ft);
        static constexpr u64 DeltaEpochIn100ns = 116444736000000000ULL;
        const u64 ns = FileTimeTo100Ns(ft) - DeltaEpochIn100ns;
        ts->tv_sec = ns / 10'000'000;
        ts->tv_nsec = (ns % 10'000'000) * 100;
        return 0;
    }
    case ORBIS_CLOCK_UPTIME:
    case ORBIS_CLOCK_UPTIME_PRECISE:
    case ORBIS_CLOCK_MONOTONIC:
    case ORBIS_CLOCK_MONOTONIC_PRECISE:
    case ORBIS_CLOCK_UPTIME_FAST:
    case ORBIS_CLOCK_MONOTONIC_FAST: {
        static LARGE_INTEGER pf = [] {
            LARGE_INTEGER res{};
            QueryPerformanceFrequency(&res);
            return res;
        }();

        LARGE_INTEGER pc{};
        if (!QueryPerformanceCounter(&pc)) {
            SetPosixErrno(EFAULT);
            return -1;
        }
        ts->tv_sec = pc.QuadPart / pf.QuadPart;
        ts->tv_nsec = ((pc.QuadPart % pf.QuadPart) * 1000'000'000) / pf.QuadPart;
        return 0;
    }
    case ORBIS_CLOCK_THREAD_CPUTIME_ID: {
        FILETIME ct, et, kt, ut;
        if (!GetThreadTimes(GetCurrentThread(), &ct, &et, &kt, &ut)) {
            SetPosixErrno(EFAULT);
            return -1;
        }
        const u64 ns = FileTimeTo100Ns(ut) + FileTimeTo100Ns(kt);
        ts->tv_sec = ns / 10'000'000;
        ts->tv_nsec = (ns % 10'000'000) * 100;
        return 0;
    }
    case ORBIS_CLOCK_VIRTUAL: {
        FILETIME ct, et, kt, ut;
        if (!GetProcessTimes(GetCurrentProcess(), &ct, &et, &kt, &ut)) {
            SetPosixErrno(EFAULT);
            return -1;
        }
        const u64 ns = FileTimeTo100Ns(ut);
        ts->tv_sec = ns / 10'000'000;
        ts->tv_nsec = (ns % 10'000'000) * 100;
        return 0;
    }
    case ORBIS_CLOCK_PROF: {
        FILETIME ct, et, kt, ut;
        if (!GetProcessTimes(GetCurrentProcess(), &ct, &et, &kt, &ut)) {
            SetPosixErrno(EFAULT);
            return -1;
        }
        const u64 ns = FileTimeTo100Ns(kt);
        ts->tv_sec = ns / 10'000'000;
        ts->tv_nsec = (ns % 10'000'000) * 100;
        return 0;
    }
    default:
        SetPosixErrno(EFAULT);
        return -1;
    }
#else
    clockid_t pclock_id;
    switch (clock_id) {
    case ORBIS_CLOCK_REALTIME:
    case ORBIS_CLOCK_REALTIME_PRECISE:
        pclock_id = CLOCK_REALTIME;
        break;
    case ORBIS_CLOCK_SECOND:
    case ORBIS_CLOCK_REALTIME_FAST:
#ifdef CLOCK_REALTIME_COARSE
        pclock_id = CLOCK_REALTIME_COARSE;
#else
        pclock_id = CLOCK_REALTIME;
#endif
        break;
    case ORBIS_CLOCK_UPTIME:
    case ORBIS_CLOCK_UPTIME_PRECISE:
    case ORBIS_CLOCK_MONOTONIC:
    case ORBIS_CLOCK_MONOTONIC_PRECISE:
        pclock_id = CLOCK_MONOTONIC;
        break;
    case ORBIS_CLOCK_UPTIME_FAST:
    case ORBIS_CLOCK_MONOTONIC_FAST:
#ifdef CLOCK_MONOTONIC_COARSE
        pclock_id = CLOCK_MONOTONIC_COARSE;
#else
        pclock_id = CLOCK_MONOTONIC;
#endif
        break;
    case ORBIS_CLOCK_THREAD_CPUTIME_ID:
        pclock_id = CLOCK_THREAD_CPUTIME_ID;
        break;
    case ORBIS_CLOCK_VIRTUAL: {
        rusage ru;
        const auto res = getrusage(RUSAGE_SELF, &ru);
        if (res < 0) {
            SetPosixErrno(EFAULT);
            return -1;
        }
        ts->tv_sec = ru.ru_utime.tv_sec;
        ts->tv_nsec = ru.ru_utime.tv_usec * 1000;
        return 0;
    }
    case ORBIS_CLOCK_PROF: {
        rusage ru;
        const auto res = getrusage(RUSAGE_SELF, &ru);
        if (res < 0) {
            SetPosixErrno(EFAULT);
            return -1;
        }
        ts->tv_sec = ru.ru_stime.tv_sec;
        ts->tv_nsec = ru.ru_stime.tv_usec * 1000;
        return 0;
    }
    default:
        SetPosixErrno(EFAULT);
        return -1;
    }

    timespec t{};
    const auto result = clock_gettime(pclock_id, &t);
    ts->tv_sec = t.tv_sec;
    ts->tv_nsec = t.tv_nsec;
    if (result < 0) {
        SetPosixErrno(errno);
        return -1;
    }
    return 0;
#endif
}

s32 PS4_SYSV_ABI sceKernelClockGettime(const u32 clock_id, OrbisKernelTimespec* ts) {
    if (const auto ret = posix_clock_gettime(clock_id, ts); ret < 0) {
        return ErrnoToSceKernelError(*__Error());
    }
    return ORBIS_OK;
}

s32 PS4_SYSV_ABI posix_clock_getres(u32 clock_id, OrbisKernelTimespec* res) {
    if (res == nullptr) {
        SetPosixErrno(EFAULT);
        return -1;
    }

    if (clock_id == ORBIS_CLOCK_EXT_NETWORK || clock_id == ORBIS_CLOCK_EXT_DEBUG_NETWORK ||
        clock_id == ORBIS_CLOCK_EXT_AD_NETWORK || clock_id == ORBIS_CLOCK_EXT_RAW_NETWORK) {
        LOG_ERROR(Lib_Kernel, "Unsupported clock type {}, using CLOCK_MONOTONIC", clock_id);
        clock_id = ORBIS_CLOCK_MONOTONIC;
    }

#ifdef _WIN32
    switch (clock_id) {
    case ORBIS_CLOCK_SECOND:
    case ORBIS_CLOCK_REALTIME_FAST: {
        DWORD timeAdjustment;
        DWORD timeIncrement;
        BOOL isTimeAdjustmentDisabled;
        if (!GetSystemTimeAdjustment(&timeAdjustment, &timeIncrement, &isTimeAdjustmentDisabled)) {
            SetPosixErrno(EFAULT);
            return -1;
        }
        res->tv_sec = 0;
        res->tv_nsec = timeIncrement * 100;
        return 0;
    }
    case ORBIS_CLOCK_REALTIME:
    case ORBIS_CLOCK_REALTIME_PRECISE:
    case ORBIS_CLOCK_UPTIME:
    case ORBIS_CLOCK_UPTIME_PRECISE:
    case ORBIS_CLOCK_MONOTONIC:
    case ORBIS_CLOCK_MONOTONIC_PRECISE:
    case ORBIS_CLOCK_UPTIME_FAST:
    case ORBIS_CLOCK_MONOTONIC_FAST: {
        LARGE_INTEGER pf;
        if (!QueryPerformanceFrequency(&pf)) {
            SetPosixErrno(EFAULT);
            return -1;
        }
        res->tv_sec = 0;
        res->tv_nsec =
            std::max(static_cast<s32>((1000000000 + (pf.QuadPart >> 1)) / pf.QuadPart), 1);
        return 0;
    }
    default:
        UNREACHABLE();
    }
#else
    clockid_t pclock_id;
    switch (clock_id) {
    case ORBIS_CLOCK_REALTIME:
    case ORBIS_CLOCK_REALTIME_PRECISE:
        pclock_id = CLOCK_REALTIME;
        break;
    case ORBIS_CLOCK_SECOND:
    case ORBIS_CLOCK_REALTIME_FAST:
#ifdef CLOCK_REALTIME_COARSE
        pclock_id = CLOCK_REALTIME_COARSE;
#else
        pclock_id = CLOCK_REALTIME;
#endif
        break;
    case ORBIS_CLOCK_UPTIME:
    case ORBIS_CLOCK_UPTIME_PRECISE:
    case ORBIS_CLOCK_MONOTONIC:
    case ORBIS_CLOCK_MONOTONIC_PRECISE:
        pclock_id = CLOCK_MONOTONIC;
        break;
    case ORBIS_CLOCK_UPTIME_FAST:
    case ORBIS_CLOCK_MONOTONIC_FAST:
#ifdef CLOCK_MONOTONIC_COARSE
        pclock_id = CLOCK_MONOTONIC_COARSE;
#else
        pclock_id = CLOCK_MONOTONIC;
#endif
        break;
    default:
        UNREACHABLE();
    }

    timespec t{};
    const auto result = clock_getres(pclock_id, &t);
    res->tv_sec = t.tv_sec;
    res->tv_nsec = t.tv_nsec;
    if (result < 0) {
        SetPosixErrno(errno);
        return -1;
    }
    return 0;
#endif
}

s32 PS4_SYSV_ABI sceKernelClockGetres(const u32 clock_id, OrbisKernelTimespec* res) {
    if (const auto ret = posix_clock_getres(clock_id, res); ret < 0) {
        return ErrnoToSceKernelError(*__Error());
    }
    return ORBIS_OK;
}

s32 PS4_SYSV_ABI posix_gettimeofday(OrbisKernelTimeval* tp, OrbisKernelTimezone* tz) {
#ifdef _WIN64
    if (tp) {
        FILETIME filetime;
        GetSystemTimePreciseAsFileTime(&filetime);

        constexpr u64 UNIX_TIME_START = 0x295E9648864000;
        constexpr u64 TICKS_PER_SECOND = 1000000;

        u64 ticks = filetime.dwHighDateTime;
        ticks <<= 32;
        ticks |= filetime.dwLowDateTime;
        ticks /= 10;
        ticks -= UNIX_TIME_START;

        tp->tv_sec = ticks / TICKS_PER_SECOND;
        tp->tv_usec = ticks % TICKS_PER_SECOND;
    }
    if (tz) {
        static int tzflag = 0;
        if (!tzflag) {
            _tzset();
            tzflag++;
        }
        tz->tz_minuteswest = _timezone / 60;
        tz->tz_dsttime = _daylight;
    }
    return 0;
#else
#ifdef __ANDROID__
    if (tp && !tz) {
        EnsureRealtimeOriginInitialized();
        if (realtime_origin_valid) {
            const u64 current_process_us = GetRelaxedProcessTime();
            const u64 current_realtime_us =
                realtime_origin_us + current_process_us - realtime_process_origin_us;
            tp->tv_sec = static_cast<s64>(current_realtime_us / 1'000'000);
            tp->tv_usec = static_cast<s64>(current_realtime_us % 1'000'000);
            return 0;
        }
    }
    if (tz) {
        timeval tv{};
        const auto ret = ::gettimeofday(&tv, nullptr);
        if (ret < 0) {
            SetPosixErrno(errno);
            return -1;
        }
        if (tp) {
            tp->tv_sec = tv.tv_sec;
            tp->tv_usec = tv.tv_usec;
        }
        AndroidLocalTimeInfo info{};
        if (!ResolveAndroidUtcToLocal(tv.tv_sec, &info)) {
            SetPosixErrno(EINVAL);
            return -1;
        }
        const auto standard_offset = info.utc_offset_seconds - info.daylight_seconds;
        tz->tz_minuteswest = -standard_offset / 60;
        tz->tz_dsttime = info.daylight_seconds / 60;
        return 0;
    }
#endif
    timeval tv;
    const auto ret = gettimeofday(&tv, nullptr);
    if (tp) {
        tp->tv_sec = tv.tv_sec;
        tp->tv_usec = tv.tv_usec;
    }
    if (ret < 0) {
        SetPosixErrno(errno);
        return -1;
    }
    return 0;
#endif
}

s32 PS4_SYSV_ABI sceKernelGettimeofday(OrbisKernelTimeval* tp) {
    if (const auto ret = posix_gettimeofday(tp, nullptr); ret < 0) {
        return ErrnoToSceKernelError(*__Error());
    }
    return ORBIS_OK;
}

s32 PS4_SYSV_ABI sceKernelGettimezone(OrbisKernelTimezone* tz) {
    if (const auto ret = posix_gettimeofday(nullptr, tz); ret < 0) {
        return ErrnoToSceKernelError(*__Error());
    }
    return ORBIS_OK;
}

s32 PS4_SYSV_ABI sceKernelConvertLocaltimeToUtc(time_t param_1, int64_t param_2, time_t* seconds,
                                                OrbisTimesec* st, s32* dst_seconds) {
    LOG_INFO(Kernel, "called");
    if (st == nullptr) {
        return ORBIS_KERNEL_ERROR_EINVAL;
    }
#ifdef __ANDROID__
    time_t utc_time{};
    AndroidLocalTimeInfo info{};
    if (!ResolveAndroidLocalToUtc(param_1, param_2, &utc_time, &info)) {
        return ORBIS_KERNEL_ERROR_EINVAL;
    }
    if (seconds) {
        *seconds = utc_time;
    }
    if (dst_seconds) {
        *dst_seconds = info.daylight_seconds;
    }
    st->t = utc_time;
    st->west_sec = static_cast<u32>(info.utc_offset_seconds);
    st->dst_sec = static_cast<u32>(info.daylight_seconds);
#else
    OrbisKernelTimezone timezone{};
    if (const auto ret = sceKernelGettimezone(&timezone); ret != ORBIS_OK) {
        return ret;
    }
    const auto west_seconds = static_cast<s64>(timezone.tz_minuteswest) * 60;
    const auto daylight_seconds = static_cast<s64>(timezone.tz_dsttime) * 60;
    const auto utc_time = param_1 + west_seconds - daylight_seconds;
    if (seconds) {
        *seconds = utc_time;
    }
    if (dst_seconds) {
        *dst_seconds = static_cast<s32>(daylight_seconds);
    }
    st->t = utc_time;
    st->west_sec = static_cast<u32>(-west_seconds + daylight_seconds);
    st->dst_sec = static_cast<u32>(daylight_seconds);
#endif
    return ORBIS_OK;
}

namespace Dev {
u64& GetInitialPtc() {
    EnsureClockInitialized();
    return initial_ptc;
}

Common::NativeClock* GetClock() {
    EnsureClockInitialized();
    return clock.get();
}

}

s32 PS4_SYSV_ABI sceKernelConvertUtcToLocaltime(time_t time, time_t* local_time,
                                                struct OrbisTimesec* st, u64* dst_sec) {
    LOG_TRACE(Kernel, "Called");
#ifdef _WIN32
    TIME_ZONE_INFORMATION tz{};
    DWORD res = GetTimeZoneInformation(&tz);
    *local_time = time - tz.Bias;

    if (st != nullptr) {
        st->t = time;
        st->west_sec = -tz.Bias * 60;
        st->dst_sec = res == TIME_ZONE_ID_DAYLIGHT ? -_dstbias : 0;
    }

    if (dst_sec != nullptr) {
        *dst_sec = res == TIME_ZONE_ID_DAYLIGHT ? -_dstbias : 0;
    }
#else
#ifdef __ANDROID__
    if (local_time == nullptr) {
        return ORBIS_KERNEL_ERROR_EINVAL;
    }
    AndroidLocalTimeInfo info{};
    if (!ResolveAndroidUtcToLocal(time, &info)) {
        return ORBIS_KERNEL_ERROR_EINVAL;
    }
    *local_time = time + info.utc_offset_seconds;

    if (st != nullptr) {
        st->t = time;
        st->west_sec = static_cast<u32>(info.utc_offset_seconds);
        st->dst_sec = static_cast<u32>(info.daylight_seconds);
    }

    if (dst_sec != nullptr) {
        *dst_sec = static_cast<u64>(info.daylight_seconds);
    }
#else
#ifdef __APPLE__
    const auto* time_zone = date::current_zone();
#else
    const auto* time_zone = std::chrono::current_zone();
#endif
    auto info = time_zone->get_info(std::chrono::system_clock::now());

    *local_time = info.offset.count() + info.save.count() * 60 + time;

    if (st != nullptr) {
        st->t = time;
        st->west_sec = info.offset.count();
        st->dst_sec = info.save.count() * 60;
    }

    if (dst_sec != nullptr) {
        *dst_sec = info.save.count() * 60;
    }
#endif
#endif

    return ORBIS_OK;
}

s32 PS4_SYSV_ABI posix_clock_settime(s32 clock_id, OrbisKernelTimespec* tp) {
    LOG_ERROR(Lib_Kernel, "(STUBBED) called, clock_id: {}", clock_id);
    return ORBIS_OK;
}

s32 PS4_SYSV_ABI posix_settimeofday(OrbisKernelTimeval* _tv, OrbisKernelTimezone* _tz) {
    LOG_ERROR(Lib_Kernel, "(STUBBED) called");
    return ORBIS_OK;
}

s32 PS4_SYSV_ABI sceKernelSettimeofday(OrbisKernelTimeval* _tv, OrbisKernelTimezone* _tz) {
    s32 ret = posix_settimeofday(_tv, _tz);
    if (ret < 0) {
        return ErrnoToSceKernelError(ret);
    }
    return ret;
}

namespace Dev {
int GuestInlineTimeKindForNative(u64 native_function) {
    if (native_function == 0) {
        return 0;
    }
    const auto addr = [](auto fn) {
        return reinterpret_cast<u64>(reinterpret_cast<void*>(fn));
    };
    if (native_function == addr(&posix_gettimeofday) ||
        native_function == addr(&sceKernelGettimeofday)) {
        return 1;
    }
    if (native_function == addr(&sceKernelGetProcessTime)) {
        return 2;
    }
    if (native_function == addr(&sceKernelGetProcessTimeCounter)) {
        return 3;
    }
    if (native_function == addr(&sceKernelReadTsc)) {
        return 4;
    }
    if (native_function == addr(&sceKernelGetTscFrequency)) {
        return 5;
    }
    if (native_function == addr(&sceKernelGetProcessTimeCounterFrequency)) {
        return 6;
    }
    return 0;
}
} // namespace Dev

void RegisterTime(Core::Loader::SymbolsResolver* sym) {
    EnsureClockInitialized();
#ifdef __ANDROID__
    Dev::RefreshGuestTimePage();
#endif

    LIB_FUNCTION("NhpspxdjEKU", "libkernel", 1, "libkernel", posix_nanosleep);
    LIB_FUNCTION("NhpspxdjEKU", "libScePosix", 1, "libkernel", posix_nanosleep);
    LIB_FUNCTION("yS8U2TGCe1A", "libkernel", 1, "libkernel", posix_nanosleep);
    LIB_FUNCTION("yS8U2TGCe1A", "libScePosix", 1, "libkernel", posix_nanosleep);
    LIB_FUNCTION("QcteRwbsnV0", "libkernel", 1, "libkernel", posix_usleep);
    LIB_FUNCTION("QcteRwbsnV0", "libScePosix", 1, "libkernel", posix_usleep);
    LIB_FUNCTION("0wu33hunNdE", "libkernel", 1, "libkernel", posix_sleep);
    LIB_FUNCTION("0wu33hunNdE", "libScePosix", 1, "libkernel", posix_sleep);
    LIB_FUNCTION("lLMT9vJAck0", "libkernel", 1, "libkernel", posix_clock_gettime);
    LIB_FUNCTION("lLMT9vJAck0", "libScePosix", 1, "libkernel", posix_clock_gettime);
    LIB_FUNCTION("smIj7eqzZE8", "libkernel", 1, "libkernel", posix_clock_getres);
    LIB_FUNCTION("smIj7eqzZE8", "libScePosix", 1, "libkernel", posix_clock_getres);
    LIB_FUNCTION("n88vx3C5nW8", "libkernel", 1, "libkernel", posix_gettimeofday);
    LIB_FUNCTION("n88vx3C5nW8", "libScePosix", 1, "libkernel", posix_gettimeofday);
    LIB_FUNCTION("ChCOChPU-YM", "libkernel", 1, "libkernel", sceKernelSettimeofday);
    LIB_FUNCTION("VdXIDAbJ3tQ", "libScePosix", 1, "libkernel", posix_settimeofday);
    LIB_FUNCTION("d7nUj1LOdDU", "libScePosix", 1, "libkernel", posix_clock_settime);

    LIB_FUNCTION("4J2sUJmuHZQ", "libkernel", 1, "libkernel", sceKernelGetProcessTime);
    LIB_FUNCTION("fgxnMeTNUtY", "libkernel", 1, "libkernel", sceKernelGetProcessTimeCounter);
    LIB_FUNCTION("BNowx2l588E", "libkernel", 1, "libkernel",
                 sceKernelGetProcessTimeCounterFrequency);
    LIB_FUNCTION("-2IRUCO--PM", "libkernel", 1, "libkernel", sceKernelReadTsc);
    LIB_FUNCTION("1j3S3n-tTW4", "libkernel", 1, "libkernel", sceKernelGetTscFrequency);
    LIB_FUNCTION("QvsZxomvUHs", "libkernel", 1, "libkernel", sceKernelNanosleep);
    LIB_FUNCTION("1jfXLRVzisc", "libkernel", 1, "libkernel", sceKernelUsleep);
    LIB_FUNCTION("-ZR+hG7aDHw", "libkernel", 1, "libkernel", sceKernelSleep);
    LIB_FUNCTION("QBi7HCK03hw", "libkernel", 1, "libkernel", sceKernelClockGettime);
    LIB_FUNCTION("wRYVA5Zolso", "libkernel", 1, "libkernel", sceKernelClockGetres);
    LIB_FUNCTION("ejekcaNQNq0", "libkernel", 1, "libkernel", sceKernelGettimeofday);
    LIB_FUNCTION("kOcnerypnQA", "libkernel", 1, "libkernel", sceKernelGettimezone);
    LIB_FUNCTION("0NTHN1NKONI", "libkernel", 1, "libkernel", sceKernelConvertLocaltimeToUtc);
    LIB_FUNCTION("-o5uEDpN+oY", "libkernel", 1, "libkernel", sceKernelConvertUtcToLocaltime);
}

}

// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include <boost/preprocessor/stringize.hpp>
#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <chrono>
#include <cstring>
#include <limits>
#ifdef __ANDROID__
#include <cstdlib>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>
#include <android/log.h>
#include <unistd.h>
#endif

#include "common/assert.h"
#include "common/config.h"
#include "common/debug.h"
#include "executor/gnmcap_format.h"
#include "common/polyfill_thread.h"
#include "common/scope_exit.h"
#include "common/thread.h"
#include "common/title_scoped_optimization_marker.h"
#include "core/debug_state.h"
#include "core/libraries/gnmdriver/gnmdriver.h"
#include "core/libraries/kernel/process.h"
#include "core/libraries/videoout/driver.h"
#include "core/memory.h"
#include "core/platform.h"
#include "video_core/amdgpu/liverpool.h"
#include "video_core/mobile_gpu_optimization.h"
#include "video_core/amdgpu/pm4_cmds.h"
#include "video_core/amdgpu/pm4_diff_trace.h"
#include "video_core/amdgpu/render_wave_trace.h"
#include "video_core/renderdoc.h"
#include "video_core/vulkan_driver_optimization.h"
#include "video_core/renderer_vulkan/vk_rasterizer.h"
#ifdef __ANDROID__
#include "video_core/page_manager.h"
#include "video_core/readback_optimization.h"
#include "video_core/renderer_vulkan/vk_scheduler.h"
#endif


#ifdef __ANDROID__
namespace {
struct ExecutorGenBumpHistogram {
    static constexpr size_t Slots = 4096;
    std::array<std::atomic<u32>, Slots> counts{};
    std::atomic<u64> total{0};
    static bool Enabled() noexcept {
        static const bool enabled =
            ::access("/data/data/app.lsx4.android/files/lsx4-home/run-diag-gen-bump-hist", F_OK) == 0;
        return enabled;
    }
    void Note(const u32 reg_addr, const char* kind) noexcept {
        if (!Enabled()) {
            return;
        }
        counts[(reg_addr ^ (kind[1] << 12)) & (Slots - 1)].fetch_add(1, std::memory_order_relaxed);
        const u64 n = total.fetch_add(1, std::memory_order_relaxed) + 1;
        if ((n & 0xffff) != 0) {
            return;
        }
        std::array<std::pair<u32, u32>, Slots> top;
        for (size_t i = 0; i < Slots; ++i) {
            top[i] = {counts[i].load(std::memory_order_relaxed), static_cast<u32>(i)};
        }
        std::partial_sort(top.begin(), top.begin() + 12, top.end(),
                          [](const auto& a, const auto& b) { return a.first > b.first; });
        char line[512];
        int len = std::snprintf(line, sizeof(line), "[EXECUTOR_GEN_BUMP_TOP] bumps=%llu top:",
                                static_cast<unsigned long long>(n));
        for (size_t i = 0; i < 12 && len < static_cast<int>(sizeof(line)) - 24; ++i) {
            len += std::snprintf(line + len, sizeof(line) - len, " %s%03x=%u",
                                 (top[i].second >> 12) ? "s" : "c", top[i].second & 0xfff, top[i].first);
        }
        __android_log_print(ANDROID_LOG_INFO, "LSX4Native", "%s", line);
    }
};
ExecutorGenBumpHistogram g_executor_gen_bump_histogram;
} // namespace
#endif

namespace AmdGpu {

static const char* dcb_task_name{"DCB_TASK"};
static const char* ccb_task_name{"CCB_TASK"};

#define MAX_NAMES 56
static_assert(Liverpool::NumComputeRings <= MAX_NAMES);

#define NAME_NUM(z, n, name) BOOST_PP_STRINGIZE(name) BOOST_PP_STRINGIZE(n),
#define NAME_ARRAY(name, num) {BOOST_PP_REPEAT(num, NAME_NUM, name)}

static const char* acb_task_name[] = NAME_ARRAY(ACB_TASK, MAX_NAMES);

#define YIELD(name)                                                                                \
    FIBER_EXIT;                                                                                    \
    co_yield {};                                                                                   \
    FIBER_ENTER(name);

#define YIELD_CE() YIELD(ccb_task_name)
#define YIELD_GFX() YIELD(dcb_task_name)
#define YIELD_ASC(id) YIELD(acb_task_name[id])

#define RESUME(task, name)                                                                         \
    FIBER_EXIT;                                                                                    \
    task.handle.resume();                                                                          \
    FIBER_ENTER(name);

#define RESUME_CE(task) RESUME(task, ccb_task_name)
#define RESUME_GFX(task) RESUME(task, dcb_task_name)
#define RESUME_ASC(task, id) RESUME(task, acb_task_name[id])

std::array<u8, 48_KB> Liverpool::ConstantEngine::constants_heap;
#ifdef __ANDROID__
thread_local const Liverpool* Liverpool::gpu_command_thread_owner = nullptr;
#endif

namespace {
#ifdef __ANDROID__
bool ExecutorGpuThreadTokenEnabled() noexcept {
    static const bool enabled = [] {
        const bool preserve_strong_bundle =
            ::access("/data/data/app.lsx4.android/files/lsx4-home/"
                     "run-preserve-bloodborne-snapdragon-strong-bundle",
                     F_OK) == 0;
        const bool preserve_render_bundle =
            ::access("/data/data/app.lsx4.android/files/lsx4-home/"
                     "run-preserve-bloodborne-snapdragon-render-bundle",
                     F_OK) == 0;
        if (preserve_strong_bundle || preserve_render_bundle) {
            return false;
        }
        const bool requested = Common::TitleScopedOptimizationMarkerEnabled(
            "run-enable-gpu-thread-token");
        return requested || Common::IsSnapdragon8Gen3Host() ||
               Common::IsSnapdragon8Gen5Host();
    }();
    return enabled;
}

uintptr_t ExecutorCurrentThreadToken() noexcept {
    // Android/NDK builds use Clang. The platform thread pointer is stable
    // across alternate signal stacks and avoids emulated-TLS lookup on every
    // hot IsGpuThread() query.
    return reinterpret_cast<uintptr_t>(__builtin_thread_pointer());
}

Pm4DiffTrace::Engine ExecutorPm4DiffEngine(const u8 engine) {
    switch (engine) {
    case 0:
        return Pm4DiffTrace::Engine::Graphics;
    case 1:
        return Pm4DiffTrace::Engine::Constant;
    case 2:
        return Pm4DiffTrace::Engine::Compute;
    }
    return Pm4DiffTrace::Engine::Graphics;
}

u64 ExecutorPm4DiffAliasEpoch() noexcept {
    const auto* memory = Core::Memory::Instance();
    return memory != nullptr ? memory->DebugVmaGeneration() : 0;
}

u64 ExecutorPm4DiffWriteEpoch() noexcept {
    return VideoCore::PageManager::DebugWriteFaultEpoch();
}

bool ExecutorTypedGpuCompletionBatchEnabled() noexcept {
    static const bool enabled =
        ::access("/data/data/app.lsx4.android/files/lsx4-home/"
                 "run-enable-typed-gpu-completion-batch",
                 F_OK) == 0;
    return enabled;
}

void ExecutorPrepareGuestPm4Read(const std::span<const u32> words) {
    if (words.empty() ||
        words.size() > std::numeric_limits<u64>::max() / sizeof(u32)) {
        return;
    }

    const VAddr address = reinterpret_cast<VAddr>(words.data());
    const u64 size = static_cast<u64>(words.size()) * sizeof(u32);
    if (address == 0 || address > std::numeric_limits<VAddr>::max() - size) {
        return;
    }

    auto* memory = Core::Memory::Instance();
    bool address_managed = false;
    if (!memory || !memory->IsReadableMapping(address, size, &address_managed) ||
        !address_managed) {
        return;
    }

    VideoCore::PageManager::PrepareBulkGuestRead(address, size);
}
#endif

bool ExecutorSafeRegArrayWrite(u32* reg_array, u32 capacity, u32 reg_addr, const void* payload,
                               u32 words, const char* which) {
    if (reg_addr >= capacity) {
#ifdef __ANDROID__
        static std::atomic<u32> b{0};
        if (b.fetch_add(1, std::memory_order_relaxed) < 16)
            __android_log_print(ANDROID_LOG_WARN, "LSX4Native",
                                "[EXECUTOR_SETREG_DROP] which=%s reg_addr=0x%x cap=0x%x words=%u",
                                which, reg_addr, capacity, words);
#else
        (void)which;
#endif
        return false;
    }
    const u32 clamped = std::min(words, capacity - reg_addr);
    const auto bytes = static_cast<std::size_t>(clamped) * sizeof(u32);
    const bool changed = std::memcmp(reg_array + reg_addr, payload, bytes) != 0;
    if (changed) {
        std::memcpy(reg_array + reg_addr, payload, bytes);
    }
#ifdef __ANDROID__
    if (clamped != words) {
        static std::atomic<u32> b{0};
        if (b.fetch_add(1, std::memory_order_relaxed) < 16)
            __android_log_print(
                ANDROID_LOG_WARN, "LSX4Native",
                "[EXECUTOR_SETREG_CLAMP] which=%s reg_addr=0x%x cap=0x%x words=%u clamped=%u", which,
                reg_addr, capacity, words, clamped);
    }
#else
    (void)which;
#endif
    return changed;
}

#ifdef __ANDROID__
u32 ExecutorGraphicsShDirtySources(const u32* reg_array, u32 capacity, u32 reg_addr,
                                   u32 sh_reg_offset, const u32* payload, u32 words) {
    if (reg_addr >= capacity) {
        return Liverpool::GraphicsDirtyOther;
    }

    static constexpr std::array<u32, 6> GraphicsProgramBases{
        0x08u, 0x48u, 0x88u, 0xc8u, 0x108u, 0x148u,
    };
    // SPI_SHADER_PGM_LO/HI and both PGM_RSRC words precede USER_DATA_0.
    // Treating RSRC2 as user data makes runtime-info changes indistinguishable
    // from descriptor updates and defeats the pipeline-state fast path.
    constexpr u32 ProgramWords = offsetof(ShaderProgram, user_data) / sizeof(u32);
    constexpr u32 UserDataWords = NUM_USER_DATA;

    u32 sources{};
    const u32 clamped = std::min(words, capacity - reg_addr);
    constexpr u32 GraphicsShRegLimit = 0x200u;
    const u32 classified_words =
        sh_reg_offset < GraphicsShRegLimit
            ? std::min(clamped, GraphicsShRegLimit - sh_reg_offset)
            : 0u;
    for (u32 index = 0; index < classified_words; ++index) {
        if (reg_array[reg_addr + index] == payload[index]) {
            continue;
        }

        const u32 relative_reg = sh_reg_offset + index;
        bool classified = false;
        for (const u32 base : GraphicsProgramBases) {
            if (relative_reg >= base && relative_reg < base + ProgramWords) {
                sources |= Liverpool::GraphicsDirtyShaderProgram;
                classified = true;
                break;
            }
            if (relative_reg >= base + ProgramWords &&
                relative_reg < base + ProgramWords + UserDataWords) {
                sources |= Liverpool::GraphicsDirtyShaderUserData;
                classified = true;
                break;
            }
        }
        if (!classified) {
            sources |= Liverpool::GraphicsDirtyOther;
        }
    }
    if (classified_words != clamped) {
        sources |= Liverpool::GraphicsDirtyOther;
    }
    return sources != 0 ? sources : Liverpool::GraphicsDirtyOther;
}
#endif
}

#ifdef __ANDROID__
namespace {
bool ExecutorEnvFlag(const char* name) {
    const char* value = std::getenv(name);
    return value != nullptr && value[0] != '\0' && std::strcmp(value, "0") != 0;
}

bool ExecutorLiveGnmChecks() {
    static const bool enabled =
        !ExecutorEnvFlag("EXECUTOR_DISABLE_LIVE_GNM_CHECKS") &&
        (ExecutorEnvFlag("EXECUTOR_TRACE_LIVE_WIDE_HOT") ||
         ExecutorEnvFlag("EXECUTOR_TRACE_LIVE_GNM_CHECKS"));
    return enabled;
}

bool ExecutorTracePm4() {
    static const bool enabled = ExecutorEnvFlag("EXECUTOR_TRACE_PM4");
    return enabled;
}

bool ExecutorSkipRasterizerFinish() {
    static const bool enabled = ExecutorEnvFlag("EXECUTOR_SKIP_RASTERIZER_FINISH");
    return enabled;
}

bool ExecutorBoundedRasterizerPipeline() {
    static const bool enabled =
        !ExecutorEnvFlag("EXECUTOR_DISABLE_BOUNDED_RASTERIZER_PIPELINE");
    // Deferred EOP/EOS/RELEASE_MEM publication is the CPU-side readback
    // sidecar.  It must follow the readback toggle, not the unrelated Vulkan
    // state/driver-call optimization toggle.
    return enabled && Config::managedReadbackBatching();
}

bool ExecutorEopWaitBatchingV2() {
    static const bool enabled =
        !ExecutorEnvFlag("EXECUTOR_DISABLE_EOP_WAIT_BATCHING_V2");
    return enabled && Config::managedReadbackBatching();
}

bool ExecutorCpuSideCompletionLabels() {
    static const bool enabled =
        !ExecutorEnvFlag("EXECUTOR_DISABLE_CPU_SIDE_COMPLETION_LABELS");
    return enabled && ExecutorEopWaitBatchingV2();
}

bool ExecutorShouldLogWaitYield(u32 yields) {
    return yields == 1 || yields == 64 || yields == 4096 || yields == 65536;
}

enum class ExecutorEopTraceStage : u32 {
    HleSubmit,
    HleEop,
    LiverpoolReceive,
    LiverpoolTerminalDrop,
    LiverpoolEnqueue,
    ParserBegin,
    ParserEop,
    IrqSignal,
    EqTrigger,
    EqWaitEnter,
    EqWaitExit,
    SemWaitEnter,
    SemWaitExit,
    SemPost,
    ParserEnd,
};

struct ExecutorEopTraceEvent {
    u64 seq{};
    u64 elapsed_us{};
    ExecutorEopTraceStage stage{};
    uintptr_t dcb{};
    u32 dcb_dw{};
    u32 offset_dw{};
    u32 aux0{};
    u32 aux1{};
    u64 aux2{};
    const char* label{};
};

struct ExecutorEopTraceState {
    static constexpr std::size_t RingSize = 96;

    std::mutex mutex;
    std::array<ExecutorEopTraceEvent, RingSize> ring{};
    u64 cursor{};
    const u64 start_us{
        static_cast<u64>(std::chrono::duration_cast<std::chrono::microseconds>(
                             std::chrono::steady_clock::now().time_since_epoch())
                             .count())};
    std::atomic<u64> hle_submits{};
    std::atomic<u64> hle_eops{};
    std::atomic<u64> liverpool_receives{};
    std::atomic<u64> terminal_drops{};
    std::atomic<u64> enqueued{};
    std::atomic<u64> parser_begin{};
    std::atomic<u64> parser_eop{};
    std::atomic<u64> irq_signal{};
    std::atomic<u64> eq_trigger{};
    std::atomic<u64> parser_end{};
    std::atomic<u64> last_progress_us{};
    std::atomic<u64> pulse_last_hle{};
    std::atomic<u32> stagnant_pulses{};
    std::atomic<u64> auto_dump_hle_epoch{~u64{0}};
    std::atomic<bool> explicit_dumped{};
};

#ifdef __ANDROID__
static bool ExecutorContextRegChangeNotifyEnabled() noexcept {
    static const bool enabled =
        Common::TitleScopedOptimizationMarkerEnabled("run-enable-ctx-reg-change-notify-ab");
    return enabled;
}
#else
static bool ExecutorContextRegChangeNotifyEnabled() noexcept {
    return false;
}
#endif

bool ExecutorEopTraceEnabled() {
    static const bool enabled = ExecutorEnvFlag("EXECUTOR_TRACE_EOP_CHAIN");
    return enabled;
}

bool ExecutorEopTraceExplicitDumpEnabled() {
    static const bool enabled = ExecutorEnvFlag("EXECUTOR_TRACE_EOP_CHAIN_DUMP");
    return enabled;
}

ExecutorEopTraceState& ExecutorGetEopTraceState() {
    static ExecutorEopTraceState state;
    return state;
}

u64 ExecutorEopTraceNowUs(const ExecutorEopTraceState& state) {
    const auto now_us = static_cast<u64>(std::chrono::duration_cast<std::chrono::microseconds>(
                                             std::chrono::steady_clock::now().time_since_epoch())
                                             .count());
    return now_us - state.start_us;
}

const char* ExecutorEopTraceStageName(ExecutorEopTraceStage stage) {
    switch (stage) {
    case ExecutorEopTraceStage::HleSubmit:
        return "HLE_SUBMIT";
    case ExecutorEopTraceStage::HleEop:
        return "HLE_EOP";
    case ExecutorEopTraceStage::LiverpoolReceive:
        return "LIVERPOOL_RECEIVE";
    case ExecutorEopTraceStage::LiverpoolTerminalDrop:
        return "LIVERPOOL_TERMINAL_DROP";
    case ExecutorEopTraceStage::LiverpoolEnqueue:
        return "LIVERPOOL_ENQUEUE";
    case ExecutorEopTraceStage::ParserBegin:
        return "PARSER_BEGIN";
    case ExecutorEopTraceStage::ParserEop:
        return "PARSER_EOP";
    case ExecutorEopTraceStage::IrqSignal:
        return "IRQ_SIGNAL";
    case ExecutorEopTraceStage::EqTrigger:
        return "EQ_TRIGGER";
    case ExecutorEopTraceStage::EqWaitEnter:
        return "EQ_WAIT_ENTER";
    case ExecutorEopTraceStage::EqWaitExit:
        return "EQ_WAIT_EXIT";
    case ExecutorEopTraceStage::SemWaitEnter:
        return "SEM_WAIT_ENTER";
    case ExecutorEopTraceStage::SemWaitExit:
        return "SEM_WAIT_EXIT";
    case ExecutorEopTraceStage::SemPost:
        return "SEM_POST";
    case ExecutorEopTraceStage::ParserEnd:
        return "PARSER_END";
    }
    return "UNKNOWN";
}

void ExecutorEopTraceRecord(ExecutorEopTraceStage stage, uintptr_t dcb, u32 dcb_dw,
                            u32 offset_dw = 0, u32 aux0 = 0, u32 aux1 = 0, u64 aux2 = 0,
                            const char* label = nullptr) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    auto& state = ExecutorGetEopTraceState();
    const u64 elapsed_us = ExecutorEopTraceNowUs(state);
    state.last_progress_us.store(elapsed_us, std::memory_order_relaxed);
    std::scoped_lock lock{state.mutex};
    const u64 seq = ++state.cursor;
    state.ring[(seq - 1) % state.ring.size()] = {
        .seq = seq,
        .elapsed_us = elapsed_us,
        .stage = stage,
        .dcb = dcb,
        .dcb_dw = dcb_dw,
        .offset_dw = offset_dw,
        .aux0 = aux0,
        .aux1 = aux1,
        .aux2 = aux2,
        .label = label,
    };
}

u64 ExecutorEopTraceGap(u64 upstream, u64 downstream) {
    return upstream > downstream ? upstream - downstream : 0;
}

void ExecutorEopTraceDump(const char* reason, u64 pulse) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    auto& state = ExecutorGetEopTraceState();
    std::array<ExecutorEopTraceEvent, ExecutorEopTraceState::RingSize> snapshot{};
    std::size_t count{};
    u64 total_events{};
    {
        std::scoped_lock lock{state.mutex};
        total_events = state.cursor;
        count = static_cast<std::size_t>(
            std::min<u64>(total_events, ExecutorEopTraceState::RingSize));
        const u64 first = total_events - count;
        for (std::size_t i = 0; i < count; ++i) {
            snapshot[i] = state.ring[(first + i) % state.ring.size()];
        }
    }

    const u64 hle_submits = state.hle_submits.load(std::memory_order_relaxed);
    const u64 hle_eops = state.hle_eops.load(std::memory_order_relaxed);
    const u64 receives = state.liverpool_receives.load(std::memory_order_relaxed);
    const u64 drops = state.terminal_drops.load(std::memory_order_relaxed);
    const u64 enqueued = state.enqueued.load(std::memory_order_relaxed);
    const u64 parser_begin = state.parser_begin.load(std::memory_order_relaxed);
    const u64 parser_eop = state.parser_eop.load(std::memory_order_relaxed);
    const u64 irq_signal = state.irq_signal.load(std::memory_order_relaxed);
    const u64 eq_trigger = state.eq_trigger.load(std::memory_order_relaxed);
    const u64 parser_end = state.parser_end.load(std::memory_order_relaxed);
    const u64 now_us = ExecutorEopTraceNowUs(state);
    const u64 last_progress_us = state.last_progress_us.load(std::memory_order_relaxed);
    const u64 age_ms = ExecutorEopTraceGap(now_us, last_progress_us) / 1000;

    __android_log_print(
        ANDROID_LOG_WARN, "LSX4Native",
        "[EXECUTOR_EOP_CHAIN_SUMMARY] reason=%s pulse=%llu ageMs=%llu events=%llu "
        "hleSubmit=%llu hleEop=%llu receive=%llu terminalDrop=%llu enqueue=%llu "
        "parserBegin=%llu parserEnd=%llu parserEop=%llu irqSignal=%llu eqTrigger=%llu "
        "gapHleReceive=%llu gapReceiveEnqueue=%llu gapBeginEnd=%llu gapHleEopParser=%llu "
        "gapParserEopIrq=%llu gapIrqEq=%llu",
        reason ? reason : "unknown", static_cast<unsigned long long>(pulse),
        static_cast<unsigned long long>(age_ms), static_cast<unsigned long long>(total_events),
        static_cast<unsigned long long>(hle_submits), static_cast<unsigned long long>(hle_eops),
        static_cast<unsigned long long>(receives), static_cast<unsigned long long>(drops),
        static_cast<unsigned long long>(enqueued), static_cast<unsigned long long>(parser_begin),
        static_cast<unsigned long long>(parser_end), static_cast<unsigned long long>(parser_eop),
        static_cast<unsigned long long>(irq_signal), static_cast<unsigned long long>(eq_trigger),
        static_cast<unsigned long long>(ExecutorEopTraceGap(hle_submits, receives)),
        static_cast<unsigned long long>(ExecutorEopTraceGap(receives, enqueued + drops)),
        static_cast<unsigned long long>(ExecutorEopTraceGap(parser_begin, parser_end)),
        static_cast<unsigned long long>(ExecutorEopTraceGap(hle_eops, parser_eop)),
        static_cast<unsigned long long>(ExecutorEopTraceGap(parser_eop, irq_signal)),
        static_cast<unsigned long long>(ExecutorEopTraceGap(irq_signal, eq_trigger)));
    for (std::size_t i = 0; i < count; ++i) {
        const auto& event = snapshot[i];
        __android_log_print(
            ANDROID_LOG_WARN, "LSX4Native",
            "[EXECUTOR_EOP_CHAIN_EVENT] seq=%llu us=%llu stage=%s dcb=0x%llx dcbDw=%u "
            "offDw=%u aux0=0x%x aux1=0x%x aux2=0x%llx label=%s",
            static_cast<unsigned long long>(event.seq),
            static_cast<unsigned long long>(event.elapsed_us),
            ExecutorEopTraceStageName(event.stage), static_cast<unsigned long long>(event.dcb),
            event.dcb_dw, event.offset_dw, event.aux0, event.aux1,
            static_cast<unsigned long long>(event.aux2), event.label ? event.label : "-");
    }
}

void ExecutorEopTraceLiverpoolReceive(std::span<const u32> dcb, std::span<const u32> ccb,
                                      bool terminal_drop) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    auto& state = ExecutorGetEopTraceState();
    state.liverpool_receives.fetch_add(1, std::memory_order_relaxed);
    ExecutorEopTraceRecord(ExecutorEopTraceStage::LiverpoolReceive,
                           reinterpret_cast<uintptr_t>(dcb.data()), static_cast<u32>(dcb.size()),
                           0, static_cast<u32>(ccb.size()));
    if (terminal_drop) {
        state.terminal_drops.fetch_add(1, std::memory_order_relaxed);
        ExecutorEopTraceRecord(ExecutorEopTraceStage::LiverpoolTerminalDrop,
                               reinterpret_cast<uintptr_t>(dcb.data()),
                               static_cast<u32>(dcb.size()));
    }
}

void ExecutorEopTraceLiverpoolEnqueue(std::span<const u32> dcb, std::span<const u32> ccb,
                                      u32 pending) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    auto& state = ExecutorGetEopTraceState();
    state.enqueued.fetch_add(1, std::memory_order_relaxed);
    ExecutorEopTraceRecord(ExecutorEopTraceStage::LiverpoolEnqueue,
                           reinterpret_cast<uintptr_t>(dcb.data()), static_cast<u32>(dcb.size()),
                           0, pending, static_cast<u32>(ccb.size()));
}

void ExecutorEopTraceParserBegin(uintptr_t dcb, u32 dcb_dw) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    ExecutorGetEopTraceState().parser_begin.fetch_add(1, std::memory_order_relaxed);
    ExecutorEopTraceRecord(ExecutorEopTraceStage::ParserBegin, dcb, dcb_dw);
}

void ExecutorEopTraceParserEop(uintptr_t dcb, u32 dcb_dw, u32 offset_dw, u32 int_sel,
                               u32 data_sel, u64 address) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    ExecutorGetEopTraceState().parser_eop.fetch_add(1, std::memory_order_relaxed);
    ExecutorEopTraceRecord(ExecutorEopTraceStage::ParserEop, dcb, dcb_dw, offset_dw, int_sel,
                           data_sel, address);
}

void ExecutorEopTraceIrqSignal(uintptr_t dcb, u32 dcb_dw, u32 offset_dw, u32 int_sel,
                               u32 data_sel, u64 address) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    ExecutorGetEopTraceState().irq_signal.fetch_add(1, std::memory_order_relaxed);
    ExecutorEopTraceRecord(ExecutorEopTraceStage::IrqSignal, dcb, dcb_dw, offset_dw, int_sel,
                           data_sel, address);
}

void ExecutorEopTraceParserEnd(uintptr_t dcb, u32 dcb_dw) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    ExecutorGetEopTraceState().parser_end.fetch_add(1, std::memory_order_relaxed);
    ExecutorEopTraceRecord(ExecutorEopTraceStage::ParserEnd, dcb, dcb_dw);
}

// Diagnostic only: which memory a small graphics memory-to-memory DMA copies,
// whether a retired label lands on its source, and the packets that follow it.
static std::atomic<u64> executor_dma4_trace_src{0};

static bool ExecutorDma4TraceEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled =
        Common::TitleScopedOptimizationMarkerEnabled("run-diagnostic-dma4-trace");
    return enabled;
#else
    return false;
#endif
}

static void ExecutorTraceDma4Packet(const PM4ItOpcode opcode, const PM4Header* header,
                                    const size_t packet_words, const u64 dependency,
                                    Vulkan::Rasterizer* const rasterizer) {
    if (!ExecutorDma4TraceEnabled()) {
        return;
    }
    static thread_local u32 follow = 0;
    static thread_local u64 traced = 0;
    const u32* const words = reinterpret_cast<const u32*>(header);
    if (opcode == PM4ItOpcode::DmaData &&
        packet_words == sizeof(PM4DmaData) / sizeof(u32)) {
        const auto& dma = *reinterpret_cast<const PM4DmaData*>(header);
        const bool src_memory = dma.src_sel.Value() == DmaDataSrc::Memory ||
                                dma.src_sel.Value() == DmaDataSrc::MemoryUsingL2;
        const bool dst_memory = dma.dst_sel.Value() == DmaDataDst::Memory ||
                                dma.dst_sel.Value() == DmaDataDst::MemoryUsingL2;
        if (src_memory && dst_memory && dma.NumBytes() <= 8 && traced < 48) {
            ++traced;
            const VAddr src = dma.SrcAddress<VAddr>();
            const VAddr dst = dma.DstAddress<VAddr>();
            executor_dma4_trace_src.store(src, std::memory_order_relaxed);
            u32 src_value = 0;
            u32 dst_value = 0;
            auto* const memory = Core::Memory::Instance();
            const bool src_read = memory && memory->TryCopyBackingMemory(src, &src_value, 4);
            const bool dst_read = memory && memory->TryCopyBackingMemory(dst, &dst_value, 4);
            __android_log_print(
                ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_DMA4_TRACE] dma n=%llu src=0x%llx dst=0x%llx bytes=%u cpSync=%u "
                "dependency=%llu current=%llu srcValue=0x%08x/%u dstValue=0x%08x/%u",
                static_cast<unsigned long long>(traced), static_cast<unsigned long long>(src),
                static_cast<unsigned long long>(dst), dma.NumBytes(), dma.cp_sync.Value(),
                static_cast<unsigned long long>(dependency),
                static_cast<unsigned long long>(
                    rasterizer ? rasterizer->GetScheduler().CurrentTick() : 0),
                src_value, src_read ? 1u : 0u, dst_value, dst_read ? 1u : 0u);
            follow = 16;
            return;
        }
    }
    if (follow == 0) {
        return;
    }
    --follow;
    __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                        "[EXECUTOR_DMA4_TRACE] next opcode=0x%02x words=%zu "
                        "w1=0x%08x w2=0x%08x w3=0x%08x w4=0x%08x w5=0x%08x",
                        static_cast<unsigned>(opcode), packet_words,
                        packet_words > 1 ? words[1] : 0u, packet_words > 2 ? words[2] : 0u,
                        packet_words > 3 ? words[3] : 0u, packet_words > 4 ? words[4] : 0u,
                        packet_words > 5 ? words[5] : 0u);
}

struct ExecutorDepthPrepassElisionState {
    u64 scene_depth = 0;
    bool forced = false;
    DepthControl game_control{};
    DepthControl forced_control{};
    u64 skipped = 0;
    u64 forced_draws = 0;
};
static thread_local ExecutorDepthPrepassElisionState executor_depth_prepass_elision;

// Diagnostic only: draws and dispatches grouped by the guest debug-marker scope
// they were issued in, so a title's render passes can be ranked by packet cost.
static bool ExecutorMarkerDrawsEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled =
        Common::TitleScopedOptimizationMarkerEnabled("run-diagnostic-marker-draws");
    return enabled;
#else
    return false;
#endif
}

static void ExecutorNoteMarkerDraws(const PM4ItOpcode opcode, const PM4Header* header,
                                    const Regs& regs) {
    if (!ExecutorMarkerDrawsEnabled()) {
        return;
    }
    struct Scope {
        std::vector<std::string> stack;
        std::unordered_map<std::string, std::array<u64, 2>> counts;
        u64 total = 0;
    };
    static thread_local Scope scope;
    if (opcode == PM4ItOpcode::Nop) {
        const auto* nop = reinterpret_cast<const PM4CmdNop*>(header);
        const u32 words = nop->header.count.Value();
        if (words == 0) {
            return;
        }
        const u32 payload = nop->data_block[0];
        if (payload == PM4CmdNop::PayloadType::DebugMarkerPush ||
            payload == PM4CmdNop::PayloadType::DebugColorMarkerPush) {
            const char* text = reinterpret_cast<const char*>(&nop->data_block[1]);
            const size_t limit = static_cast<size_t>(words) * 4u;
            size_t length = 0;
            while (length < limit && length < 48 && text[length] != 0) {
                ++length;
            }
            if (scope.stack.size() < 64) {
                scope.stack.emplace_back(text, length);
            }
        } else if (payload == PM4CmdNop::PayloadType::DebugMarkerPop) {
            if (!scope.stack.empty()) {
                scope.stack.pop_back();
            }
        }
        return;
    }
    u32 kind = 2;
    switch (opcode) {
    case PM4ItOpcode::DrawIndex2:
    case PM4ItOpcode::DrawIndexOffset2:
    case PM4ItOpcode::DrawIndexAuto:
    case PM4ItOpcode::DrawIndirect:
    case PM4ItOpcode::DrawIndirectMulti:
    case PM4ItOpcode::DrawIndexIndirect:
    case PM4ItOpcode::DrawIndexIndirectMulti:
    case PM4ItOpcode::DrawIndexIndirectCountMulti:
        kind = 0;
        break;
    case PM4ItOpcode::DispatchDirect:
    case PM4ItOpcode::DispatchIndirect:
        kind = 1;
        break;
    default:
        return;
    }
    std::string key;
    const size_t depth = std::min<size_t>(scope.stack.size(), 3);
    for (size_t i = 0; i < depth; ++i) {
        key += '/';
        key += scope.stack[i];
    }
    if (scope.stack.size() > depth) {
        key += "/~";
        key += scope.stack.back();
    }
    if (kind == 0) {
        u32 mrt = 0;
        int first = -1;
        for (u32 i = 0; i < 8; ++i) {
            if (regs.color_target_mask.GetMask(i) != 0 && regs.color_buffers[i]) {
                ++mrt;
                if (first < 0) {
                    first = static_cast<int>(i);
                }
            }
        }
        char rt[160];
        if (first >= 0) {
            const auto& cb = regs.color_buffers[first];
            std::snprintf(rt, sizeof(rt), " mrt=%u c%d=%ux%u f=%u a=%llx", mrt, first, cb.Pitch(),
                          cb.Height(), static_cast<u32>(cb.info.format),
                          static_cast<unsigned long long>(cb.Address() >> 12));
        } else {
            std::snprintf(rt, sizeof(rt), " mrt=0");
        }
        key += rt;
        const auto& db = regs.depth_buffer;
        if (db.DepthValid() && regs.depth_control.depth_enable) {
            std::snprintf(rt, sizeof(rt), " z=%ux%u w=%u fn=%u st=%u clr=%u", db.Pitch(),
                          db.Height(), static_cast<u32>(regs.depth_control.depth_write_enable),
                          static_cast<u32>(regs.depth_control.depth_func),
                          static_cast<u32>(regs.depth_control.stencil_enable),
                          static_cast<u32>(regs.depth_render_control.depth_clear_enable));
            key += rt;
        }
    }
    if (key.empty()) {
        key = "(none)";
    }
    ++scope.counts[key][kind];
    if ((++scope.total % 40000) != 0) {
        return;
    }
    std::vector<std::pair<std::string, std::array<u64, 2>>> rows(scope.counts.begin(),
                                                                 scope.counts.end());
    std::sort(rows.begin(), rows.end(), [](const auto& a, const auto& b) {
        return a.second[0] + a.second[1] > b.second[0] + b.second[1];
    });
    if (FILE* out = std::fopen("/data/data/app.lsx4.android/files/runtime/marker-draws.txt",
                               "w")) {
        std::fprintf(out, "total=%llu keys=%zu elided=%llu forced=%llu",
                     static_cast<unsigned long long>(scope.total), rows.size(),
                     static_cast<unsigned long long>(executor_depth_prepass_elision.skipped),
                     static_cast<unsigned long long>(executor_depth_prepass_elision.forced_draws));
        std::fputc(10, out);
        for (size_t i = 0; i < rows.size() && i < 160; ++i) {
            std::fprintf(out, "%llu %llu %s", static_cast<unsigned long long>(rows[i].second[0]),
                         static_cast<unsigned long long>(rows[i].second[1]),
                         rows[i].first.c_str());
            std::fputc(10, out);
        }
        std::fclose(out);
    }
}

// Diagnostic only: dispatches per compute shader and queue (0xff = graphics ring).
static void ExecutorNoteComputeDispatch(const u32 queue, const ComputeProgram& cs,
                                        const bool indirect) {
    if (!ExecutorMarkerDrawsEnabled()) {
        return;
    }
    struct Row {
        u64 dispatches = 0;
        u64 groups = 0;
    };
    static std::mutex lock;
    static std::unordered_map<u64, Row> rows;
    static u64 total = 0;
    std::scoped_lock guard{lock};
    const u64 address = cs.Address<u64>();
    const u64 key = (address & 0x00ffffffffffffffull) | (static_cast<u64>(queue & 0x7f) << 56) |
                    (indirect ? (1ull << 63) : 0ull);
    auto& row = rows[key];
    ++row.dispatches;
    if (!indirect) {
        row.groups += static_cast<u64>(cs.dim_x) * cs.dim_y * cs.dim_z;
    }
    if ((++total % 20000) != 0) {
        return;
    }
    std::vector<std::pair<u64, Row>> sorted(rows.begin(), rows.end());
    std::sort(sorted.begin(), sorted.end(), [](const auto& a, const auto& b) {
        return a.second.dispatches > b.second.dispatches;
    });
    if (FILE* out = std::fopen("/data/data/app.lsx4.android/files/runtime/compute-dispatch.txt",
                               "w")) {
        std::fprintf(out, "total=%llu shaders=%zu", static_cast<unsigned long long>(total),
                     sorted.size());
        std::fputc(10, out);
        for (size_t i = 0; i < sorted.size() && i < 80; ++i) {
            const u64 k = sorted[i].first;
            std::fprintf(out, "%llu groups=%llu queue=%u indirect=%u cs=0x%llx",
                         static_cast<unsigned long long>(sorted[i].second.dispatches),
                         static_cast<unsigned long long>(sorted[i].second.groups),
                         static_cast<u32>((k >> 56) & 0x7f), static_cast<u32>(k >> 63),
                         static_cast<unsigned long long>(k & 0x00ffffffffffffffull));
            std::fputc(10, out);
        }
        std::fclose(out);
    }
}

// Experimental, title-scoped: a depth-only prepass into the scene depth costs a
// full extra geometry pass on the command thread. Drop it and let the following
// opaque colour passes of the same depth target write depth themselves.
// A bundled-patch toggle of the game settings screen materializes its marker in
// the native root; native-only TLOU toggles read it there, for CUSA00556 only.
static bool ExecutorTlouNativePatchEnabled(const char* marker) {
    if (MemoryPatcher::g_game_serial != "CUSA00556") {
        return false;
    }
    char path[192];
    std::snprintf(path, sizeof(path), "/data/data/app.lsx4.android/files/lsx4-home/native/%s",
                  marker);
    return ::access(path, F_OK) == 0;
}

static bool ExecutorDepthPrepassElisionEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled =
        Common::TitleScopedOptimizationMarkerEnabled("run-enable-depth-prepass-elision-ab") ||
        ExecutorTlouNativePatchEnabled("lsx4-tlou-0100-l5-depth-prepass-skip");
    return enabled;
#else
    return false;
#endif
}

static bool ExecutorGbufferElisionEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled =
        Common::TitleScopedOptimizationMarkerEnabled("run-enable-gbuffer-elision-ab") ||
        ExecutorTlouNativePatchEnabled("lsx4-tlou-0100-l10-gbuffer-skip");
    return enabled;
#else
    return false;
#endif
}


enum class ExecutorDepthPrepassAction { Draw, Skip, StateChanged };

static ExecutorDepthPrepassAction ExecutorApplyDepthPrepassElision(const PM4ItOpcode opcode,
                                                                   Regs& regs) {
    switch (opcode) {
    case PM4ItOpcode::DrawIndex2:
    case PM4ItOpcode::DrawIndexOffset2:
    case PM4ItOpcode::DrawIndexAuto:
    case PM4ItOpcode::DrawIndirect:
    case PM4ItOpcode::DrawIndirectMulti:
    case PM4ItOpcode::DrawIndexIndirect:
    case PM4ItOpcode::DrawIndexIndirectMulti:
    case PM4ItOpcode::DrawIndexIndirectCountMulti:
        break;
    default:
        return ExecutorDepthPrepassAction::Draw;
    }
    const bool skip_prepass = ExecutorDepthPrepassElisionEnabled();
    const bool skip_gbuffer = ExecutorGbufferElisionEnabled();
    if (!skip_prepass && !skip_gbuffer) {
        return ExecutorDepthPrepassAction::Draw;
    }
    auto& st = executor_depth_prepass_elision;
    const bool was_forced =
        st.forced && std::bit_cast<u32>(regs.depth_control) == std::bit_cast<u32>(st.forced_control);
    const DepthControl game = was_forced ? st.game_control : regs.depth_control;
    const auto& db = regs.depth_buffer;
    bool any_color = false;
    bool blended = false;
    bool scene_color = false;
    u32 colors = 0;
    for (u32 i = 0; i < NUM_COLOR_BUFFERS; ++i) {
        if (regs.color_target_mask.GetMask(i) == 0 || !regs.color_buffers[i]) {
            continue;
        }
        any_color = true;
        ++colors;
        blended |= regs.blend_control[i].enable != 0;
        scene_color |= regs.color_buffers[i].Pitch() >= 1280 &&
                       regs.color_buffers[i].Height() >= 704;
    }
    const bool depth_on = db.DepthValid() && game.depth_enable;
    const u64 depth = depth_on ? db.DepthAddress() : 0;
    const bool less = game.depth_func == CompareFunc::Less ||
                      game.depth_func == CompareFunc::LessEqual;
    bool force = false;
    if (depth_on && any_color && scene_color) {
        st.scene_depth = depth;
    }
    if (depth_on && depth == st.scene_depth && !regs.depth_render_control.depth_clear_enable) {
        if (skip_prepass && !any_color && game.depth_write_enable && less) {
            ++st.skipped;
            return ExecutorDepthPrepassAction::Skip;
        }
        if (skip_gbuffer && colors >= 2 && scene_color && !blended && !game.depth_write_enable &&
            !game.stencil_enable && (less || game.depth_func == CompareFunc::Equal)) {
            ++st.skipped;
            return ExecutorDepthPrepassAction::Skip;
        }
        force = skip_prepass && any_color && !blended && !game.depth_write_enable &&
                !game.stencil_enable && (less || game.depth_func == CompareFunc::Equal);
    }
    if (force) {
        DepthControl control = game;
        control.depth_write_enable = 1;
        if (control.depth_func == CompareFunc::Equal) {
            control.depth_func = CompareFunc::LessEqual;
        }
        ++st.forced_draws;
        if (was_forced &&
            std::bit_cast<u32>(control) == std::bit_cast<u32>(st.forced_control)) {
            return ExecutorDepthPrepassAction::Draw;
        }
        st.game_control = game;
        st.forced_control = control;
        st.forced = true;
        regs.depth_control = control;
        return ExecutorDepthPrepassAction::StateChanged;
    }
    if (was_forced) {
        st.forced = false;
        regs.depth_control = game;
        return ExecutorDepthPrepassAction::StateChanged;
    }
    st.forced = false;
    return ExecutorDepthPrepassAction::Draw;
}

bool ExecutorWriteFenceToCpuAddress(const char* op, void* address, u64 data, u32 num_bytes) {
    if (Libraries::VideoOut::ExecutorTryWriteVoLabelAlias(address, &data, num_bytes)) {
    if (ExecutorDma4TraceEnabled()) {
        const u64 raw = static_cast<u64>(reinterpret_cast<uintptr_t>(address));
        const u64 src = executor_dma4_trace_src.load(std::memory_order_relaxed);
        if (src != 0 && raw <= src && src < raw + num_bytes) {
            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                "[EXECUTOR_DMA4_TRACE] labelWrite op=%s address=0x%llx "
                                "bytes=%u data=0x%llx",
                                op, static_cast<unsigned long long>(raw), num_bytes,
                                static_cast<unsigned long long>(data));
        }
    }
        std::atomic_thread_fence(std::memory_order_release);
        if (ExecutorLiveGnmChecks()) {
            static u32 logged_alias_writes = 0;
            if (logged_alias_writes++ < 32) {
                __android_log_print(
                    ANDROID_LOG_INFO, "LSX4Native",
                    "[EXECUTOR_LIVE_PM4_FENCE_WRITE] op=%s kind=vo_label_alias raw=0x%llx "
                    "bytes=%u data=0x%llx",
                    op,
                    static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(address)),
                    num_bytes, static_cast<unsigned long long>(data));
            }
        }
        return true;
    }

    auto* memory = Core::Memory::Instance();
    if (memory && memory->TryWriteBacking(address, &data, num_bytes)) {
        std::atomic_thread_fence(std::memory_order_release);
        if (ExecutorLiveGnmChecks()) {
            static u32 logged_backing_writes = 0;
            if (logged_backing_writes++ < 64) {
                __android_log_print(
                    ANDROID_LOG_INFO, "LSX4Native",
                    "[EXECUTOR_LIVE_PM4_FENCE_WRITE] op=%s kind=memory_backing raw=0x%llx "
                    "bytes=%u data=0x%llx",
                    op,
                    static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(address)),
                    num_bytes, static_cast<unsigned long long>(data));
            }
        }
        return true;
    }

    const uintptr_t raw_addr = reinterpret_cast<uintptr_t>(address);
    if ((raw_addr >> 56) != 0 || raw_addr >= (1ull << 48)) {
        if (ExecutorLiveGnmChecks()) {
            static u32 logged_skips = 0;
            if (logged_skips++ < 32) {
                __android_log_print(
                    ANDROID_LOG_WARN, "LSX4Native",
                    "[EXECUTOR_LIVE_PM4_FENCE_WRITE_SKIP] op=%s raw=0x%llx bytes=%u data=0x%llx",
                    op,
                    static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(address)),
                    num_bytes, static_cast<unsigned long long>(data));
            }
        }
        return false;
    }

    std::memcpy(address, &data, num_bytes);
    std::atomic_thread_fence(std::memory_order_release);
    if (ExecutorLiveGnmChecks()) {
        static u32 logged_direct_writes = 0;
        if (logged_direct_writes++ < 32) {
            __android_log_print(
                ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_LIVE_PM4_FENCE_WRITE] op=%s kind=direct raw=0x%llx bytes=%u "
                "data=0x%llx",
                op, static_cast<unsigned long long>(raw_addr), num_bytes,
                static_cast<unsigned long long>(data));
        }
    }
    return true;
}

bool ExecutorDmaSrcIsMemory(DmaDataSrc src) {
    return src == DmaDataSrc::Memory || src == DmaDataSrc::MemoryUsingL2;
}

bool ExecutorDmaDstIsMemory(DmaDataDst dst) {
    return dst == DmaDataDst::Memory || dst == DmaDataDst::MemoryUsingL2;
}

bool ExecutorMirrorDmaDataToCpuBacking(const PM4DmaData& dma_data, const char* phase) {
    static const bool live_dma_cpu_mirror_enabled =
        ExecutorEnvFlag("EXECUTOR_ENABLE_LIVE_DMA_CPU_MIRROR");
    if (!live_dma_cpu_mirror_enabled) {
        return false;
    }

    if (!ExecutorDmaDstIsMemory(dma_data.dst_sel)) {
        static const bool trace_dma_mirror = std::getenv("EXECUTOR_TRACE_DMA_MIRROR") != nullptr;
        if (trace_dma_mirror && ExecutorLiveGnmChecks()) {
            __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                "[EXECUTOR_LIVE_DMA_MIRROR] phase=%s op=skip-dst srcSel=%u "
                                "dstSel=%u src=0x%llx dstLo=0x%x bytes=%u data=%08x",
                                phase, u32(dma_data.src_sel.Value()),
                                u32(dma_data.dst_sel.Value()),
                                static_cast<unsigned long long>(
                                    ExecutorDmaSrcIsMemory(dma_data.src_sel)
                                        ? dma_data.SrcAddress<VAddr>()
                                        : static_cast<VAddr>(0)),
                                dma_data.dst_addr_lo, dma_data.NumBytes(), dma_data.data);
        }
        return false;
    }

    const u32 num_bytes = dma_data.NumBytes();
    if (num_bytes == 0) {
        return false;
    }

    auto* memory = Core::Memory::Instance();
    const VAddr dst_addr = dma_data.DstAddress<VAddr>();
    if (!memory || !memory->IsValidMapping(dst_addr, num_bytes)) {
        if (ExecutorLiveGnmChecks()) {
            __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                "[EXECUTOR_LIVE_DMA_MIRROR] phase=%s op=miss-dst srcSel=%u dstSel=%u "
                                "dst=0x%llx bytes=%u",
                                phase, u32(dma_data.src_sel.Value()),
                                u32(dma_data.dst_sel.Value()),
                                static_cast<unsigned long long>(dst_addr), num_bytes);
        }
        return false;
    }

    std::vector<u8> data(num_bytes);
    const char* op = "unsupported";
    if (dma_data.src_sel == DmaDataSrc::Data) {
        op = "fill";
        for (u32 off = 0; off < num_bytes; off += sizeof(u32)) {
            const u32 chunk = std::min<u32>(sizeof(u32), num_bytes - off);
            std::memcpy(data.data() + off, &dma_data.data, chunk);
        }
    } else if (ExecutorDmaSrcIsMemory(dma_data.src_sel)) {
        const VAddr src_addr = dma_data.SrcAddress<VAddr>();
        op = "copy";
        if (!memory->IsValidMapping(src_addr, num_bytes)) {
            if (ExecutorLiveGnmChecks()) {
                __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                    "[EXECUTOR_LIVE_DMA_MIRROR] phase=%s op=miss-src src=0x%llx "
                                    "dst=0x%llx bytes=%u",
                                    phase, static_cast<unsigned long long>(src_addr),
                                    static_cast<unsigned long long>(dst_addr), num_bytes);
            }
            return false;
        }
        memory->CopySparseMemory(src_addr, data.data(), num_bytes);
    } else {
        if (ExecutorLiveGnmChecks()) {
            __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                "[EXECUTOR_LIVE_DMA_MIRROR] phase=%s op=skip-src srcSel=%u dst=0x%llx "
                                "bytes=%u",
                                phase, u32(dma_data.src_sel.Value()),
                                static_cast<unsigned long long>(dst_addr), num_bytes);
        }
        return false;
    }

    const bool wrote = memory->TryWriteBacking(std::bit_cast<void*>(dst_addr), data.data(), num_bytes);
    if (ExecutorLiveGnmChecks()) {
        u32 first = 0;
        if (!data.empty()) {
            std::memcpy(&first, data.data(), std::min<size_t>(sizeof(first), data.size()));
        }
        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                            "[EXECUTOR_LIVE_DMA_MIRROR] phase=%s op=%s wrote=%u srcSel=%u dstSel=%u "
                            "src=0x%llx dst=0x%llx bytes=%u first=%08x",
                            phase, op, wrote ? 1u : 0u, u32(dma_data.src_sel.Value()),
                            u32(dma_data.dst_sel.Value()),
                            static_cast<unsigned long long>(
                                ExecutorDmaSrcIsMemory(dma_data.src_sel)
                                    ? dma_data.SrcAddress<VAddr>()
                                    : static_cast<VAddr>(0)),
                            static_cast<unsigned long long>(dst_addr), num_bytes, first);
    }
    return wrote;
}

void ExecutorLogLiveDmaData(const PM4DmaData& dma_data, const char* phase, size_t off_dw,
                            bool mirrored, const char* decision) {
    if (!ExecutorLiveGnmChecks()) {
        return;
    }
    static u32 logged_dma = 0;
    if (logged_dma++ >= 96) {
        return;
    }
    const VAddr src_addr = ExecutorDmaSrcIsMemory(dma_data.src_sel) ? dma_data.SrcAddress<VAddr>() : 0;
    const VAddr dst_addr = ExecutorDmaDstIsMemory(dma_data.dst_sel) ? dma_data.DstAddress<VAddr>() : 0;
    __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                        "[EXECUTOR_LIVE_DMA_PACKET] phase=%s off=%zu decision=%s mirror=%u "
                        "srcSel=%u dstSel=%u src=0x%llx dst=0x%llx dstLo=0x%x bytes=%u data=%08x",
                        phase, off_dw, decision ? decision : "exec", mirrored ? 1u : 0u,
                        u32(dma_data.src_sel.Value()), u32(dma_data.dst_sel.Value()),
                        static_cast<unsigned long long>(src_addr),
                        static_cast<unsigned long long>(dst_addr), dma_data.dst_addr_lo,
                        dma_data.NumBytes(), dma_data.data);
}

void ExecutorLogMagicDmaPayload(const PM4DmaData& dma_data, const char* phase, size_t off_dw) {
    if (!ExecutorLiveGnmChecks() || dma_data.dst_addr_lo != 0x3022C ||
        !ExecutorDmaSrcIsMemory(dma_data.src_sel)) {
        return;
    }

    static u32 logged_magic = 0;
    if (logged_magic++ >= 16) {
        return;
    }

    auto* memory = Core::Memory::Instance();
    const VAddr src_addr = dma_data.SrcAddress<VAddr>();
    const u32 num_bytes = dma_data.NumBytes();
    const bool mapped = memory && num_bytes != 0 && memory->IsValidMapping(src_addr, num_bytes);
    std::array<u32, 8> words{};
    u32 nonzero_words = 0;
    if (mapped) {
        std::vector<u8> bytes(std::min<u32>(num_bytes, static_cast<u32>(words.size() * 4)));
        memory->CopySparseMemory(src_addr, bytes.data(), bytes.size());
        for (size_t i = 0; i < words.size() && (i * 4 + 4) <= bytes.size(); ++i) {
            std::memcpy(&words[i], bytes.data() + i * 4, sizeof(u32));
            if (words[i] != 0) {
                ++nonzero_words;
            }
        }
    }

    __android_log_print(
        ANDROID_LOG_INFO, "EXECUTOR",
        "[EXECUTOR_LIVE_DMA_MAGIC_PAYLOAD] phase=%s off=%zu src=0x%llx bytes=%u mapped=%u "
        "nonzeroWords=%u first=%08x %08x %08x %08x %08x %08x %08x %08x",
        phase, off_dw, static_cast<unsigned long long>(src_addr), num_bytes, mapped ? 1u : 0u,
        nonzero_words, words[0], words[1], words[2], words[3], words[4], words[5], words[6],
        words[7]);
}

struct ExecutorPm4LiveSummary {
    u32 packets{};
    u32 draws{};
    u32 dispatches{};
    u32 waits{};
    u32 dma{};
    u32 writes{};
    u32 set_context{};
    u32 set_sh{};
    u32 set_uconfig{};
    u32 indirect{};
    u32 events{};
    u32 wait_yields{};
    u32 last_opcode{};
    size_t last_off_dw{};
};
}

void ExecutorEopTraceHleSubmit(std::span<const u32> dcb, std::span<const u32> ccb,
                               const char* label, u32 workload, u32 cbpair) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }

    auto& state = ExecutorGetEopTraceState();
    state.hle_submits.fetch_add(1, std::memory_order_relaxed);
    const uintptr_t base = reinterpret_cast<uintptr_t>(dcb.data());
    const u32 dcb_dw = static_cast<u32>(dcb.size());
    ExecutorEopTraceRecord(ExecutorEopTraceStage::HleSubmit, base, dcb_dw, 0, workload, cbpair,
                           ccb.size(), label);

    std::size_t offset_dw = 0;
    bool saw_structured_irq_eop = false;
    while (offset_dw < dcb.size()) {
        const auto remaining = dcb.subspan(offset_dw);
        const auto* header = reinterpret_cast<const PM4Header*>(remaining.data());
        const u32 type = header->type.Value();
        u32 advance = 1;
        if (type == 0) {
            advance = header->type0.NumWords() + 1;
            if (advance == 0 || advance > remaining.size()) {
                break;
            }
        } else if (type == 3) {
            advance = header->type3.NumWords() + 1;
            if (advance == 0 || advance > remaining.size()) {
                break;
            }
            if (header->type3.opcode.Value() == PM4ItOpcode::EventWriteEop &&
                advance >= sizeof(PM4CmdEventWriteEop) / sizeof(u32)) {
                const auto* eop = reinterpret_cast<const PM4CmdEventWriteEop*>(header);
                state.hle_eops.fetch_add(1, std::memory_order_relaxed);
                saw_structured_irq_eop |= static_cast<u32>(eop->int_sel.Value()) != 0;
                ExecutorEopTraceRecord(
                    ExecutorEopTraceStage::HleEop, base, dcb_dw, static_cast<u32>(offset_dw),
                    static_cast<u32>(eop->int_sel.Value()),
                    static_cast<u32>(eop->data_sel.Value()),
                    reinterpret_cast<uintptr_t>(eop->Address<u32>()), label);
            }
        } else if (type != 2) {
            break;
        }
        offset_dw += advance;
    }

    if (!saw_structured_irq_eop) {
        for (std::size_t i = 0; i + 6 <= dcb.size(); ++i) {
            if (dcb[i] != 0xc0044700u || dcb[i + 1] != 0x00000504u || dcb[i + 2] != 0u ||
                dcb[i + 3] != 0x01000000u || dcb[i + 4] != 0u || dcb[i + 5] != 0u) {
                continue;
            }
            state.hle_eops.fetch_add(1, std::memory_order_relaxed);
            ExecutorEopTraceRecord(ExecutorEopTraceStage::HleEop, base, dcb_dw,
                                   static_cast<u32>(i), 1, 0, 0, "raw-unparsed-unity-irq");
            break;
        }
    }
}

void ExecutorEopTraceEqTrigger(u64 id, s64 eq) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    auto& state = ExecutorGetEopTraceState();
    state.eq_trigger.fetch_add(1, std::memory_order_relaxed);
    ExecutorEopTraceRecord(ExecutorEopTraceStage::EqTrigger, 0, 0, 0, static_cast<u32>(id), 0,
                           static_cast<u64>(eq));
}

void ExecutorEopTraceEqWait(bool entering, s64 eq, s32 result, u64 id, s16 filter) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    ExecutorEopTraceRecord(
        entering ? ExecutorEopTraceStage::EqWaitEnter : ExecutorEopTraceStage::EqWaitExit,
        static_cast<uintptr_t>(eq), 0, 0, static_cast<u32>(id),
        static_cast<u32>(static_cast<s32>(filter)), static_cast<u64>(static_cast<u32>(result)));
}

void ExecutorEopTraceSemSync(u32 operation, uintptr_t slot, uintptr_t native, s32 before,
                             s32 after, s32 result, u32 thread_kind) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }
    const auto stage = operation == 0   ? ExecutorEopTraceStage::SemWaitEnter
                       : operation == 1 ? ExecutorEopTraceStage::SemWaitExit
                                        : ExecutorEopTraceStage::SemPost;
    ExecutorEopTraceRecord(stage, slot, static_cast<u32>(before),
                           static_cast<u32>(after), static_cast<u32>(result), thread_kind,
                           static_cast<u64>(native));
}

void ExecutorEopTraceSubmitDonePulse(u64 pulse) {
    if (!ExecutorEopTraceEnabled()) {
        return;
    }

    auto& state = ExecutorGetEopTraceState();
    const u64 hle_submits = state.hle_submits.load(std::memory_order_relaxed);
    if (ExecutorEopTraceExplicitDumpEnabled() && hle_submits != 0 &&
        !state.explicit_dumped.exchange(true, std::memory_order_acq_rel)) {
        ExecutorEopTraceDump("explicit-marker", pulse);
    }

    if (hle_submits == 0 || state.parser_begin.load(std::memory_order_relaxed) == 0) {
        return;
    }
    const u64 previous_hle = state.pulse_last_hle.exchange(hle_submits, std::memory_order_relaxed);
    if (previous_hle != hle_submits) {
        state.stagnant_pulses.store(0, std::memory_order_relaxed);
        return;
    }
    const u32 stagnant = state.stagnant_pulses.fetch_add(1, std::memory_order_relaxed) + 1;
    const u64 age_us = ExecutorEopTraceGap(
        ExecutorEopTraceNowUs(state), state.last_progress_us.load(std::memory_order_relaxed));
    if (stagnant < 2 || age_us < 5'000'000) {
        return;
    }

    u64 dumped_epoch = state.auto_dump_hle_epoch.load(std::memory_order_relaxed);
    while (dumped_epoch != hle_submits) {
        if (state.auto_dump_hle_epoch.compare_exchange_weak(
                dumped_epoch, hle_submits, std::memory_order_acq_rel, std::memory_order_relaxed)) {
            ExecutorEopTraceDump("submitdone-stall", pulse);
            break;
        }
    }
}
#endif

#ifdef __ANDROID__
// Publication callbacks are issued by guest worker threads. Only wake the GPU
// command processor while it has a memory wait parked; otherwise notify_one()
// enters the bionic futex path for every guest memcpy without a consumer.
// Keep this out of Liverpool's layout because the runtime bridge and the
// renderer are built as separate archive boundaries on Android.
static std::atomic<u32> executor_active_parked_waits{};
#endif

static bool Pm4DescriptorCacheEnabled() {
#ifdef __ANDROID__
    static const bool enabled =
        !ExecutorEnvFlag("EXECUTOR_DISABLE_PM4_DESCRIPTOR_CACHE") &&
        ::access("/data/data/app.lsx4.android/files/lsx4-home/"
                 "run-bisect-disable-pm4-descriptor-cache",
                 F_OK) != 0;
    return enabled;
#else
    return true;
#endif
}

static std::span<const u32> NextPacket(std::span<const u32> span, size_t offset) {
    if (offset > span.size()) {
        LOG_ERROR(
            Lib_GnmDriver,
            ": packet length exceeds remaining submission size. Packet dword count={}, remaining "
            "submission dwords={}",
            offset, span.size());
        return {};
    }

    return span.subspan(offset);
}

Liverpool::Pm4LayoutKey Liverpool::MakePm4LayoutKey(
    Pm4Engine engine, std::span<const u32> stream) noexcept {
    // Only packet layout participates in this coarse key. Dynamic command
    // payload must not turn an otherwise reusable descriptor plan into a
    // cache miss. The key is deliberately not trusted: every header in a
    // candidate plan is validated before the plan can be used.
    const auto mix = [](u64 value) noexcept {
        value ^= value >> 30;
        value *= 0xbf58476d1ce4e5b9ULL;
        value ^= value >> 27;
        value *= 0x94d049bb133111ebULL;
        return value ^ (value >> 31);
    };
    const auto header_shape = [](const PM4Header& header) noexcept {
        const u32 type = header.type;
        if (type == 0) {
            return static_cast<u64>(type) |
                   (static_cast<u64>(header.type0.base.Value()) << 8) |
                   (static_cast<u64>(header.type0.NumWords()) << 24);
        }
        if (type == 3) {
            return static_cast<u64>(type) | (static_cast<u64>(header.type3.opcode.Value()) << 8) |
                   (static_cast<u64>(header.type3.NumWords()) << 24);
        }
        return static_cast<u64>(type);
    };

    constexpr u64 FormatTag = 0x504d344c41594f55ULL; // "PM4LAYOU"
    u64 coarse = mix(FormatTag ^ (static_cast<u64>(engine) << 56) ^
                     static_cast<u64>(stream.size()));
    if (!stream.empty()) {
        const auto& first = *reinterpret_cast<const PM4Header*>(stream.data());
        coarse ^= std::rotl(mix(header_shape(first)), 17);

        size_t second_offset = 1;
        if (first.type == 0) {
            const size_t packet_words = static_cast<size_t>(first.type0.NumWords()) + 1;
            second_offset = packet_words <= stream.size() ? packet_words : stream.size();
        } else if (first.type == 3) {
            const size_t packet_words = static_cast<size_t>(first.type3.NumWords()) + 1;
            second_offset = packet_words <= stream.size() ? packet_words : stream.size();
        }
        if (second_offset < stream.size()) {
            const auto& second =
                *reinterpret_cast<const PM4Header*>(stream.data() + second_offset);
            coarse ^= std::rotl(mix(header_shape(second)), 41);
        }
    }
    return {.coarse = coarse,
            .words = static_cast<u32>(stream.size()),
            .engine = engine};
}

std::shared_ptr<const Liverpool::Pm4DescriptorPlan> Liverpool::BuildPm4DescriptorPlan(
    const Pm4LayoutKey& key, std::span<const u32> stream, bool* malformed) {
    constexpr u32 MaxCacheableWords = 64 * 1024;
    constexpr u32 MaxCacheablePackets = 4096;
    if (malformed != nullptr) {
        *malformed = false;
    }
    if (stream.empty() || stream.size() != key.words ||
        stream.size() > MaxCacheableWords) {
        return {};
    }

    auto plan = std::make_shared<Pm4DescriptorPlan>();
    plan->key = key;
    plan->packets.reserve(std::min<std::size_t>(stream.size() / 2 + 1, 512));
    std::size_t offset = 0;
    while (offset < stream.size()) {
        const auto* header = reinterpret_cast<const PM4Header*>(stream.data() + offset);
        const u32 type = header->type;
        u32 packet_words = 1;
        u16 opcode = 0;
        if (type == 0) {
            const u64 expanded_words = static_cast<u64>(header->type0.NumWords()) + 1;
            if (expanded_words > stream.size() - offset) {
                if (malformed != nullptr) {
                    *malformed = true;
                }
                return {};
            }
            packet_words = static_cast<u32>(expanded_words);
        } else if (type == 3) {
            const u64 expanded_words = static_cast<u64>(header->type3.NumWords()) + 1;
            if (expanded_words > stream.size() - offset) {
                if (malformed != nullptr) {
                    *malformed = true;
                }
                return {};
            }
            packet_words = static_cast<u32>(expanded_words);
            opcode = static_cast<u16>(static_cast<PM4ItOpcode>(header->type3.opcode));
        } else if (type != 2) {
            if (malformed != nullptr) {
                *malformed = true;
            }
            return {};
        }
        if (plan->packets.size() == MaxCacheablePackets) {
            return {};
        }
        plan->packets.push_back({.offset_words = static_cast<u32>(offset),
                                 .packet_words = packet_words,
                                 .opcode = opcode,
                                 .type = static_cast<u8>(type)});
        offset += packet_words;
    }
    return plan;
}

bool Liverpool::ValidatePm4PacketDescriptor(
    const Pm4PacketDescriptor& descriptor, const std::size_t offset_words,
    const std::span<const u32> remaining_stream) noexcept {
    if (descriptor.offset_words != offset_words || remaining_stream.empty()) {
        return false;
    }

    const auto* header = reinterpret_cast<const PM4Header*>(remaining_stream.data());
    const u32 type = header->type;
    if (type != descriptor.type) {
        return false;
    }
    if (type == 0) {
        const u64 expanded_words = static_cast<u64>(header->type0.NumWords()) + 1;
        return expanded_words <= remaining_stream.size() &&
               descriptor.packet_words == expanded_words && descriptor.opcode == 0;
    }
    if (type == 2) {
        return descriptor.packet_words == 1 && descriptor.opcode == 0;
    }
    if (type != 3) {
        return false;
    }

    const u64 expanded_words = static_cast<u64>(header->type3.NumWords()) + 1;
    if (expanded_words > remaining_stream.size() ||
        descriptor.packet_words != expanded_words) {
        return false;
    }
    return descriptor.opcode ==
           static_cast<u16>(static_cast<PM4ItOpcode>(header->type3.opcode));
}

bool Liverpool::ValidatePm4DescriptorPlan(
    const Pm4DescriptorPlan& plan, const std::span<const u32> stream) noexcept {
    if (stream.empty() || plan.key.words != stream.size() || plan.packets.empty()) {
        return false;
    }

    std::size_t offset_words = 0;
    for (const auto& descriptor : plan.packets) {
        if (offset_words >= stream.size() ||
            !ValidatePm4PacketDescriptor(descriptor, offset_words,
                                         stream.subspan(offset_words))) {
            return false;
        }
        if (descriptor.packet_words > stream.size() - offset_words) {
            return false;
        }
        offset_words += descriptor.packet_words;
    }
    return offset_words == stream.size();
}

std::shared_ptr<const Liverpool::Pm4DescriptorPlan> Liverpool::CapturePm4DescriptorPlan(
    const Pm4LayoutKey& key, const std::span<const u32> stream, bool* malformed,
    bool* layout_mismatch, const bool allow_layout_replacement) {
    // Root submissions are captured by guest/HLE threads while the renderer
    // can concurrently update its own descriptor cache. Keep this small cache
    // thread-local: repeated layouts avoid allocation without a cross-thread
    // lock or a data race with the renderer cache.
    constexpr u32 CaptureCacheSets = 64;
    constexpr u32 CaptureCacheWays = 2;
    struct CaptureCache {
        std::array<Pm4DescriptorCacheLine, CaptureCacheSets * CaptureCacheWays> lines{};
        u64 clock{};
    };
    static thread_local CaptureCache cache{};

    if (malformed != nullptr) {
        *malformed = false;
    }
    if (layout_mismatch != nullptr) {
        *layout_mismatch = false;
    }
    const u32 set = static_cast<u32>(key.coarse) & (CaptureCacheSets - 1);
    const u32 first = set * CaptureCacheWays;
    Pm4DescriptorCacheLine* victim = &cache.lines[first];
    bool saw_layout_mismatch = false;
    ++cache.clock;
    for (u32 way = 0; way < CaptureCacheWays; ++way) {
        auto& line = cache.lines[first + way];
        if (line.plan && line.key == key && line.plan->key == key) {
            if (ValidatePm4DescriptorPlan(*line.plan, stream)) {
                line.last_use = cache.clock;
                return line.plan;
            }
            saw_layout_mismatch = true;
        }
        if (!line.plan || line.last_use < victim->last_use) {
            victim = &line;
        }
    }

    if (layout_mismatch != nullptr) {
        *layout_mismatch = saw_layout_mismatch;
    }
    auto plan = BuildPm4DescriptorPlan(key, stream, malformed);
    // A colliding layout from the first snapshot is provisional. SubmitGfx
    // recopies it immediately and only the structurally valid second snapshot
    // may replace an older cache line.
    if (plan && (!saw_layout_mismatch || allow_layout_replacement)) {
        victim->key = key;
        victim->plan = plan;
        victim->last_use = cache.clock;
    }
    return plan;
}

std::shared_ptr<const Liverpool::Pm4DescriptorPlan> Liverpool::FindPm4DescriptorPlan(
    const Pm4LayoutKey& key, std::span<const u32> stream) {
    if (!VideoCore::IsManagedVulkanDriverOptimization()) {
        return {};
    }
    const u32 set = static_cast<u32>(key.coarse) & (Pm4DescriptorCacheSets - 1);
    const u32 first = set * Pm4DescriptorCacheWays;
    ++pm4_descriptor_cache_clock_;
    pm4_descriptor_cache_bytes_not_hashed_ += static_cast<u64>(stream.size_bytes());
    const auto log_metrics = [&] {
#ifdef __ANDROID__
        const u64 lookups = pm4_descriptor_cache_hits_ + pm4_descriptor_cache_misses_;
        if ((lookups & 4095) == 0 && lookups != 0) {
            __android_log_print(
                ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_PM4_DESCRIPTOR_CACHE] mode=layout-prevalidated-v3 lookups=%llu "
                "validatedHits=%llu misses=%llu inserts=%llu layoutRejects=%llu "
                "lookupBytes=%llu hitPct=%.1f",
                static_cast<unsigned long long>(lookups),
                static_cast<unsigned long long>(pm4_descriptor_cache_hits_),
                static_cast<unsigned long long>(pm4_descriptor_cache_misses_),
                static_cast<unsigned long long>(pm4_descriptor_cache_inserts_),
                static_cast<unsigned long long>(pm4_descriptor_cache_layout_mismatches_),
                static_cast<unsigned long long>(pm4_descriptor_cache_bytes_not_hashed_),
                100.0 * static_cast<double>(pm4_descriptor_cache_hits_) /
                    static_cast<double>(lookups));
        }
#endif
    };
    for (u32 way = 0; way < Pm4DescriptorCacheWays; ++way) {
        auto& line = pm4_descriptor_cache_[first + way];
        if (!line.plan || line.key != key || line.plan->key != key) {
            continue;
        }
        // The coarse key only selects a tiny candidate set. Validate the entire
        // immutable stream before the parser can commit any register or memory
        // side effect. Multiple layouts intentionally share a set/key, so a
        // rejected way must not hide a later exact match.
        if (!ValidatePm4DescriptorPlan(*line.plan, stream)) {
            ++pm4_descriptor_cache_layout_mismatches_;
            continue;
        }
        line.last_use = pm4_descriptor_cache_clock_;
        ++pm4_descriptor_cache_hits_;
        VideoCore::RecordVulkanPm4Plan(true);
        log_metrics();
        return line.plan;
    }
    ++pm4_descriptor_cache_misses_;
    VideoCore::RecordVulkanPm4Plan(false);
    log_metrics();
    return {};
}

bool Liverpool::AdmitPm4DescriptorPlanBuild(
    const Pm4LayoutKey& key) noexcept {
    if (!VideoCore::IsManagedVulkanDriverOptimization()) {
        return false;
    }
    const u32 index = static_cast<u32>(key.coarse ^ (key.coarse >> 32) ^ key.words ^
                                       (static_cast<u64>(key.engine) << 24)) &
                      (Pm4DescriptorAdmissionLines - 1);
    auto& line = pm4_descriptor_admission_[index];
    if (line.occupied && line.key == key) {
        return true;
    }
    line.key = key;
    line.occupied = true;
    return false;
}

void Liverpool::RememberPm4DescriptorPlan(std::shared_ptr<const Pm4DescriptorPlan> plan) {
    if (!VideoCore::IsManagedVulkanDriverOptimization() ||
        !plan || plan->packets.empty()) {
        return;
    }
    const auto& key = plan->key;
    const u32 set = static_cast<u32>(key.coarse) & (Pm4DescriptorCacheSets - 1);
    const u32 first = set * Pm4DescriptorCacheWays;
    Pm4DescriptorCacheLine* victim = &pm4_descriptor_cache_[first];
    for (u32 way = 0; way < Pm4DescriptorCacheWays; ++way) {
        auto& line = pm4_descriptor_cache_[first + way];
        if (line.plan && line.key == key &&
            line.plan->packets.size() == plan->packets.size()) {
            const bool same_layout =
                std::equal(line.plan->packets.begin(), line.plan->packets.end(),
                           plan->packets.begin(), [](const Pm4PacketDescriptor& lhs,
                                                    const Pm4PacketDescriptor& rhs) {
                               return lhs.offset_words == rhs.offset_words &&
                                      lhs.packet_words == rhs.packet_words &&
                                      lhs.opcode == rhs.opcode && lhs.type == rhs.type;
                           });
            if (same_layout) {
                line.last_use = ++pm4_descriptor_cache_clock_;
                return;
            }
        }
        if (!line.plan || line.last_use < victim->last_use) {
            victim = &line;
        }
    }
    victim->key = key;
    victim->plan = std::move(plan);
    victim->last_use = ++pm4_descriptor_cache_clock_;
    ++pm4_descriptor_cache_inserts_;
}

bool Liverpool::CopyIndirectAtEncounter(Pm4Engine engine, VAddr address, u32 num_words,
                                        std::vector<u32>& owned,
                                        const Pm4SubmissionStatePtr& state,
                                        const u32 depth) const {
    constexpr VAddr GpuAddressLimit = 1ULL << 40;
    constexpr u32 MaxIbWords = (1u << 20) - 1;
    constexpr u64 MaxSubmissionWords = 512_MB / sizeof(u32);
    constexpr u32 MaxSubmissionNodes = 65536;

    const char* const engine_name = [engine] {
        switch (engine) {
        case Pm4Engine::Graphics:
            return "gfx";
        case Pm4Engine::Constant:
            return "ce";
        case Pm4Engine::Compute:
            return "compute";
        }
        return "unknown";
    }();
    const auto fail = [&](const char* reason) {
        if (state) {
            state->abort = true;
        }
        LOG_ERROR(Lib_GnmDriver,
                  "Rejecting nested PM4 IB: engine={}, reason={}, address={:#x}, words={}",
                  engine_name, reason, address, num_words);
#ifdef __ANDROID__
        __android_log_print(ANDROID_LOG_ERROR, "LSX4Native",
                            "[EXECUTOR_PM4_IB_REJECTED] engine=%s reason=%s addr=0x%llx words=%u",
                            engine_name, reason, static_cast<unsigned long long>(address),
                            num_words);
#endif
        owned.clear();
        return false;
    };

    if (!state) {
        return fail("missing-state");
    }
    if (address == 0 || (address & (alignof(u32) - 1)) != 0 || num_words == 0 ||
        num_words > MaxIbWords) {
        return fail("invalid-range");
    }
    const u64 num_bytes = u64{num_words} * sizeof(u32);
    if (address >= GpuAddressLimit || num_bytes > GpuAddressLimit - address) {
        return fail("outside-gpu-va");
    }
    const Pm4SnapshotKey key{address, num_words, engine};
    auto submit_snapshot = state->submit_snapshots.find(key);
    const bool gpu_modified = rasterizer && rasterizer->IsMemoryGpuModified(address, num_bytes);
    if (submit_snapshot != state->submit_snapshots.end() && !gpu_modified) {
        owned = submit_snapshot->second;
#ifdef __ANDROID__
        Pm4DiffTrace::Indirect("encounter-snapshot",
                               ExecutorPm4DiffEngine(static_cast<u8>(engine)),
                               state->diff_submit_sequence, depth, address, owned,
                               gpu_modified, ExecutorPm4DiffAliasEpoch(),
                               ExecutorPm4DiffWriteEpoch());
#endif
        return true;
    }
    const bool already_accounted = submit_snapshot != state->submit_snapshots.end();
    if (!already_accounted &&
        (state->copied_nodes >= MaxSubmissionNodes ||
         state->copied_words > MaxSubmissionWords - num_words)) {
        return fail("submission-budget");
    }

    if (!CopyGuestPm4Words(address, num_words, owned)) {
        return fail("unreadable");
    }
    if (!already_accounted) {
        state->copied_words += num_words;
        ++state->copied_nodes;
        state->submit_snapshots.emplace(key, owned);
    } else {
        submit_snapshot->second = owned;
    }
#ifdef __ANDROID__
    Pm4DiffTrace::Indirect("encounter-copy",
                           ExecutorPm4DiffEngine(static_cast<u8>(engine)),
                           state->diff_submit_sequence, depth, address, owned,
                           gpu_modified, ExecutorPm4DiffAliasEpoch(),
                           ExecutorPm4DiffWriteEpoch());
#endif
    return true;
}

bool Liverpool::CopyGuestPm4Words(const VAddr address, const u32 num_words,
                                  std::vector<u32>& owned) const {
    if (address == 0 || num_words == 0) {
        owned.clear();
        return false;
    }
    const u64 num_bytes = u64{num_words} * sizeof(u32);
    if (address > std::numeric_limits<VAddr>::max() - num_bytes) {
        owned.clear();
        return false;
    }

    auto* const memory = Core::Memory::Instance();
    if (memory == nullptr) {
        owned.clear();
        return false;
    }

    // Guest command buffers commonly share a 4-KiB host page with an
    // unrelated GPU-written range. Reading the guest VA directly then faults
    // the whole page and turns every sceGnmSubmit into a GPU->CPU readback.
    // Synchronize only the exact PM4 range, then copy through the physical
    // backing alias, which is not covered by the guest page protection.
    const bool gpu_modified =
        rasterizer != nullptr && rasterizer->IsMemoryGpuModified(address, num_bytes);
    const bool gpu_backing_synchronized =
        gpu_modified && rasterizer->ReadMemory(address, num_bytes);

    owned.resize(num_words);
#ifdef __ANDROID__
    if (memory->TryCopyBackingMemory(address, owned.data(), num_bytes)) {
        if (!VideoCore::IsExecutorLiveQuiet()) {
            static std::atomic<u64> backing_hits{0};
            const u64 hits =
                backing_hits.fetch_add(1, std::memory_order_relaxed) + 1;
            if ((hits & 4095u) == 0u) {
                __android_log_print(
                    ANDROID_LOG_INFO, "LSX4Native",
                    "[EXECUTOR_PM4_BACKING_SNAPSHOT] hits=%llu addr=0x%llx bytes=%llu "
                    "gpuSynchronized=%u",
                    static_cast<unsigned long long>(hits),
                    static_cast<unsigned long long>(address),
                    static_cast<unsigned long long>(num_bytes),
                    gpu_backing_synchronized ? 1u : 0u);
            }
        }
        return true;
    }

    // Executor-heap and sparse mappings do not expose a physical backing
    // alias. Preserve the original protected-VA path for those uncommon
    // command buffers.
    ExecutorPrepareGuestPm4Read(
        std::span<const u32>{reinterpret_cast<const u32*>(address), num_words});
#endif
    if (memory->TryCopyReadableMemory(address, owned.data(), num_bytes,
                                      gpu_backing_synchronized)) {
        return true;
    }
    owned.clear();
    return false;
}

bool Liverpool::RefreshRewindAtEncounter(VAddr logical_base, VAddr host_base,
                                          std::span<const u32> commands,
                                          std::vector<u32>& owned, bool& ready) const {
    ready = false;
    constexpr u32 Valid = 1u << 31;
    constexpr VAddr GpuAddressLimit = 1ULL << 40;
    const VAddr current = reinterpret_cast<VAddr>(commands.data());
    if (commands.size() < 2 || commands.size() > std::numeric_limits<u32>::max() ||
        current < host_base || (current - host_base) % sizeof(u32) != 0 ||
        (commands[0] >> 30) != 3 || ((commands[0] >> 8) & 0xff) != 0x59 ||
        ((commands[0] >> 16) & 0x3fff) != 0 || logical_base == 0 ||
        logical_base >= GpuAddressLimit || current - host_base >= GpuAddressLimit - logical_base) {
        return false;
    }
    const VAddr address = logical_base + (current - host_base);
    if ((address & (alignof(u32) - 1)) != 0 ||
        commands.size_bytes() > GpuAddressLimit - address) {
        return false;
    }
    const size_t offset = (current - host_base) / sizeof(u32);
    if (!owned.empty() &&
        (host_base != reinterpret_cast<VAddr>(owned.data()) || offset > owned.size() ||
         commands.size() > owned.size() - offset)) {
        return false;
    }

    // A submitted snapshot owns ordinary packets, but REWIND with valid=0 is
    // explicitly a later publication point. Poll the logical guest address,
    // not its immutable copy. Do not hold a memory lease across co_yield.
    std::vector<u32> published;
    if (!CopyGuestPm4Words(address, 2, published) || published.size() != 2 ||
        published[0] != commands[0]) {
        return false;
    }
    if ((published[1] & Valid) == 0) {
        return true;
    }
    std::atomic_thread_fence(std::memory_order_acquire);
    if (!owned.empty()) {
        // The producer can fill the suffix (including nested IB references)
        // before releasing valid. Refresh it transactionally; never execute
        // pre-publication bytes or write into guest command memory.
        if (!CopyGuestPm4Words(address, static_cast<u32>(commands.size()), published) ||
            published.size() != commands.size() || published[0] != commands[0] ||
            (published[1] & Valid) == 0) {
            return false;
        }
        std::copy(published.begin(), published.end(), owned.begin() + offset);
    }
    ready = true;
    return true;
}

static bool TestWaitRegMemValue(const PM4CmdWaitRegMem& wait_reg_mem, u32 value);
enum class ExecutorWaitValueSource : u8 {
    Unresolved,
    Always,
    Register,
    VoLabelAlias,
    MemoryBacking,
    MemoryReadable,
};

constexpr bool ExecutorWaitValueSourceIsManagedMemory(
    const ExecutorWaitValueSource source) {
    return source == ExecutorWaitValueSource::MemoryBacking ||
           source == ExecutorWaitValueSource::MemoryReadable;
}

#ifdef __ANDROID__
static ExecutorWaitValueSource ExecutorReadWaitRegMemValue(
    const PM4CmdWaitRegMem& wait_reg_mem, std::span<const u32> regs, u32* value);
static const char* ExecutorWaitValueSourceName(ExecutorWaitValueSource source);
#endif

void Liverpool::InvalidateIndirectSnapshotsForWrite(const Pm4SubmissionStatePtr& state,
                                                     VAddr address, u64 num_bytes) const {
    if (!state || num_bytes == 0 || address > std::numeric_limits<VAddr>::max() - num_bytes) {
        return;
    }

    const VAddr write_end = address + num_bytes;
    for (auto it = state->submit_snapshots.begin(); it != state->submit_snapshots.end();) {
        const auto& key = it->first;
        const u64 snapshot_bytes = u64{key.words} * sizeof(u32);
        if (key.address > std::numeric_limits<VAddr>::max() - snapshot_bytes) {
            it = state->submit_snapshots.erase(it);
            continue;
        }
        const VAddr snapshot_end = key.address + snapshot_bytes;
        if (address < snapshot_end && key.address < write_end) {
            it = state->submit_snapshots.erase(it);
        } else {
            ++it;
        }
    }
#ifdef __ANDROID__
    // Completion writes are restricted to 4/8 bytes. Only buckets beginning
    // at most seven bytes before the modified range can overlap it.
    const VAddr earliest_completion =
        address >= (sizeof(u64) - 1) ? address - (sizeof(u64) - 1) : 0;
    for (auto it = state->completion_writes.lower_bound(earliest_completion);
         it != state->completion_writes.end() && it->first < write_end;) {
        auto& writes = it->second;
        std::erase_if(writes, [&](const auto& write) {
            if (write.address > std::numeric_limits<VAddr>::max() - write.num_bytes) {
                return true;
            }
            const VAddr completion_end = write.address + write.num_bytes;
            return address < completion_end && write.address < write_end;
        });
        if (writes.empty()) {
            it = state->completion_writes.erase(it);
        } else {
            ++it;
        }
    }
#endif

}

#ifdef __ANDROID__
void Liverpool::RecordCompletionWriteForExecutor(const Pm4SubmissionStatePtr& state,
                                                  Pm4Engine engine, VAddr address, u64 value,
                                                  u32 num_bytes, u64 gpu_tick) {
    if (!ExecutorEopWaitBatchingV2() || !state || address == 0 || gpu_tick == 0 ||
        (num_bytes != sizeof(u32) && num_bytes != sizeof(u64))) {
        return;
    }
    InvalidateIndirectSnapshotsForWrite(state, address, num_bytes);
    state->completion_writes[address].push_back(
        Pm4SubmissionState::CompletionWrite{address, value, gpu_tick, num_bytes, engine});
    const bool collect_readback_stats = VideoCore::IsReadbackOptimizationStatsEnabled();
    if (collect_readback_stats) {
        VideoCore::AccumulateReadbackOptimizationStats(
            VideoCore::ReadbackOptimizationStats{.sidecar_labels = 1});
    }
    constexpr u64 PageSize = 4_KB;
    const bool cpu_sidecar_only = ExecutorCpuSideCompletionLabels();
    static std::atomic<bool> sidecar_mode_logged{false};
    if (collect_readback_stats &&
        !sidecar_mode_logged.exchange(true, std::memory_order_relaxed)) {
        __android_log_print(
            ANDROID_LOG_INFO, "LSX4Native",
            "[EXECUTOR_COMPLETION_LABEL_SIDECAR] cpuOnly=%u pageProtection=%u",
            cpu_sidecar_only ? 1u : 0u, cpu_sidecar_only ? 0u : 1u);
    }
    {
        std::scoped_lock lock{executor_pending_completion_mutex};
        const ExecutorPendingCompletionWrite write{
            address, value, gpu_tick, num_bytes, engine};
        ++executor_pending_completion_writes[write];
        if (!cpu_sidecar_only) {
            ++executor_pending_completion_watched_writes[write];
            const VAddr first_page = Common::AlignDown(address, PageSize);
            const VAddr last_page =
                Common::AlignDown(address + num_bytes - 1, PageSize);
            for (VAddr page = first_page;; page += PageSize) {
                if (rasterizer->IsMapped(page, PageSize)) {
                    auto& refs = executor_pending_completion_page_refs[page];
                    if (refs++ == 0) {
                        rasterizer->TrackPendingCompletionRead(page, PageSize);
                    }
                }
                if (page == last_page) {
                    break;
                }
            }
        }
    }
}

void Liverpool::CompletePendingCompletionWriteForExecutor(VAddr address, u64 value,
                                                          Pm4Engine engine, u32 num_bytes,
                                                          u64 gpu_tick) {
    // A managed toggle may be switched off while an already queued retirement
    // callback is in flight. Always drain recorded sidecar state so watched
    // pages and completion references cannot leak across the A/B transition.
    if (address == 0 || gpu_tick == 0) {
        return;
    }
    constexpr u64 PageSize = 4_KB;
    std::vector<VAddr> pages_to_untrack;
    {
        std::scoped_lock lock{executor_pending_completion_mutex};
        const ExecutorPendingCompletionWrite key{address, value, gpu_tick, num_bytes, engine};
        const auto it = executor_pending_completion_writes.find(key);
        if (it != executor_pending_completion_writes.end() && --it->second == 0) {
            // Identical labels can share one tick and key. Retain the entry
            // and every page watcher until the last recorded write retires.
            u32 watched_refs = 0;
            if (const auto watched = executor_pending_completion_watched_writes.find(key);
                watched != executor_pending_completion_watched_writes.end()) {
                watched_refs = watched->second;
                executor_pending_completion_watched_writes.erase(watched);
            }
            if (watched_refs != 0) {
                const VAddr first_page = Common::AlignDown(it->first.address, PageSize);
                const VAddr last_page = Common::AlignDown(
                    it->first.address + it->first.num_bytes - 1, PageSize);
                for (VAddr page = first_page;; page += PageSize) {
                    auto refs = executor_pending_completion_page_refs.find(page);
                    if (refs != executor_pending_completion_page_refs.end()) {
                        ASSERT_MSG(
                            refs->second >= watched_refs,
                            "Pending completion page watcher underflow: refs={} completed={}",
                            refs->second, watched_refs);
                        refs->second -= watched_refs;
                        if (refs->second == 0) {
                            pages_to_untrack.push_back(page);
                            executor_pending_completion_page_refs.erase(refs);
                        }
                    }
                    if (page == last_page) {
                        break;
                    }
                }
            }
            executor_pending_completion_writes.erase(it);
        }
    }
    for (const VAddr page : pages_to_untrack) {
        rasterizer->UntrackPendingCompletionRead(page, PageSize);
    }
    NotifyMemoryPublicationForExecutor(address, num_bytes);
}

u64 Liverpool::ConsumeCompletionWaitForExecutor(const Pm4SubmissionStatePtr& state,
                                                 Pm4Engine engine,
                                                 const PM4CmdWaitRegMem& wait) {
    if (!state ||
        wait.mem_space.Value() != PM4CmdWaitRegMem::MemSpace::Memory) {
        return 0;
    }
    (void)engine;
    const VAddr address = reinterpret_cast<VAddr>(wait.Address<u32*>());
    const auto find_pending_write = [&](const VAddr candidate) -> std::pair<bool, u64> {
        if (candidate > std::numeric_limits<VAddr>::max() - sizeof(u64)) {
            return {false, 0};
        }
        u64 dependency_tick = 0;
        bool all_satisfy = true;
        {
            std::scoped_lock lock{executor_pending_completion_mutex};
            const VAddr first = candidate >= sizeof(u64) - 1
                                    ? candidate - (sizeof(u64) - 1) : 0;
            for (auto it = executor_pending_completion_writes.lower_bound(
                     ExecutorPendingCompletionWrite{first});
                 it != executor_pending_completion_writes.end() &&
                 it->first.address <= candidate + sizeof(u32) - 1; ++it) {
                const auto& pending = it->first;
                if (pending.address > std::numeric_limits<VAddr>::max() - pending.num_bytes) {
                    continue;
                }
                const u64 end = pending.address + pending.num_bytes;
                if (end <= candidate) {
                    continue;
                }
                dependency_tick = std::max(dependency_tick, pending.gpu_tick);
                const bool covers = pending.address <= candidate &&
                                    end >= candidate + sizeof(u32);
                const u32 value = covers
                    ? static_cast<u32>(pending.value >> ((candidate - pending.address) * 8)) : 0;
                all_satisfy &= covers && TestWaitRegMemValue(wait, value);
            }
        }
        if (dependency_tick == 0) {
            return {false, 0};
        }
        if (!all_satisfy) {
            // An older matching label cannot satisfy a wait past a later reset.
            // Publish conflicting writes before the caller reads CPU backing.
            // This exact-range fallback leaves unrelated GPU work pipelined.
            (void)ResolvePendingCompletionReadForExecutor(candidate, sizeof(u32));
            return {true, 0};
        }
        return {true, dependency_tick};
    };

    // Submission history is not current memory: the CPU may have reset or
    // recycled a label after it retired. Only outstanding publications can
    // authorize a GPU-only dependency; otherwise read the real backing value.
    state->completion_writes.erase(address);
    if (const auto [found, tick] = find_pending_write(address); found) {
        return tick;
    }

    // Preserve the allocation-free exact-address path. Physical/virtual
    // identity resolution is needed only when the exact pending lookup misses.
    auto* const memory = Core::Memory::Instance();
    std::vector<VAddr> aliases;
    if (memory == nullptr ||
        !memory->FindMappedBackingAliases(address, sizeof(u32), aliases)) {
        return 0;
    }
    for (const VAddr alias : aliases) {
        if (alias == address) {
            continue;
        }
        state->completion_writes.erase(alias);
        const auto [found, tick] = find_pending_write(alias);
        if (!found) {
            continue;
        }
        if (tick != 0 && VideoCore::IsReadbackOptimizationStatsEnabled()) {
            static std::atomic<u32> alias_hit_logs{0};
            if (alias_hit_logs.fetch_add(1, std::memory_order_relaxed) < 16) {
                __android_log_print(
                    ANDROID_LOG_INFO, "LSX4Native",
                    "[EXECUTOR_COMPLETION_ALIAS_HIT] physical=0x%llx alias=0x%llx tick=%llu",
                    static_cast<unsigned long long>(address),
                    static_cast<unsigned long long>(alias),
                    static_cast<unsigned long long>(tick));
            }
        }
        return tick;
    }
    return 0;
}

bool Liverpool::SynchronizeUntrackedMemoryWaitForExecutor(
    const PM4CmdWaitRegMem& wait, u32& value, const bool may_defer_gpu_publication,
    bool& gpu_publication_deferred) {
    gpu_publication_deferred = false;
    if (rasterizer == nullptr || IsRendererTerminal() ||
        wait.mem_space.Value() != PM4CmdWaitRegMem::MemSpace::Memory) {
        return false;
    }

    const VAddr address = reinterpret_cast<VAddr>(wait.Address<u32*>());

    const bool gpu_modified = rasterizer->IsMemoryGpuModified(address, sizeof(value));
    if (gpu_modified || !may_defer_gpu_publication) {
        FlushGpuCompletionBatchForExecutor(true, true);
    } else {
        auto& scheduler = rasterizer->GetScheduler();
        gpu_publication_deferred =
            executor_completion_flush_pending || scheduler.HasPendingWork();
    }
    if (gpu_modified) {
        rasterizer->ReadMemory(address, sizeof(value));
    }

    const auto source = ExecutorReadWaitRegMemValue(wait, regs.reg_array, &value);
    if (source == ExecutorWaitValueSource::Unresolved) {
        return false;
    }
    const bool resolved = TestWaitRegMemValue(wait, value);
    if (VideoCore::IsReadbackOptimizationStatsEnabled()) {
        static std::atomic<u32> log_budget{0};
        const u32 ordinal = log_budget.fetch_add(1, std::memory_order_relaxed);
        if (ordinal < 32 || (ordinal != 0 && (ordinal & (ordinal - 1)) == 0)) {
            __android_log_print(
                ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_UNTRACKED_MEMORY_WAIT_SYNC] n=%u addr=0x%llx value=0x%x ref=0x%x "
                "mask=0x%x source=%s gpuModified=%u resolved=%u",
                ordinal + 1, static_cast<unsigned long long>(address), value, wait.ref, wait.mask,
                ExecutorWaitValueSourceName(source), gpu_modified ? 1u : 0u,
                resolved ? 1u : 0u);
        }
    }
    return resolved;
}
#endif

static bool ExecutorSmallDmaCopyNoDrainEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled = Common::TitleScopedOptimizationMarkerEnabled(
        "run-enable-small-dma-copy-no-drain-ab");
    return enabled;
#else
    return false;
#endif
}

bool Liverpool::ExecutorSmallDmaCopyWithoutHostDrain(const void* header,
                                                     const size_t packet_words) {
#ifdef __ANDROID__
    if (!ExecutorSmallDmaCopyNoDrainEnabled() || rasterizer == nullptr || IsRendererTerminal() ||
        packet_words != sizeof(PM4DmaData) / sizeof(u32) ||
        Common::GetCpuTuningPolicy().accurate_dma_timing != 0) {
        return false;
    }
    const auto& dma = *reinterpret_cast<const PM4DmaData*>(header);
    const bool src_memory = dma.src_sel.Value() == DmaDataSrc::Memory ||
                            dma.src_sel.Value() == DmaDataSrc::MemoryUsingL2;
    const bool dst_memory = dma.dst_sel.Value() == DmaDataDst::Memory ||
                            dma.dst_sel.Value() == DmaDataDst::MemoryUsingL2;
    const u32 bytes = dma.NumBytes();
    if (!src_memory || !dst_memory || bytes == 0 || bytes > 64) {
        return false;
    }
    const VAddr src = dma.SrcAddress<VAddr>();
    const VAddr dst = dma.DstAddress<VAddr>();
    constexpr VAddr MaxAddress = std::numeric_limits<VAddr>::max();
    if (src > MaxAddress - bytes || dst > MaxAddress - bytes) {
        return false;
    }
    {
        // A label still owed to the destination keeps the full ordering barrier.
        std::scoped_lock lock{executor_pending_completion_mutex};
        for (const auto& [write, refs] : executor_pending_completion_writes) {
            (void)refs;
            if (write.address > MaxAddress - write.num_bytes) {
                continue;
            }
            if (dst < write.address + write.num_bytes && write.address < dst + bytes) {
                return false;
            }
        }
    }
    // CopyBuffer picks the CPU copy from the page tracker. Keep the drain when
    // the exact ledger knows a GPU write the tracker has not published yet, or
    // when a readback into either side is still in flight.
    auto& buffer_cache = rasterizer->GetBufferCache();
    const auto unpublished_gpu_write = [&](const VAddr address) {
        return buffer_cache.IsRegionGpuModifiedExact(address, bytes) &&
               !buffer_cache.IsRegionGpuModified(address, bytes);
    };
    if (unpublished_gpu_write(src) || unpublished_gpu_write(dst) ||
        buffer_cache.HasPendingReadbackOverlap(src, bytes) ||
        buffer_cache.HasPendingReadbackOverlap(dst, bytes)) {
        return false;
    }
    // Only labels owed to the source bytes are awaited; the dependency stays
    // pending for the next host packet.
    (void)ResolvePendingCompletionReadForExecutor(src, bytes);
    static std::atomic<u64> copies{};
    const u64 count = copies.fetch_add(1, std::memory_order_relaxed) + 1;
    if ((count & 1023u) == 1u) {
        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                            "[EXECUTOR_SMALL_DMA_NO_DRAIN] count=%llu bytes=%u "
                            "dependencyRetained=1",
                            static_cast<unsigned long long>(count), bytes);
    }
    return true;
#else
    (void)header;
    (void)packet_words;
    return false;
#endif
}

bool Liverpool::ResolvePendingCompletionReadForExecutor(VAddr address, u64 size) {
#ifdef __ANDROID__
    if (size == 0 ||
        address > std::numeric_limits<VAddr>::max() - size) {
        return false;
    }

    constexpr u64 PageSize = 4_KB;
    const VAddr read_end = address + size;
    const VAddr first_read_page = Common::AlignDown(address, PageSize);
    const VAddr last_read_page = Common::AlignDown(read_end - 1, PageSize);
    u64 dependency_tick = 0;
    u64 page_dependency_tick = 0;
    {
        std::scoped_lock lock{executor_pending_completion_mutex};
        for (const auto& [write, refs] : executor_pending_completion_writes) {
            (void)refs;
            if (write.address > std::numeric_limits<VAddr>::max() - write.num_bytes) {
                continue;
            }
            const VAddr write_end = write.address + write.num_bytes;
            if (address < write_end && write.address < read_end) {
                dependency_tick = std::max(dependency_tick, write.gpu_tick);
            }
            const VAddr first_write_page = Common::AlignDown(write.address, PageSize);
            const VAddr last_write_page =
                Common::AlignDown(write_end - 1, PageSize);
            if (first_read_page <= last_write_page &&
                first_write_page <= last_read_page) {
                page_dependency_tick =
                    std::max(page_dependency_tick, write.gpu_tick);
            }
        }
    }
    const bool collect_readback_stats = VideoCore::IsReadbackOptimizationStatsEnabled();
    if (collect_readback_stats && dependency_tick == 0 && page_dependency_tick != 0 &&
        size < PageSize) {
        static std::atomic<u64> precise_waits_avoided{0};
        const u64 avoided =
            precise_waits_avoided.fetch_add(1, std::memory_order_relaxed) + 1;
        if (avoided <= 32 || (avoided & (avoided - 1)) == 0) {
            __android_log_print(
                ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_PENDING_COMPLETION_PRECISE] avoided=%llu "
                "addr=0x%llx bytes=%llu pageTick=%llu",
                static_cast<unsigned long long>(avoided),
                static_cast<unsigned long long>(address),
                static_cast<unsigned long long>(size),
                static_cast<unsigned long long>(page_dependency_tick));
        }
    }
    if (dependency_tick == 0 || rasterizer == nullptr || IsRendererTerminal()) {
        return false;
    }

    SendCommand<true>([this, dependency_tick, collect_readback_stats] {
        if (rasterizer == nullptr || IsRendererTerminal()) {
            return;
        }
        auto& scheduler = rasterizer->GetScheduler();
        FlushGpuCompletionBatchForExecutor(true, true);
        const auto wait_start = collect_readback_stats ? std::chrono::steady_clock::now()
                                                       : std::chrono::steady_clock::time_point{};
        // The retirement runner performs the only Vulkan timeline wait and
        // publishes the CPU-side label before this condition is released.
        scheduler.WaitRetirement(dependency_tick);
        if (collect_readback_stats) {
            const u64 wait_ns = static_cast<u64>(
                std::chrono::duration_cast<std::chrono::nanoseconds>(
                    std::chrono::steady_clock::now() - wait_start)
                    .count());
            VideoCore::AccumulateReadbackOptimizationStats(
                VideoCore::ReadbackOptimizationStats{
                    .cpu_wait_ns = wait_ns,
                    .sidecar_waits = 1,
                });
        }
    });
    if (collect_readback_stats) {
        const u64 read_flush_ordinal =
            executor_pending_read_flushes.fetch_add(1, std::memory_order_relaxed) + 1;
        if (read_flush_ordinal <= 32 ||
            (read_flush_ordinal & (read_flush_ordinal - 1)) == 0) {
            __android_log_print(
                ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_PENDING_COMPLETION_READ] n=%llu addr=0x%llx bytes=%llu tick=%llu "
                "action=flush_wait_retirement",
                static_cast<unsigned long long>(read_flush_ordinal),
                static_cast<unsigned long long>(address), static_cast<unsigned long long>(size),
                static_cast<unsigned long long>(dependency_tick));
        }
    }
    return true;
#else
    return false;
#endif
}

void Liverpool::NotifyMemoryPublicationForExecutor(VAddr address, u64 size) noexcept {
#ifdef __ANDROID__
    (void)address;
    if (size == 0 || executor_active_parked_waits.load(std::memory_order_acquire) == 0) {
        return;
    }
    executor_wait_event_generation.fetch_add(1, std::memory_order_release);
    gpu_wake_event.Notify();
#else
    (void)address;
    (void)size;
#endif
}

void Liverpool::SnapshotCpuIndirectGraph(Pm4Engine engine, std::span<const u32> stream,
                                         const Pm4SubmissionStatePtr& state, u32 depth) const {
    constexpr VAddr GpuAddressLimit = 1ULL << 40;
    constexpr u32 MaxIbWords = (1u << 20) - 1;
    constexpr u64 MaxSnapshotWords = 64_MB / sizeof(u32);
    constexpr u32 MaxSnapshotNodes = 8192;
    constexpr u32 MaxSnapshotDepth = 32;

    if (!state || depth > MaxSnapshotDepth) {
        return;
    }

    while (!stream.empty()) {
        const auto* header = reinterpret_cast<const PM4Header*>(stream.data());
        if (header->type == 2) {
            stream = stream.subspan(1);
            continue;
        }
        if (header->type != 3) {
            return;
        }

        const size_t packet_words = static_cast<size_t>(header->type3.NumWords()) + 1;
        if (packet_words == 0 || packet_words > stream.size()) {
            return;
        }

        const PM4ItOpcode opcode = header->type3.opcode;
        const bool is_graphics_ib =
            engine == Pm4Engine::Graphics && opcode == PM4ItOpcode::IndirectBuffer;
        const bool is_constant_ib =
            engine == Pm4Engine::Constant && opcode == PM4ItOpcode::IndirectBufferConst;
        const bool is_compute_ib =
            engine == Pm4Engine::Compute && opcode == PM4ItOpcode::IndirectBuffer;
        if ((is_graphics_ib || is_constant_ib || is_compute_ib) &&
            packet_words == sizeof(PM4CmdIndirectBuffer) / sizeof(u32)) {
            const auto* indirect = reinterpret_cast<const PM4CmdIndirectBuffer*>(header);
            const bool chain = indirect->chain.Value() != 0;
            const VAddr address = reinterpret_cast<VAddr>(indirect->Address<const u32>());
            const u32 num_words = indirect->ib_size.Value();
            const u64 num_bytes = u64{num_words} * sizeof(u32);
            const bool valid_range = address != 0 && (address & (alignof(u32) - 1)) == 0 &&
                                     num_words != 0 && num_words <= MaxIbWords &&
                                     address < GpuAddressLimit &&
                                     num_bytes <= GpuAddressLimit - address;
            if (valid_range) {
                const Pm4SnapshotKey key{address, num_words, engine};
                const bool gpu_modified_at_submit =
                    rasterizer && rasterizer->IsMemoryGpuModified(address, num_bytes);
                if (!state->submit_snapshots.contains(key) &&
                    !gpu_modified_at_submit && state->copied_nodes < MaxSnapshotNodes &&
                    state->copied_words <= MaxSnapshotWords - num_words) {
                    std::vector<u32> child;
                    if (CopyGuestPm4Words(address, num_words, child)) {
#ifdef __ANDROID__
                        Pm4DiffTrace::Indirect(
                            "submit-snapshot",
                            ExecutorPm4DiffEngine(static_cast<u8>(engine)),
                            state->diff_submit_sequence, depth + 1, address, child,
                            gpu_modified_at_submit, ExecutorPm4DiffAliasEpoch(),
                            ExecutorPm4DiffWriteEpoch());
#endif
                        state->copied_words += num_words;
                        ++state->copied_nodes;
                        auto [it, inserted] =
                            state->submit_snapshots.emplace(key, std::move(child));
                        if (inserted) {
                            SnapshotCpuIndirectGraph(engine, it->second, state, depth + 1);
                        }
                    }
                }
            }
            if (chain) {
                return;
            }
        }

        stream = stream.subspan(packet_words);
    }
}

static bool TestWaitRegMemValue(const PM4CmdWaitRegMem& wait_reg_mem, u32 value) {
    switch (wait_reg_mem.function.Value()) {
    case PM4CmdWaitRegMem::Function::Always:
        return true;
    case PM4CmdWaitRegMem::Function::LessThan:
        return (value & wait_reg_mem.mask) < wait_reg_mem.ref;
    case PM4CmdWaitRegMem::Function::LessThanEqual:
        return (value & wait_reg_mem.mask) <= wait_reg_mem.ref;
    case PM4CmdWaitRegMem::Function::Equal:
        return (value & wait_reg_mem.mask) == wait_reg_mem.ref;
    case PM4CmdWaitRegMem::Function::NotEqual:
        return (value & wait_reg_mem.mask) != wait_reg_mem.ref;
    case PM4CmdWaitRegMem::Function::GreaterThanEqual:
        return (value & wait_reg_mem.mask) >= wait_reg_mem.ref;
    case PM4CmdWaitRegMem::Function::GreaterThan:
        return (value & wait_reg_mem.mask) > wait_reg_mem.ref;
    case PM4CmdWaitRegMem::Function::Reserved:
    default:
        UNREACHABLE();
    }
}

static bool ValidateWaitRegMemPacket(const PM4CmdWaitRegMem& wait_reg_mem,
                                     const size_t packet_words, const size_t register_count,
                                     const bool require_me_engine) {
    if (packet_words != sizeof(PM4CmdWaitRegMem) / sizeof(u32) ||
        wait_reg_mem.function.Value() == PM4CmdWaitRegMem::Function::Reserved ||
        (require_me_engine &&
         wait_reg_mem.engine.Value() != PM4CmdWaitRegMem::Engine::Me)) {
        return false;
    }
    if (wait_reg_mem.function.Value() == PM4CmdWaitRegMem::Function::Always ||
        wait_reg_mem.mem_space.Value() == PM4CmdWaitRegMem::MemSpace::Memory) {
        return true;
    }
    return wait_reg_mem.Reg() < register_count;
}

static bool LooksLikeAndroidHostPointer(const void* address) {
#ifdef __ANDROID__
    const uintptr_t raw = reinterpret_cast<uintptr_t>(address);
    return (raw >> 56) != 0 || raw >= (1ull << 48);
#else
    return false;
#endif
}

#ifdef __ANDROID__
static const char* ExecutorWaitValueSourceName(const ExecutorWaitValueSource source) {
    switch (source) {
    case ExecutorWaitValueSource::Always:
        return "always";
    case ExecutorWaitValueSource::Register:
        return "register";
    case ExecutorWaitValueSource::VoLabelAlias:
        return "vo_label_alias";
    case ExecutorWaitValueSource::MemoryBacking:
        return "memory_backing";
    case ExecutorWaitValueSource::MemoryReadable:
        return "memory_readable";
    case ExecutorWaitValueSource::Unresolved:
    default:
        return "unresolved";
    }
}

static ExecutorWaitValueSource ExecutorReadManagedWaitValue(const VAddr address, u32* value) {
    if (address == 0 || value == nullptr) {
        return ExecutorWaitValueSource::Unresolved;
    }

    auto* memory = Core::Memory::Instance();
    if (memory == nullptr) {
        return ExecutorWaitValueSource::Unresolved;
    }
    const auto guard = memory->AcquireSnapshotReadGuard();
    if (memory->TryCopyBackingMemory(guard, address, value, sizeof(*value))) {
        return ExecutorWaitValueSource::MemoryBacking;
    }
    if (memory->TryCopyReadableMemory(guard, address, value, sizeof(*value))) {
        return ExecutorWaitValueSource::MemoryReadable;
    }
    return ExecutorWaitValueSource::Unresolved;
}

static ExecutorWaitValueSource ExecutorReadWaitRegMemValue(
    const PM4CmdWaitRegMem& wait_reg_mem, std::span<const u32> regs, u32* value) {
    if (!value) {
        return ExecutorWaitValueSource::Unresolved;
    }

    if (wait_reg_mem.function.Value() == PM4CmdWaitRegMem::Function::Reserved) {
        return ExecutorWaitValueSource::Unresolved;
    }
    if (wait_reg_mem.function.Value() == PM4CmdWaitRegMem::Function::Always) {
        *value = 0;
        return ExecutorWaitValueSource::Always;
    }

    if (wait_reg_mem.mem_space.Value() == PM4CmdWaitRegMem::MemSpace::Register) {
        if (wait_reg_mem.Reg() >= regs.size()) {
            return ExecutorWaitValueSource::Unresolved;
        }
        *value = regs[wait_reg_mem.Reg()];
        return ExecutorWaitValueSource::Register;
    }

    const u64* wait_addr = wait_reg_mem.Address<u64*>();
    if (Libraries::VideoOut::ExecutorTryReadVoLabelAlias(wait_addr, value)) {
        return ExecutorWaitValueSource::VoLabelAlias;
    }

    const VAddr addr = reinterpret_cast<VAddr>(wait_addr);
    return ExecutorReadManagedWaitValue(addr, value);
}
#else
bool ExecutorWriteFenceToCpuAddress(const char*, void* address, u64 data, u32 num_bytes) {
    std::memcpy(address, &data, num_bytes);
    return true;
}

static const char* ExecutorReadWaitRegMemValue(const PM4CmdWaitRegMem& wait_reg_mem,
                                               std::span<const u32> regs, u32* value) {
    if (!value) {
        return "invalid";
    }
    if (wait_reg_mem.mem_space.Value() == PM4CmdWaitRegMem::MemSpace::Register) {
        *value = regs[wait_reg_mem.Reg()];
        return "register";
    }
    *value = *wait_reg_mem.Address<u32*>();
    return "direct_memory";
}
#endif

Liverpool::Liverpool() {
    num_counter_pairs = Libraries::Kernel::sceKernelIsNeoMode() ? 16 : 8;
#ifdef __ANDROID__
    // Compute queue initialization can complete before the first patched flip.
    // Poll diagnostic requests before starting the consumer so those ASC
    // submissions are observable too.
    Pm4DiffTrace::PollRequestedResourceWriteWatchMarker();
    if (Pm4DiffTrace::ConsumeArmMarker()) {
        Pm4DiffTrace::Arm(Pm4DiffTrace::NextEpoch());
    }
#endif
    process_thread = std::jthread{std::bind_front(&Liverpool::Process, this)};
}

Liverpool::~Liverpool() {
    process_thread.request_stop();
    gpu_wake_event.Notify();
    submit_cv.notify_all();
    process_thread.join();
#ifdef __ANDROID__
    ClearParkedMemoryWaitsForExecutor();
#endif
}

bool Liverpool::IsRendererTerminal() const noexcept {
    return rasterizer != nullptr && rasterizer->IsDeviceTerminal();
}

void Liverpool::MarkRendererTerminal(const char* where) noexcept {
    if (rasterizer != nullptr) {
        rasterizer->MarkDeviceTerminal(vk::Result::eTimeout, where);
    }
    NotifyMemoryPublicationForExecutor(0, 1);
    // Termination is also a wake reason when no guest memory wait is armed.
    gpu_wake_event.Notify();
    std::scoped_lock submit_lock{submit_mutex};
    submit_cv.notify_all();
}

#ifdef __ANDROID__
u64 Liverpool::ArmGpuCompletionTickForExecutor() {
    auto& scheduler = rasterizer->GetScheduler();
    const u64 current_tick = scheduler.CurrentTick();
    ++executor_completion_point_count;
    if (scheduler.HasPendingWork()) {
        executor_completion_flush_pending = true;
        return current_tick;
    }
    return current_tick > 1 ? current_tick - 1 : 0;
}

void Liverpool::QueueGpuCompletionForExecutor(
    const u64 gpu_tick, Common::UniqueFunction<void>&& completion) {
    if (gpu_tick == 0) {
        completion();
        return;
    }
    if (executor_completion_batch_tick != 0 &&
        executor_completion_batch_tick != gpu_tick) {
        PublishGpuCompletionBatchForExecutor();
    }
    executor_completion_batch_tick = gpu_tick;
    executor_completion_batch.emplace_back(std::move(completion));
}

void Liverpool::QueueTypedGpuCompletionForExecutor(
    ExecutorGpuCompletionRecord completion) {
    ASSERT_MSG(ExecutorTypedGpuCompletionBatchEnabled(),
               "Typed GPU completion queued while candidate is disabled");
    if (completion.gpu_tick == 0) {
        ExecuteTypedGpuCompletionForExecutor(completion);
        return;
    }
    if (executor_completion_batch_tick != 0 &&
        executor_completion_batch_tick != completion.gpu_tick) {
        PublishGpuCompletionBatchForExecutor();
    }
    executor_completion_batch_tick = completion.gpu_tick;
    executor_typed_completion_batch.emplace_back(std::move(completion));

    static std::atomic<bool> proof_logged{};
    if (!proof_logged.exchange(true, std::memory_order_relaxed)) {
        __android_log_print(
            ANDROID_LOG_INFO, "LSX4Native",
            "[EXECUTOR_TYPED_GPU_COMPLETION] active=1 recordBytes=%zu uniqueFunctionBytes=%zu",
            sizeof(ExecutorGpuCompletionRecord), sizeof(Common::UniqueFunction<void>));
    }
}

void Liverpool::ExecuteTypedGpuCompletionForExecutor(
    const ExecutorGpuCompletionRecord& completion) {
    const auto write_completion = [&](const char* source, const Pm4Engine engine) {
        void* const address = reinterpret_cast<void*>(
            static_cast<uintptr_t>(completion.address));
        u64 value = completion.value;
        u32 num_bytes = 0;
        switch (static_cast<DataSelect>(completion.data_select)) {
        case DataSelect::None:
            return;
        case DataSelect::Data32Low:
            num_bytes = sizeof(u32);
            value = static_cast<u32>(value);
            break;
        case DataSelect::Data64:
            num_bytes = sizeof(u64);
            break;
        case DataSelect::GpuClock64:
            num_bytes = sizeof(u64);
            value = GetGpuClock64();
            break;
        case DataSelect::PerfCounter:
            num_bytes = sizeof(u64);
            value = GetGpuPerfCounter();
            break;
        default:
            UNREACHABLE_MSG("Typed GPU completion has unsupported data selector {}",
                            completion.data_select);
        }
        if (!ExecutorWriteFenceToCpuAddress(source, address, value, num_bytes)) {
            return;
        }
        if (completion.invalidate_snapshot && completion.state) {
            InvalidateIndirectSnapshotsForWrite(
                completion.state, completion.address, num_bytes);
        }
        CompletePendingCompletionWriteForExecutor(
            completion.address, value, engine, num_bytes,
            completion.gpu_tick);
    };

    switch (completion.kind) {
    case ExecutorGpuCompletionKind::GraphicsEos:
        write_completion("eos", Pm4Engine::Graphics);
        return;
    case ExecutorGpuCompletionKind::GraphicsEop: {
        write_completion("eop", Pm4Engine::Graphics);
        switch (static_cast<InterruptSelect>(completion.interrupt_select)) {
        case InterruptSelect::None:
            return;
        case InterruptSelect::IrqOnly:
            ASSERT(completion.data_select == static_cast<u32>(DataSelect::None));
            [[fallthrough]];
        case InterruptSelect::IrqWhenWriteConfirm:
            ExecutorEopTraceIrqSignal(
                completion.trace_dcb, completion.trace_dcb_dw,
                completion.trace_offset_dw, completion.interrupt_select,
                completion.data_select, completion.address);
            Platform::IrqC::Instance()->Signal(Platform::InterruptId::GfxEop);
            return;
        default:
            UNREACHABLE_MSG("Typed EOP completion has unsupported interrupt selector {}",
                            completion.interrupt_select);
        }
    }
    case ExecutorGpuCompletionKind::ComputeRelease:
        write_completion("release_mem", Pm4Engine::Compute);
        [[fallthrough]];
    case ExecutorGpuCompletionKind::ComputeIrq:
        switch (static_cast<InterruptSelect>(completion.interrupt_select)) {
        case InterruptSelect::None:
            return;
        case InterruptSelect::IrqUndocumented:
        case InterruptSelect::IrqWhenWriteConfirm:
            Platform::IrqC::Instance()->Signal(
                static_cast<Platform::InterruptId>(completion.pipe_id));
            return;
        default:
            UNREACHABLE_MSG("Typed RELEASE_MEM completion has unsupported interrupt selector {}",
                            completion.interrupt_select);
        }
    }
    UNREACHABLE();
}

void Liverpool::PublishTypedGpuCompletionBatchForExecutor() {
    if ((executor_typed_completion_batch.empty() &&
         executor_completion_batch.empty()) ||
        rasterizer == nullptr) {
        return;
    }
    const u64 gpu_tick = executor_completion_batch_tick;
    auto completions = std::move(executor_typed_completion_batch);
    executor_typed_completion_batch.clear();
    // Keep a fail-safe for any future completion producer that has not yet
    // been converted to the closed typed set.
    auto fallback_completions = std::move(executor_completion_batch);
    executor_completion_batch.clear();
    executor_completion_batch_tick = 0;
    const bool collect_readback_stats = VideoCore::IsReadbackOptimizationStatsEnabled();
    const auto queued_at = collect_readback_stats ? std::chrono::steady_clock::now()
                                                  : std::chrono::steady_clock::time_point{};
    rasterizer->GetScheduler().DeferPriorityOperationAt(
        gpu_tick,
        [this, gpu_tick, queued_at, collect_readback_stats,
         completions = std::move(completions),
         fallback_completions = std::move(fallback_completions)]() mutable {
            if (collect_readback_stats) {
                VideoCore::RecordReadbackTimelineRetirement(gpu_tick);
                VideoCore::AccumulateReadbackOptimizationStats(
                    VideoCore::ReadbackOptimizationStats{
                        .gpu_completion_ns = static_cast<u64>(
                            std::chrono::duration_cast<std::chrono::nanoseconds>(
                                std::chrono::steady_clock::now() - queued_at)
                                .count()),
                    });
            }
            for (const auto& completion : completions) {
                ExecuteTypedGpuCompletionForExecutor(completion);
            }
            for (auto& completion : fallback_completions) {
                completion();
            }
        });
}

void Liverpool::PublishGpuCompletionBatchForExecutor() {
    if (ExecutorTypedGpuCompletionBatchEnabled()) {
        PublishTypedGpuCompletionBatchForExecutor();
        return;
    }
    if (executor_completion_batch.empty() || rasterizer == nullptr) {
        return;
    }
    const u64 gpu_tick = executor_completion_batch_tick;
    auto completions = std::move(executor_completion_batch);
    executor_completion_batch.clear();
    executor_completion_batch_tick = 0;
    const bool collect_readback_stats = VideoCore::IsReadbackOptimizationStatsEnabled();
    const auto queued_at = collect_readback_stats ? std::chrono::steady_clock::now()
                                                  : std::chrono::steady_clock::time_point{};
    rasterizer->GetScheduler().DeferPriorityOperationAt(
        gpu_tick, [gpu_tick, queued_at, collect_readback_stats,
                   completions = std::move(completions)]() mutable {
            if (collect_readback_stats) {
                VideoCore::RecordReadbackTimelineRetirement(gpu_tick);
                VideoCore::AccumulateReadbackOptimizationStats(
                    VideoCore::ReadbackOptimizationStats{
                        .gpu_completion_ns = static_cast<u64>(
                            std::chrono::duration_cast<std::chrono::nanoseconds>(
                                std::chrono::steady_clock::now() - queued_at)
                                .count()),
                    });
            }
            for (auto& completion : completions) {
                completion();
            }
        });
}

// GPU barriers order commands on the device, but cannot order a parser-side
// CPU store or read. Carry each queue's logical wait across submissions and IBs
// until the next packet implemented through host memory consumes it.
static bool ExecutorGpuOnlyGdsFillEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled = Common::TitleScopedOptimizationMarkerEnabled(
        "run-enable-gpu-only-gds-fill-ab");
    return enabled;
#else
    return false;
#endif
}

static bool ExecutorGpuOnlyGdsFillPacket(const PM4Header* header, const size_t packet_words) {
    if (!ExecutorGpuOnlyGdsFillEnabled() || header == nullptr ||
        packet_words != sizeof(PM4DmaData) / sizeof(u32)) {
        return false;
    }
    const auto& dma = *reinterpret_cast<const PM4DmaData*>(header);
    // Only the immediate -> GDS route calls Buffer::Fill on the internal GPU
    // buffer without accessing guest backing. Memory destinations/sources may
    // use CPU mirrors or memcpy; they MUST retain the host completion boundary.
    // Immediate data and internal GDS do not access either guest L2 cache.
    // Accept only policy encodings 0/2 on this cache-independent route, never ATC,
    // volatile, PFP, address-space, RAW_WAIT or DIS_WC variants. CP_SYNC is
    // retained below as a queue-local completion dependency, not discarded.
    constexpr u32 GdsBytes = 64 * 1024;
    const u32 bytes = dma.NumBytes();
    const u32 control = std::bit_cast<std::array<u32, 7>>(dma)[1];
    const bool device_only =
        (control & ~0x84004000u) == 0x40100000u &&
        dma.src_sel.Value() == DmaDataSrc::Data && dma.dst_sel.Value() == DmaDataDst::Gds &&
        dma.engine.Value() == 0 &&
        dma.src_atc.Value() == 0 && dma.dst_atc.Value() == 0 &&
        dma.src_volatile.Value() == 0 && dma.dst_volatile.Value() == 0 &&
        (dma.src_cache_policy.Value() == 0 || dma.src_cache_policy.Value() == 2) &&
        (dma.dst_cache_policy.Value() == 0 || dma.dst_cache_policy.Value() == 2) &&
        dma.src_addr_hi == 0 && dma.dst_addr_hi == 0 &&
        dma.command == bytes && bytes != 0 && (bytes % 4) == 0 &&
        (dma.dst_addr_lo % 4) == 0 && dma.dst_addr_lo < GdsBytes &&
        bytes <= GdsBytes - dma.dst_addr_lo;
    return device_only;
}

// CP_SYNC stops ME processing until DMA completion. We may record pure GPU work
// behind the Vulkan dependency, but must retire it before ANY other packet,
// including WAIT_REG_MEM, IB fetch, NOP flip notifications and unknown commands.
// Keep this a closed set: adding a packet requires auditing its host side effects.
static bool ExecutorCanRecordAfterGdsCpSync(const PM4ItOpcode opcode) {
    switch (opcode) {
    case PM4ItOpcode::SetConfigReg:
    case PM4ItOpcode::SetContextReg:
    case PM4ItOpcode::SetShReg:
    case PM4ItOpcode::SetUconfigReg:
    case PM4ItOpcode::DrawIndex2:
    case PM4ItOpcode::DrawIndexAuto:
    case PM4ItOpcode::DispatchDirect:
        return true;
    default:
        return false;
    }
}

// The occlusion dump below writes a synthetic counter that never depends on GPU
// results. Under a pending WAIT_REG_MEM dependency the store is queued as a
// retirement operation at that same dependency tick instead of draining the GPU.
// The dependency itself is not consumed: the next real host packet still waits
// for it, and WaitRetirement covers this queued store as well.
static bool ExecutorDeferredOcclusionQueryDumpEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled = Common::TitleScopedOptimizationMarkerEnabled(
        "run-enable-deferred-query-dump-ab");
    return enabled;
#else
    return false;
#endif
}

// Immediate->GDS fills and GDS->memory copies are recorded entirely as Vulkan
// transfers with their own buffer barriers; no guest payload is stored or read
// on the parser thread. Like draws and dispatches they are ordered on the GPU,
// so they neither consume nor create a host completion dependency.
static bool ExecutorGpuGdsDmaEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled =
        Common::TitleScopedOptimizationMarkerEnabled("run-enable-gpu-gds-dma-ab") &&
        !ExecutorEnvFlag("EXECUTOR_ENABLE_LIVE_DMA_CPU_MIRROR");
    return enabled;
#else
    return false;
#endif
}

static bool ExecutorGpuGdsDmaPacket(const PM4Header* header, const size_t packet_words) {
    if (!ExecutorGpuGdsDmaEnabled() || header == nullptr ||
        packet_words != sizeof(PM4DmaData) / sizeof(u32) ||
        Common::GetCpuTuningPolicy().accurate_dma_timing != 0) {
        return false;
    }
    const auto& dma = *reinterpret_cast<const PM4DmaData*>(header);
    if (dma.engine.Value() != 0 || dma.NumBytes() == 0 || dma.dst_addr_lo == 0x3022C) {
        return false;
    }
    const bool fill_gds =
        dma.src_sel.Value() == DmaDataSrc::Data && dma.dst_sel.Value() == DmaDataDst::Gds;
    const bool gds_to_memory =
        dma.src_sel.Value() == DmaDataSrc::Gds &&
        (dma.dst_sel.Value() == DmaDataDst::Memory ||
         dma.dst_sel.Value() == DmaDataDst::MemoryUsingL2);
    return fill_gds || gds_to_memory;
}

static bool ExecutorInertRegisterDmaEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled = Common::TitleScopedOptimizationMarkerEnabled(
        "run-enable-inert-register-dma-host-order") &&
        !ExecutorEnvFlag("EXECUTOR_ENABLE_LIVE_DMA_CPU_MIRROR") && !ExecutorLiveGnmChecks();
    return enabled;
#else
    return false;
#endif
}

static bool ExecutorInertRegisterDmaPacket(const PM4Header* header, const size_t packet_words) {
    if (!ExecutorInertRegisterDmaEnabled() || header == nullptr ||
        packet_words != sizeof(PM4DmaData) / sizeof(u32)) {
        return false;
    }
    const auto& dma = *reinterpret_cast<const PM4DmaData*>(header);
    const auto words = std::bit_cast<std::array<u32, 7>>(dma);
    const u32 bytes = dma.NumBytes();
    // Existing graphics AND compute handlers ignore this register destination.
    // This exact observed variant has DIS_WC/DAS/DAIC, but neither CP_SYNC nor
    // RAW_WAIT. No payload access occurs with the CPU-mirror/live diagnostics
    // disabled. Retain the queue dependency for the next REAL host access;
    // do not turn a no-op into an unnecessary flush/retirement wait.
    const bool inert = words[0] == 0xc0055000u && words[1] == 0x60000000u &&
        dma.dst_addr_lo == 0x3022cu && dma.dst_addr_hi == 0 &&
        dma.src_addr_hi <= 0xffu && (dma.src_addr_hi != 0 || dma.src_addr_lo != 0) &&
        (dma.src_addr_lo % 4) == 0 && bytes != 0 && (bytes % 4) == 0 &&
        dma.command == (0x28200000u | bytes);
    if (inert) {
        static thread_local u64 admitted{};
        if ((++admitted & 65535u) == 1u) {
            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_INERT_REGISTER_DMA] admitted=%llu hostDependencyRetained=1",
                static_cast<unsigned long long>(admitted));
        }
    }
    return inert;
}

static bool ExecutorPm4UsesHostMemory(const PM4ItOpcode opcode, const PM4Header* header,
                                      const size_t packet_words, const bool compute) {
    switch (opcode) {
    case PM4ItOpcode::DmaData:
        return !ExecutorGpuOnlyGdsFillPacket(header, packet_words) &&
               !ExecutorGpuGdsDmaPacket(header, packet_words) &&
               !ExecutorInertRegisterDmaPacket(header, packet_words);
    case PM4ItOpcode::WriteData:
    case PM4ItOpcode::MemSemaphore:
    case PM4ItOpcode::CondExec:
    case PM4ItOpcode::Rewind:
    case PM4ItOpcode::IndirectBuffer:
    case PM4ItOpcode::IndirectBufferConst:
        return true;
    case PM4ItOpcode::EventWrite: {
        // Compute EVENT_WRITE is inert. Graphics flush/status events update only
        // parser state; only a pixel-pipe statistics dump writes guest memory.
        // Keep the dependency for the next actual host access instead of draining
        // the device at every non-memory event between draws.
        if (compute) {
            return false;
        }
        if (packet_words < sizeof(PM4CmdEventWrite) / sizeof(u32)) {
            return true;
        }
        const auto* event = reinterpret_cast<const PM4CmdEventWrite*>(header);
        return event->event_index.Value() == EventIndex::ZpassDone &&
               event->event_type.Value() == EventType::PixelPipeStatDump &&
               !ExecutorDeferredOcclusionQueryDumpEnabled();
    }
    default:
        return false;
    }
}

void Liverpool::OrderGpuWorkAfterCompletionForExecutor(const u64 gpu_tick, const u32 qid) {
    if (gpu_tick == 0 || rasterizer == nullptr || IsRendererTerminal()) {
        return;
    }
    ASSERT(qid < NumTotalQueues);
    auto& host_dependency = executor_pm4_host_completion_ticks[qid];
    host_dependency = std::max(host_dependency, gpu_tick);
    rasterizer->CompletionWaitBarrier(gpu_tick);
}

void Liverpool::RecordGpuOnlyGdsFillForExecutor(const PM4DmaData& dma, const u32 qid) {
    ASSERT(qid < NumTotalQueues);
    if (dma.cp_sync.Value() != 0) {
        const u64 fill_tick = ArmGpuCompletionTickForExecutor();
        OrderGpuWorkAfterCompletionForExecutor(fill_tick, qid);
        executor_pm4_gds_cp_sync_pending[qid] = fill_tick != 0;
    }
    static thread_local u64 admitted{};
    if ((++admitted & 1023u) == 1u) {
        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                            "[EXECUTOR_GPU_ONLY_GDS_FILL] admitted=%llu "
                            "hostDependencyRetained=1 previousGpuWritesOrdered=1 "
                            "cpSyncRetained=%u bytes=%u",
                            static_cast<unsigned long long>(admitted),
                            dma.cp_sync.Value(), dma.NumBytes());
    }
}

static bool ExecutorDependencyOnlyHostFlushEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled = Common::TitleScopedOptimizationMarkerEnabled(
        "run-enable-dependency-only-host-flush-ab");
    return enabled;
#else
    return false;
#endif
}

void Liverpool::SynchronizePm4HostAccessForExecutor(const u32 qid) {
    ASSERT(qid < NumTotalQueues);
    const u64 dependency_tick = executor_pm4_host_completion_ticks[qid];
    if (dependency_tick == 0 || rasterizer == nullptr || IsRendererTerminal()) {
        return;
    }
    // Publish the queued labels before waiting, including a label batch whose
    // Vulkan command buffer has already been submitted. Device completion alone
    // is insufficient: the guest backing must contain the retired CPU sidecar.
    if (ExecutorDependencyOnlyHostFlushEnabled() &&
        dependency_tick < rasterizer->GetScheduler().CurrentTick()) {
        // This dependency belongs to an already closed command buffer. Publish
        // every retained CPU sidecar, but do not also flush the newer buffer.
        // WaitRetirement still publishes any deferred submit containing the old
        // tick and waits for its callbacks, not merely for device completion.
        // Keep flush_pending: newer completions must retain their normal flush.
        PublishGpuCompletionBatchForExecutor();
        static thread_local u64 deferred_flushes{};
        if ((++deferred_flushes & 1023u) == 1u) {
            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                "[EXECUTOR_DEPENDENCY_ONLY_HOST_FLUSH] count=%llu "
                                "qid=%u dependency=%llu current=%llu",
                                static_cast<unsigned long long>(deferred_flushes), qid,
                                static_cast<unsigned long long>(dependency_tick),
                                static_cast<unsigned long long>(
                                    rasterizer->GetScheduler().CurrentTick()));
        }
    } else {
        FlushGpuCompletionBatchForExecutor(true, true);
    }
    rasterizer->GetScheduler().WaitRetirement(dependency_tick);
    executor_pm4_host_completion_ticks[qid] = 0;
    executor_pm4_gds_cp_sync_pending[qid] = false;
}

bool Liverpool::DeferOcclusionQueryDumpForExecutor(const Pm4SubmissionStatePtr& state,
                                                   u64* const results_base, const u64 value) {
    const u64 dependency_tick = executor_pm4_host_completion_ticks[0];
    if (!ExecutorDeferredOcclusionQueryDumpEnabled() || dependency_tick == 0 ||
        rasterizer == nullptr || IsRendererTerminal() || executor_pm4_gds_cp_sync_pending[0]) {
        return false;
    }
    const u32 pairs = num_counter_pairs;
    if (pairs != 0) {
        InvalidateIndirectSnapshotsForWrite(
            state, reinterpret_cast<VAddr>(results_base),
            (u64{pairs - 1} * 2 + 1) * sizeof(u64));
    }
    QueueGpuCompletionForExecutor(dependency_tick, [results_base, pairs, value] {
        for (u32 index = 0; index < pairs; ++index) {
            ExecutorWriteFenceToCpuAddress("zpass", results_base + u64{index} * 2, value,
                                           sizeof(u64));
        }
    });
    PublishGpuCompletionBatchForExecutor();
    static std::atomic<u64> deferred{};
    const u64 count = deferred.fetch_add(1, std::memory_order_relaxed) + 1;
    if ((count & 1023u) == 1u) {
        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                            "[EXECUTOR_DEFERRED_QUERY_DUMP] count=%llu dependency=%llu "
                            "current=%llu pairs=%u dependencyRetained=1",
                            static_cast<unsigned long long>(count),
                            static_cast<unsigned long long>(dependency_tick),
                            static_cast<unsigned long long>(
                                rasterizer->GetScheduler().CurrentTick()),
                            pairs);
    }
    return true;
}

static bool ExecutorCooperativePm4HostWaitEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled = [] {
        const bool requested = Common::TitleScopedOptimizationMarkerEnabled(
            "run-enable-cooperative-pm4-host-wait-ab");
        if (requested) {
            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                "[EXECUTOR_PM4_COOPERATIVE_WAIT] requested=1 "
                                "finalHostWaitPreserved=1 maxYields=8");
        }
        return requested;
    }();
    return enabled;
#else
    return false;
#endif
}

bool Liverpool::ShouldYieldPm4HostAccessForExecutor(const u32 qid, const bool publish) {
    if (!ExecutorCooperativePm4HostWaitEnabled()) {
        return false;
    }
    ASSERT(qid < NumTotalQueues);
    const u64 tick = executor_pm4_host_completion_ticks[qid];
    if (tick == 0 || rasterizer == nullptr || IsRendererTerminal()) {
        return false;
    }
    // A yield is useful only when another hardware queue has runnable work.
    // Do not spin on this queue or on a parked memory-wait cohort.
    const u64 other_ready = submit_ready_mask.load(std::memory_order_acquire) &
                            ~(u64{1} << qid) & ~executor_parked_memory_wait_mask;
    if (other_ready == 0) {
        return false;
    }
    if (publish) {
        FlushGpuCompletionBatchForExecutor(true, true);
    }
    const bool pending = rasterizer->GetScheduler().HasRetirementOperationsThrough(tick);
    if (pending) {
        static thread_local u64 yields{};
        if ((++yields & 1023u) == 1u) {
            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                "[EXECUTOR_PM4_COOPERATIVE_YIELD] count=%llu qid=%u "
                                "otherReady=0x%llx tick=%llu",
                                static_cast<unsigned long long>(yields), qid,
                                static_cast<unsigned long long>(other_ready),
                                static_cast<unsigned long long>(tick));
        }
    }
    // Never consume the dependency here. The original host-memory barrier is
    // still mandatory after resumption, even if all callbacks now appear done.
    return pending;
}

#if !defined(LSX4_PS5_DESKTOP_PATH)
static bool ExecutorParkedPm4HostWaitEnabled() {
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled = Common::TitleScopedOptimizationMarkerEnabled(
        "run-enable-parked-pm4-host-wait-ab");
    return enabled;
}

bool Liverpool::ParkPm4HostWaitForExecutor(const u32 qid) {
    if (!ExecutorParkedPm4HostWaitEnabled()) {
        return false;
    }
    ASSERT(qid < NumTotalQueues);
    const u64 tick = executor_pm4_host_completion_ticks[qid];
    if (tick == 0 || rasterizer == nullptr || IsRendererTerminal()) {
        return false;
    }
    // Submit and publish before yielding. No synthetic memory wait, callback
    // wake, or raw Liverpool capture is needed: the consumer polls between
    // runnable queues, and drains the oldest dependency only when all block.
    FlushGpuCompletionBatchForExecutor(true, true);
    if (!rasterizer->GetScheduler().HasRetirementOperationsThrough(tick)) {
        return false;
    }
    ASSERT(executor_parked_pm4_host_wait_ticks[qid] == 0);
    executor_parked_pm4_host_wait_ticks[qid] = tick;
    const u64 bit = u64{1} << qid;
    executor_parked_pm4_host_wait_mask |= bit;
    submit_ready_mask.fetch_and(~bit, std::memory_order_acq_rel);
    static thread_local u64 parks{};
    if ((++parks & 1023u) == 1u) {
        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                            "[EXECUTOR_PM4_HOST_PARK] count=%llu qid=%u tick=%llu "
                            "finalHostWaitPreserved=1",
                            static_cast<unsigned long long>(parks), qid,
                            static_cast<unsigned long long>(tick));
    }
    return true;
}

void Liverpool::ReleaseParkedPm4HostWaitForExecutor(const u32 qid) {
    ASSERT(qid < NumTotalQueues);
    executor_parked_pm4_host_wait_ticks[qid] = 0;
    executor_parked_pm4_host_wait_mask &= ~(u64{1} << qid);
    // Do not consume the real completion tick or CP_SYNC obligation here.
}

void Liverpool::RefreshParkedPm4HostWaitsForExecutor() {
    u64 blocked = executor_parked_pm4_host_wait_mask;
    while (blocked != 0 && rasterizer != nullptr && !IsRendererTerminal()) {
        const u32 qid = static_cast<u32>(std::countr_zero(blocked));
        const u64 bit = u64{1} << qid;
        blocked &= ~bit;
        const u64 tick = executor_parked_pm4_host_wait_ticks[qid];
        // Includes callbacks already popped from the runner's pending queue
        // but still executing. GPU timeline completion alone is not enough.
        if (rasterizer->GetScheduler().HasRetirementOperationsThrough(tick)) {
            continue;
        }
        ReleaseParkedPm4HostWaitForExecutor(qid);
        submit_ready_mask.fetch_or(bit, std::memory_order_release);
    }
}

void Liverpool::WaitOldestParkedPm4HostWaitForExecutor() {
    u64 blocked = executor_parked_pm4_host_wait_mask;
    u64 oldest = ~u64{0};
    while (blocked != 0) {
        const u32 qid = static_cast<u32>(std::countr_zero(blocked));
        blocked &= ~(u64{1} << qid);
        oldest = std::min(oldest, executor_parked_pm4_host_wait_ticks[qid]);
    }
    if (oldest != ~u64{0} && rasterizer != nullptr && !IsRendererTerminal()) {
        // No runnable queue remains. Use the existing callback-aware wait,
        // never a spin, invented completion, or wait-event lost-wake window.
        rasterizer->GetScheduler().WaitRetirement(oldest);
        RefreshParkedPm4HostWaitsForExecutor();
    }
}
#endif

// Diagnostic only: distinguish the host packet that consumes a GPU dependency.
// Keep the actual publication/wait body unchanged, including when tracing is off.
static bool ExecutorPm4HostWaitDiagnosticEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled = Common::TitleScopedOptimizationMarkerEnabled(
        "run-diagnostic-pm4-host-wait");
    return enabled;
#else
    return false;
#endif
}

// Identify which DMA subtypes actually consume the measured host waits before
// considering another asynchronous route. No guest addresses or payload reads.
static void ExecutorRecordPm4HostDmaShape(const PM4ItOpcode opcode, const PM4Header* header,
                                        const size_t packet_words, const bool compute) {
    if (!ExecutorPm4HostWaitDiagnosticEnabled() || opcode != PM4ItOpcode::DmaData ||
        header == nullptr || packet_words != sizeof(PM4DmaData) / sizeof(u32)) {
        return;
    }
    const auto& dma = *reinterpret_cast<const PM4DmaData*>(header);
    const u32 src = static_cast<u32>(dma.src_sel.Value());
    const u32 dst = static_cast<u32>(dma.dst_sel.Value());
    const u32 cp_sync = dma.cp_sync.Value();
    const u32 index = (compute ? 32u : 0u) + (src * 4u + dst) * 2u + cp_sync;
    struct Sample {
        u64 count{};
        u32 control_or{};
        u32 command_flags_or{};
        u32 min_bytes{};
        u32 max_bytes{};
    };
    static thread_local std::array<Sample, 64> samples{};
    auto& sample = samples[index];
    const u32 bytes = dma.NumBytes();
    sample.min_bytes = sample.count == 0 ? bytes : std::min(sample.min_bytes, bytes);
    sample.max_bytes = std::max(sample.max_bytes, bytes);
    sample.control_or |= reinterpret_cast<const u32*>(header)[1];
    sample.command_flags_or |= dma.command & ~0x1fffffu;
    if (++sample.count != 1 && (sample.count & 127u) != 0) {
        return;
    }
    __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                        "[EXECUTOR_PM4_HOST_DMA_SHAPE] engine=%s srcSel=%u dstSel=%u "
                        "cpSync=%u calls=%llu controlOr=0x%08x commandFlagsOr=0x%08x "
                        "minBytes=%u maxBytes=%u",
                        compute ? "compute" : "graphics", src, dst, cp_sync,
                        static_cast<unsigned long long>(sample.count), sample.control_or,
                        sample.command_flags_or, sample.min_bytes, sample.max_bytes);
}

// PatchFlipRequest injects exactly this WRITE_DATA (VideoOut buffer label := 1)
// before the PatchedFlip NOP, whose GfxFlip handler re-publishes the same busy
// value when it is absent. Draining the GPU first only delays a conservative
// "buffer busy" mark, so this one shape keeps the pending dependency for the
// next real host packet instead of consuming it here.
static bool ExecutorVoBusyLabelNoWaitEnabled() {
#if !defined(LSX4_PS5_DESKTOP_PATH)
    if (MemoryPatcher::g_game_serial.empty()) {
        return false;
    }
    static const bool enabled = Common::TitleScopedOptimizationMarkerEnabled(
        "run-enable-vo-busy-label-no-wait-ab");
    return enabled;
#else
    return false;
#endif
}

static bool ExecutorVoBusyLabelWritePacket(const PM4ItOpcode opcode, const PM4Header* header,
                                           const size_t packet_words,
                                           const Libraries::VideoOut::VideoOutPort* vo_port) {
    if (opcode != PM4ItOpcode::WriteData || header == nullptr || vo_port == nullptr ||
        packet_words != sizeof(PM4CmdWriteData) / sizeof(u32) + 1 ||
        !ExecutorVoBusyLabelNoWaitEnabled()) {
        return false;
    }
    const auto* write = reinterpret_cast<const PM4CmdWriteData*>(header);
    return write->raw == 0x500u && write->data[0] == 1u &&
           vo_port->IsVoLabel(write->Address<const u64*>());
}

// Bounded metadata only, AFTER retirement: identify the destinations that force
// host serialization without reading/writing guest backing or changing ownership.
static void ExecutorRecordPm4HostStoreShape(
    const PM4ItOpcode opcode, const PM4Header* header, const size_t packet_words,
    const bool compute, const Libraries::VideoOut::VideoOutPort* vo_port) {
    if (!ExecutorPm4HostWaitDiagnosticEnabled() || header == nullptr ||
        (opcode != PM4ItOpcode::WriteData && opcode != PM4ItOpcode::EventWrite) ||
        packet_words < 4 || packet_words > 0x4001u) {
        return;
    }
    const auto* words = reinterpret_cast<const u32*>(header);
    const bool query = opcode == PM4ItOpcode::EventWrite;
    if (query && (compute || packet_words != 4 ||
                  (words[1] & 0xf3fu) !=
                      ((static_cast<u32>(EventIndex::ZpassDone) << 8) |
                       static_cast<u32>(EventType::PixelPipeStatDump)))) {
        return;
    }
    const u64 address = u64{words[2]} | (u64{words[3]} << 32);
    const bool vo = vo_port && vo_port->IsVoLabel(reinterpret_cast<const u64*>(address));
    const u32 dst = query ? 0u : (words[1] >> 8) & 15u;
    const u32 one = query ? 0u : (words[1] >> 16) & 1u;
    const u32 bucket = (((compute ? 1u : 0u) * 2 + (query ? 1u : 0u)) * 2 +
                        (vo ? 1u : 0u)) * 32 + one * 16 + dst;
    struct Sample { u64 count{}; u64 first_address{}; u32 min_bytes{}; u32 max_bytes{}; };
    static thread_local std::array<Sample, 256> samples{};
    auto& sample = samples[bucket];
    const u32 bytes = query ? 0 : static_cast<u32>((packet_words - 4) * sizeof(u32));
    if (sample.count == 0) {
        sample.first_address = address;
        sample.min_bytes = bytes;
    }
    sample.min_bytes = std::min(sample.min_bytes, bytes);
    sample.max_bytes = std::max(sample.max_bytes, bytes);
    if (++sample.count > 4 && (sample.count & 127u) != 0) {
        return;
    }
    __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                        "[EXECUTOR_PM4_HOST_STORE_SHAPE] engine=%s kind=%s calls=%llu "
                        "voLabel=%u dstSel=%u oneAddress=%u control=0x%08x "
                        "address=0x%llx firstAddress=0x%llx minBytes=%u maxBytes=%u "
                        "firstData=0x%08x",
                        compute ? "compute" : "graphics", query ? "query" : "write",
                        static_cast<unsigned long long>(sample.count), vo ? 1u : 0u,
                        dst, one, words[1], static_cast<unsigned long long>(address),
                        static_cast<unsigned long long>(sample.first_address),
                        sample.min_bytes, sample.max_bytes,
                        !query && packet_words > 4 ? words[4] : 0u);
}

void Liverpool::SynchronizePm4HostPacketForExecutor(const u32 qid, const PM4ItOpcode opcode) {
    if (!ExecutorPm4HostWaitDiagnosticEnabled()) {
        SynchronizePm4HostAccessForExecutor(qid);
        return;
    }
    const auto started = std::chrono::steady_clock::now();
    SynchronizePm4HostAccessForExecutor(qid);
    const auto finished = std::chrono::steady_clock::now();
    struct Sample {
        u64 count{};
        u64 total_ns{};
        u64 max_ns{};
    };
    // Parser coroutines share their command thread. Thread-local storage avoids
    // locks and also keeps independent parser threads from racing diagnostic data.
    static thread_local std::array<Sample, 512> samples{};
    static thread_local u64 calls{};
    static thread_local auto window_start = started;
    const auto index = (qid == 0 ? 0u : 256u) + (static_cast<u32>(opcode) & 255u);
    auto& sample = samples[index];
    const u64 elapsed = static_cast<u64>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(finished - started).count());
    ++sample.count;
    sample.total_ns += elapsed;
    sample.max_ns = std::max(sample.max_ns, elapsed);
    if ((++calls & 255u) != 0 || finished - window_start < std::chrono::seconds{1}) {
        return;
    }
    const double window_ms =
        std::chrono::duration<double, std::milli>(finished - window_start).count();
    for (size_t i = 0; i < samples.size(); ++i) {
        const auto& value = samples[i];
        if (value.count != 0) {
            __android_log_print(
                ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_PM4_HOST_WAIT] engine=%s opcode=0x%02x calls=%llu "
                "waitMs=%.3f maxMs=%.3f windowMs=%.3f",
                i < 256 ? "graphics" : "compute", static_cast<unsigned>(i & 255u),
                static_cast<unsigned long long>(value.count), value.total_ns / 1'000'000.0,
                value.max_ns / 1'000'000.0, window_ms);
        }
    }
    samples = {};
    window_start = finished;
}

bool Liverpool::IsGpuThread() const noexcept {
#ifdef __ANDROID__
    const uintptr_t command_thread_token =
        gpu_command_thread_token.load(std::memory_order_acquire);
    if (command_thread_token != 0 &&
        command_thread_token == ExecutorCurrentThreadToken()) {
        if (!executor_gpu_thread_token_first_hit) {
            executor_gpu_thread_token_first_hit = true;
            __android_log_print(
                ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_GPU_THREAD_TOKEN] firstHit=1 ownerIdentity=1 "
                "signalAltStackStable=1 emulatedTlsLookup=0");
        }
        return true;
    }
    // The owner marker survives entry into the alternate signal stack without
    // confusing independent Liverpool instances. It remains the byte-for-byte
    // OFF control and fallback for callers outside the token-owned interval.
    if (gpu_command_thread_owner == this) {
        return true;
    }
    const int tid = gpu_command_tid.load(std::memory_order_acquire);
    return tid != 0 && tid == static_cast<int>(gettid());
#else
    return std::this_thread::get_id() == gpu_id;
#endif
}

void Liverpool::FlushGpuCompletionBatchForExecutor(bool force, bool synchronization_wait) {
    if (rasterizer == nullptr || (!force && !executor_completion_flush_pending)) {
        return;
    }
    PublishGpuCompletionBatchForExecutor();
    auto& scheduler = rasterizer->GetScheduler();
    if (!scheduler.HasPendingWork()) {
        executor_completion_flush_pending = false;
        return;
    }
    if (synchronization_wait && executor_completion_flush_pending) {
        ++executor_metrics_wait_flushes;
    }
    if (synchronization_wait && scheduler.HasPendingWork()) {
        const u64 publication_tick = scheduler.CurrentTick();
        scheduler.DeferPriorityOperationAt(
            publication_tick,
            [this] { NotifyMemoryPublicationForExecutor(0, 1); });
    }
    rasterizer->Flush();
    executor_completion_flush_pending = false;
    executor_deferred_submit_boundaries = 0;
}

void Liverpool::PublishGpuCompletionBeforeIdleForExecutor() {
    // A guest CPU can poll an EOP/EOS label without issuing another submit or
    // entering HLE. Before the consumer sleeps, publish work on which such a
    // completion depends. Retain batching while runnable guest work exists.
    // This only submits: the existing retired-tick callback still owns the
    // actual guest write/IRQ. Never synthesize a completion or wait for the GPU.
    if (rasterizer == nullptr || IsRendererTerminal() ||
        (!executor_completion_flush_pending && executor_completion_batch.empty() &&
         executor_typed_completion_batch.empty()) ||
        num_commands.load(std::memory_order_acquire) != 0 ||
        num_submits.load(std::memory_order_acquire) != 0 ||
        submit_done.load(std::memory_order_acquire)) {
        return;
    }
    if (ExecutorEopTraceEnabled()) {
        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                            "[EXECUTOR_GPU_IDLE_COMPLETION_FLUSH] tick=%llu",
                            static_cast<unsigned long long>(
                                rasterizer->GetScheduler().CurrentTick()));
    }
    // A label-only completion can depend on an already submitted tick, leaving
    // flush_pending false. It still needs publication before this thread sleeps;
    // otherwise the CPU polling that label cannot submit its next command.
    // Keep the exact retired-tick callback and avoid submitting an empty/newer
    // command buffer when publication alone suffices.
    PublishGpuCompletionBatchForExecutor();
    FlushGpuCompletionBatchForExecutor(false, false);
}
#else
// Desktop keeps the original GDS fill route; the experiment is Android-only.
static constexpr bool ExecutorGpuOnlyGdsFillEnabled() {
    return false;
}
#endif

void Liverpool::FlushForPresentationForExecutor() {
#ifdef __ANDROID__
    SendCommand<true>([this] {
        if (rasterizer == nullptr || IsRendererTerminal()) {
            return;
        }
        FlushGpuCompletionBatchForExecutor(true, false);
    });
#endif
}

void Liverpool::WaitRasterizerIdleForExecutor() {
    {
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(250);
        bool idle = false;
        while (std::chrono::steady_clock::now() < deadline) {
            if (num_submits.load(std::memory_order_acquire) == 0 &&
                num_commands.load(std::memory_order_acquire) == 0 &&
                !submit_done.load(std::memory_order_acquire)) {
                idle = true;
                break;
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        }
        if (!idle) {
            static std::atomic<u32> s_timeout_budget{0};
            const u32 n = s_timeout_budget.fetch_add(1, std::memory_order_relaxed);
            if (n < 32) {
                __android_log_print(ANDROID_LOG_WARN, "LSX4Native",
                                    "[EXECUTOR_RASTERIZER_IDLE_TIMEOUT] n=%u (lock-free poll; present "
                                    "without full drain)",
                                    n);
            }
        }
    }
    const bool skip_finish = ExecutorSkipRasterizerFinish();
    __android_log_print(ANDROID_LOG_WARN, "LSX4Native",
                        "[EXECUTOR_RASTERIZER_IDLE] cv_passed=1 rasterizer=%d skipFinish=%d",
                        rasterizer != nullptr, skip_finish ? 1 : 0);
    if (rasterizer && !skip_finish && !IsRendererTerminal()) {
        rasterizer->Finish();
    }
    __android_log_print(ANDROID_LOG_WARN, "LSX4Native",
                        "[EXECUTOR_RASTERIZER_IDLE] finish_done=1");
}

void Liverpool::ProcessCommands() {
    while (num_commands) {
        Common::UniqueFunction<void> callback{};
        u64 command_epoch{};
        {
            std::scoped_lock lk{submit_mutex};
            command_epoch = command_queue.front().first;
            callback = std::move(command_queue.front().second);
            command_queue.pop();
            --num_commands;
        }
        // Adaptive CPU/GPU synchronization can wait for bounded queue
        // backpressure. Wake producers after every retirement; notifying
        // only when the whole queue drains would make Adaptive serialize a
        // steady stream almost as strongly as Accurate.
        if (Common::GetCpuTuningPolicy().cpu_gpu_sync == 1) {
            submit_cv.notify_all();
        }
#ifdef __ANDROID__
        if (rasterizer && !IsRendererTerminal()) {
            rasterizer->FlushPendingGnmDmaTransfers();
        }
#endif
        callback();
        completed_command_epoch = command_epoch;
    }
}

bool Liverpool::PublishSubmit(u32 qid, Task::Handle handle, u32* published_submit_count) {
    ASSERT(qid < NumTotalQueues);

    u32 count = 0;
    {
        std::unique_lock submit_lock{submit_mutex};
        if (IsRendererTerminal()) {
            return false;
        }

        auto& queue = mapped_queues[qid];
        queue.submits.emplace(handle, published_command_epoch);
        submit_ready_mask.fetch_or(u64{1} << qid, std::memory_order_release);

        const u32 required_queue_count = qid + 1;
        const u32 current_queue_count = num_mapped_queues.load(std::memory_order_relaxed);
        if (required_queue_count > current_queue_count) {
            num_mapped_queues.store(required_queue_count, std::memory_order_release);
        }
        count = num_submits.fetch_add(1, std::memory_order_release) + 1;
    }
    if (published_submit_count != nullptr) {
        *published_submit_count = count;
    }
    gpu_wake_event.Notify();
    return true;
}

#ifdef __ANDROID__
void Liverpool::ParkMemoryWaitForExecutor(const u32 queue_id,
                                          const PM4CmdWaitRegMem& wait,
                                          const bool gpu_publication_deferred) {
    ASSERT(queue_id < NumTotalQueues);
    auto& parked = executor_parked_memory_waits[queue_id];
    const VAddr address = reinterpret_cast<VAddr>(wait.Address<const u32*>());
    if (parked.active && parked.address != address) {
        ReleaseParkedMemoryWaitForExecutor(queue_id);
    }
    if (!parked.active) {
        ++executor_parked_wait_count;
        executor_active_parked_waits.fetch_add(1, std::memory_order_release);
    }
    if (rasterizer != nullptr) {
        rasterizer->TrackMemoryWaitWrite(address, sizeof(u32));
    }
    parked.address = address;
    parked.function = static_cast<u32>(wait.function.Value());
    parked.reference = wait.ref;
    parked.mask = wait.mask;
    parked.active = true;
    const u64 queue_bit = u64{1} << queue_id;
    executor_parked_memory_wait_mask |= queue_bit;
    if (gpu_publication_deferred) {
        executor_deferred_wait_flush_mask |= queue_bit;
    }
    submit_ready_mask.fetch_and(~queue_bit, std::memory_order_acq_rel);
    NotifyMemoryPublicationForExecutor(address, sizeof(u32));
}

void Liverpool::ReleaseParkedMemoryWaitForExecutor(const u32 queue_id) {
    ASSERT(queue_id < NumTotalQueues);
    auto& parked = executor_parked_memory_waits[queue_id];
    const VAddr released_page = Common::AlignDown(parked.address, 4_KB);
    const bool was_active = parked.active;
    parked.active = false;
    if (was_active) {
        executor_active_parked_waits.fetch_sub(1, std::memory_order_acq_rel);
    }
    const u64 queue_bit = u64{1} << queue_id;
    executor_parked_memory_wait_mask &= ~queue_bit;
    executor_deferred_wait_flush_mask &= ~queue_bit;

    const bool page_still_waited = std::ranges::any_of(
        executor_parked_memory_waits, [released_page](const ExecutorParkedMemoryWait& other) {
            return other.active && Common::AlignDown(other.address, 4_KB) == released_page;
        });
    if (!page_still_waited && rasterizer != nullptr && released_page != 0) {
        rasterizer->UntrackMemoryWaitWrite(released_page, 4_KB);
    }
}

void Liverpool::ClearParkedMemoryWaitsForExecutor() {
    for (u32 queue_id = 0; queue_id < NumTotalQueues; ++queue_id) {
        if (executor_parked_memory_waits[queue_id].active) {
            ReleaseParkedMemoryWaitForExecutor(queue_id);
        }
    }
    executor_parked_memory_wait_mask = 0;
    executor_deferred_wait_flush_mask = 0;
}

void Liverpool::RefreshParkedMemoryWaitsForExecutor() {
    u64 blocked = executor_parked_memory_wait_mask;
    if (blocked == 0) {
        return;
    }
    ++executor_parked_wait_poll_count;
    while (blocked != 0) {
        const u32 queue_id = static_cast<u32>(std::countr_zero(blocked));
        const u64 queue_bit = u64{1} << queue_id;
        blocked &= ~queue_bit;
        auto& parked = executor_parked_memory_waits[queue_id];
        if (!parked.active) {
            executor_parked_memory_wait_mask &= ~queue_bit;
            executor_deferred_wait_flush_mask &= ~queue_bit;
            continue;
        }
        if (rasterizer != nullptr) {
            rasterizer->TrackMemoryWaitWrite(parked.address, sizeof(u32));
        }
        u32 value{};
        const auto source = ExecutorReadManagedWaitValue(parked.address, &value);
        if (source == ExecutorWaitValueSource::Unresolved) {
            static std::atomic<u32> unresolved_parked_logs{0};
            if (unresolved_parked_logs.fetch_add(1, std::memory_order_relaxed) < 16) {
                __android_log_print(
                    ANDROID_LOG_ERROR, "LSX4Native",
                    "[EXECUTOR_PM4_WAIT_UNMAPPED] engine=parked queue=%u addr=0x%llx",
                    queue_id, static_cast<unsigned long long>(parked.address));
            }
            // Wake the owning coroutine. Its safe refresh will abort only this
            // stale submission instead of leaving the queue parked forever.
            ReleaseParkedMemoryWaitForExecutor(queue_id);
            submit_ready_mask.fetch_or(queue_bit, std::memory_order_release);
            continue;
        }
        const u32 masked_value = value & parked.mask;
        const bool satisfied = [&] {
            switch (static_cast<PM4CmdWaitRegMem::Function>(parked.function)) {
            case PM4CmdWaitRegMem::Function::Always:
                return true;
            case PM4CmdWaitRegMem::Function::LessThan:
                return masked_value < parked.reference;
            case PM4CmdWaitRegMem::Function::LessThanEqual:
                return masked_value <= parked.reference;
            case PM4CmdWaitRegMem::Function::Equal:
                return masked_value == parked.reference;
            case PM4CmdWaitRegMem::Function::NotEqual:
                return masked_value != parked.reference;
            case PM4CmdWaitRegMem::Function::GreaterThanEqual:
                return masked_value >= parked.reference;
            case PM4CmdWaitRegMem::Function::GreaterThan:
                return masked_value > parked.reference;
            case PM4CmdWaitRegMem::Function::Reserved:
            default:
                return false;
            }
        }();
        if (!satisfied) {
            continue;
        }
        ReleaseParkedMemoryWaitForExecutor(queue_id);
        submit_ready_mask.fetch_or(queue_bit, std::memory_order_release);
        ++executor_parked_wait_wake_count;
    }
}
#endif

u32 Liverpool::RecountQueuedSubmits() {
    std::unique_lock submit_lock{submit_mutex};
    const u32 queue_count = num_mapped_queues.load(std::memory_order_acquire);
    u32 actual_submits = 0;
    u64 actual_ready_mask = 0;
    for (u32 qid = 0; qid < queue_count; ++qid) {
        auto& queue = mapped_queues[qid];
        const u32 queued = static_cast<u32>(queue.submits.size());
        actual_submits += queued;
        if (queued != 0
#ifdef __ANDROID__
            && (ParkedQueueMaskForExecutor() & (u64{1} << qid)) == 0
#endif
        ) {
            actual_ready_mask |= u64{1} << qid;
        }
    }

    submit_ready_mask.store(actual_ready_mask, std::memory_order_release);
    const u32 reported_submits = num_submits.exchange(actual_submits, std::memory_order_release);
#ifdef __ANDROID__
    if (reported_submits != actual_submits && (ExecutorTracePm4() || ExecutorLiveGnmChecks())) {
        __android_log_print(ANDROID_LOG_WARN, "EXECUTOR",
                            "[EXECUTOR_GNM_THREAD] submit_invariant_recount reported=%u actual=%u "
                            "commands=%u mappedQueues=%u action=repair_exact",
                            reported_submits, actual_submits, num_commands.load(), queue_count);
    }
#endif
    if (reported_submits != actual_submits || actual_submits == 0) {
        submit_cv.notify_all();
    }
    return actual_submits;
}

void Liverpool::Process(std::stop_token stoken) {
    Common::SetCurrentThreadName("shadPS4:GpuCommandProcessor");
#ifdef __ANDROID__
    bool executor_graphics_affinity_exact = Common::ApplyCurrentThreadAffinity(
        Common::ThreadAffinityClass::GraphicsDriver);
    auto executor_graphics_affinity_retry_at =
        std::chrono::steady_clock::now() + std::chrono::milliseconds{250};
    auto executor_graphics_affinity_retry_delay = std::chrono::milliseconds{250};
    u32 executor_graphics_affinity_retry_count = 0;
#endif
    gpu_id = std::this_thread::get_id();
#ifdef __ANDROID__
    const Liverpool* const previous_gpu_command_thread_owner =
        gpu_command_thread_owner;
    gpu_command_thread_owner = this;
    SCOPE_EXIT {
        gpu_command_thread_owner = previous_gpu_command_thread_owner;
    };
    const bool executor_gpu_thread_token_enabled =
        ExecutorGpuThreadTokenEnabled();
    const uintptr_t previous_gpu_command_thread_token =
        executor_gpu_thread_token_enabled
            ? gpu_command_thread_token.exchange(
                  ExecutorCurrentThreadToken(), std::memory_order_acq_rel)
            : 0;
    SCOPE_EXIT {
        if (executor_gpu_thread_token_enabled) {
            gpu_command_thread_token.store(previous_gpu_command_thread_token,
                                           std::memory_order_release);
        }
    };
    gpu_command_tid.store(static_cast<int>(gettid()),
                          std::memory_order_release);
    SCOPE_EXIT {
        gpu_command_tid.store(0, std::memory_order_release);
    };
#endif
    std::array<Task::Handle, NumTotalQueues> active_tasks{};
    std::array<u64, NumTotalQueues> active_task_command_epochs{};
#ifdef __ANDROID__
    u64 processed_wait_generation =
        executor_wait_event_generation.load(std::memory_order_acquire);
#endif

    for (;;) {
#ifdef __ANDROID__
        PublishGpuCompletionBeforeIdleForExecutor();
#endif
        gpu_wake_event.Wait([this, &stoken] {
            return stoken.stop_requested() || IsRendererTerminal() ||
                   num_commands || num_submits || submit_done;
        });
        if ((stoken.stop_requested() || IsRendererTerminal()) &&
            num_commands.load(std::memory_order_acquire) == 0 &&
            num_submits.load(std::memory_order_acquire) == 0) {
            break;
        }
#ifdef __ANDROID__
        if (!executor_graphics_affinity_exact &&
            executor_graphics_affinity_retry_count < 8) {
            const auto now = std::chrono::steady_clock::now();
            if (now >= executor_graphics_affinity_retry_at) {
                executor_graphics_affinity_exact =
                    Common::ApplyCurrentThreadAffinity(
                        Common::ThreadAffinityClass::GraphicsDriver);
                ++executor_graphics_affinity_retry_count;
                executor_graphics_affinity_retry_delay = std::min(
                    executor_graphics_affinity_retry_delay * 2,
                    std::chrono::milliseconds{4000});
                executor_graphics_affinity_retry_at =
                    now + executor_graphics_affinity_retry_delay;
            }
        }
#endif

        SCOPE_EXIT {
#ifdef __ANDROID__
            if (!stoken.stop_requested() && !IsRendererTerminal() &&
                rasterizer && ExecutorBoundedRasterizerPipeline()) {
                auto& scheduler = rasterizer->GetScheduler();
                const auto retire_front = [this] {
                    executor_async_frame_head =
                        (executor_async_frame_head + 1) % executor_async_frame_ticks.size();
                    --executor_async_frame_count;
                };
                while (executor_async_frame_count != 0 &&
                       scheduler.IsFree(executor_async_frame_ticks[executor_async_frame_head])) {
                    retire_front();
                    ++executor_admission_free_retirements;
                }
                if (executor_async_frame_count == executor_async_frame_ticks.size()) {
                    const auto wait_begin = std::chrono::steady_clock::now();
                    scheduler.Wait(executor_async_frame_ticks[executor_async_frame_head]);
                    const u64 wait_ns = static_cast<u64>(
                        std::chrono::duration_cast<std::chrono::nanoseconds>(
                            std::chrono::steady_clock::now() - wait_begin)
                            .count());
                    ++executor_admission_wait_count;
                    executor_admission_wait_ns += wait_ns;
                    executor_admission_wait_max_ns =
                        std::max(executor_admission_wait_max_ns, wait_ns);
                    retire_front();
                }
            }
#endif
            Platform::IrqC::Instance()->Signal(Platform::InterruptId::GpuIdle);
        };

        VideoCore::StartCapture();

        curr_qid = -1;

        while (num_submits || num_commands) {
            ProcessCommands();
#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
            RefreshParkedPm4HostWaitsForExecutor();
#endif
            if (num_submits.load(std::memory_order_acquire) == 0) {
                break;
            }
#ifdef __ANDROID__
            const u64 current_wait_generation =
                executor_wait_event_generation.load(std::memory_order_acquire);
            if (executor_parked_memory_wait_mask != 0 &&
                current_wait_generation != processed_wait_generation) {
                processed_wait_generation = current_wait_generation;
                RefreshParkedMemoryWaitsForExecutor();
            }
#endif

            const bool renderer_terminal = IsRendererTerminal() || stoken.stop_requested();
            if (renderer_terminal) {
                {
                    std::unique_lock submit_lock{submit_mutex};
                    const u32 queue_count =
                        num_mapped_queues.load(std::memory_order_acquire);
                    for (u32 qid = 0; qid < queue_count; ++qid) {
                        auto& terminal_queue = mapped_queues[qid];
                        while (!terminal_queue.submits.empty()) {
                            auto task = terminal_queue.submits.front();
                            terminal_queue.submits.pop();
                            if (task) {
                                task.destroy();
                            }
                        }
                        active_tasks[qid] = {};
                        active_task_command_epochs[qid] = 0;
                    }
                    num_submits.store(0, std::memory_order_release);
                    submit_ready_mask.store(0, std::memory_order_release);
#ifdef __ANDROID__
                    executor_completion_flush_pending = false;
                    ClearParkedMemoryWaitsForExecutor();
#if !defined(LSX4_PS5_DESKTOP_PATH)
                    executor_parked_pm4_host_wait_ticks.fill(0);
                    executor_parked_pm4_host_wait_mask = 0;
#endif
#endif
                    submit_done = false;
                    submit_cv.notify_all();
                }
                break;
            }

            const u32 queue_count = num_mapped_queues.load(std::memory_order_acquire);
            ASSERT(queue_count != 0);
            const u64 valid_queue_mask = (u64{1} << queue_count) - 1;
            u64 ready_mask =
                submit_ready_mask.load(std::memory_order_acquire) & valid_queue_mask
#ifdef __ANDROID__
                & ~ParkedQueueMaskForExecutor()
#endif
                ;
            if (ready_mask == 0) {
#ifdef __ANDROID__
#if !defined(LSX4_PS5_DESKTOP_PATH)
                if (executor_parked_pm4_host_wait_mask != 0) {
                    // Do not enter the memory-wait event sleep with host
                    // retirement work outstanding; it has no memory watcher.
                    WaitOldestParkedPm4HostWaitForExecutor();
                    continue;
                }
#endif
                if (executor_parked_memory_wait_mask != 0) {
                    const u64 observed_wait_generation =
                        executor_wait_event_generation.load(std::memory_order_acquire);
                    // A different queue may record completion work after
                    // this memory wait parked. Its original deferred-flush
                    // bit then says nothing about the newer producer. Before
                    // every all-parked sleep, publish/submit that work; only
                    // the existing retired-tick callback may write or signal.
                    if (executor_deferred_wait_flush_mask != 0 ||
                        executor_completion_flush_pending ||
                        !executor_completion_batch.empty() ||
                        !executor_typed_completion_batch.empty()) {
                        executor_deferred_wait_flush_mask = 0;
                        FlushGpuCompletionBatchForExecutor(true, true);
                    }
                    RefreshParkedMemoryWaitsForExecutor();
                    ready_mask = submit_ready_mask.load(std::memory_order_acquire) &
                                 valid_queue_mask & ~ParkedQueueMaskForExecutor();
                    if (ready_mask == 0) {
                        const auto sleep_begin = std::chrono::steady_clock::now();
                        gpu_wake_event.Wait([this, observed_wait_generation, &stoken] {
                            return stoken.stop_requested() ||
                                   executor_wait_event_generation.load(
                                       std::memory_order_acquire) !=
                                       observed_wait_generation ||
                                   num_commands.load(std::memory_order_acquire) != 0 ||
                                   (submit_ready_mask.load(std::memory_order_acquire) &
                                    ~ParkedQueueMaskForExecutor()) != 0 ||
                                   IsRendererTerminal();
                        });
                        const u64 sleep_ns = static_cast<u64>(
                            std::chrono::duration_cast<std::chrono::nanoseconds>(
                                std::chrono::steady_clock::now() - sleep_begin)
                                .count());
                        ++executor_parked_event_sleep_count;
                        executor_parked_event_sleep_ns += sleep_ns;
                        ++executor_parked_event_wake_count;
                        continue;
                    }
                }
#endif
            }
            if (ready_mask == 0) {
                const u32 reported_submits = num_submits.load(std::memory_order_acquire);
                const u32 actual_submits = RecountQueuedSubmits();
#ifdef __ANDROID__
                if ((ExecutorTracePm4() || ExecutorLiveGnmChecks()) &&
                    reported_submits == actual_submits && actual_submits != 0) {
                    __android_log_print(
                        ANDROID_LOG_WARN, "EXECUTOR",
                        "[EXECUTOR_GNM_THREAD] ready_mask_empty_with_work submits=%u commands=%u "
                        "mappedQueues=%u action=rebuild",
                        actual_submits, num_commands.load(), queue_count);
                }
#endif
                if (actual_submits == 0) {
                    break;
                }
                ready_mask =
                    submit_ready_mask.load(std::memory_order_acquire) & valid_queue_mask
#ifdef __ANDROID__
                    & ~ParkedQueueMaskForExecutor()
#endif
                    ;
                if (ready_mask == 0) {
                    continue;
                }
            }

            const u32 start_qid =
                curr_qid < 0 || static_cast<u32>(curr_qid + 1) >= queue_count
                    ? 0
                    : static_cast<u32>(curr_qid + 1);
            const u64 ready_at_or_after = ready_mask & (~u64{0} << start_qid);
            curr_qid = static_cast<s32>(std::countr_zero(ready_at_or_after != 0
                                                             ? ready_at_or_after
                                                             : ready_mask));

#ifdef __ANDROID__
            const u64 selected_queue_bit = u64{1} << curr_qid;
            if ((ParkedQueueMaskForExecutor() & selected_queue_bit) != 0) {
                submit_ready_mask.fetch_and(~selected_queue_bit, std::memory_order_acq_rel);
                continue;
            }
#endif

            auto& queue = mapped_queues[curr_qid];

            Task::Handle task = active_tasks[curr_qid];
            if (!task) {
                task = queue.submits.front();
                if (!task) {
                    const u64 queue_bit = u64{1} << curr_qid;
                    submit_ready_mask.fetch_and(~queue_bit, std::memory_order_acq_rel);
                    task = queue.submits.front();
                    if (task) {
                        submit_ready_mask.fetch_or(queue_bit, std::memory_order_release);
                        active_tasks[curr_qid] = task;
                        active_task_command_epochs[curr_qid] =
                            queue.submits.front_required_command_epoch();
                    } else {
                        continue;
                    }
                } else {
                    active_tasks[curr_qid] = task;
                    active_task_command_epochs[curr_qid] =
                        queue.submits.front_required_command_epoch();
                }
            }
#ifdef __ANDROID__
            if (ExecutorTracePm4()) {
                __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                    "[EXECUTOR_GNM_THREAD] before_task_resume q=%d submits=%u commands=%u",
                                    curr_qid, num_submits.load(), num_commands.load());
            }
#endif
            // A command can be queued after ProcessCommands() while this loop
            // is selecting a submit. Commands published before a submit are
            // ordering barriers for that submit, so restart at the loop head
            // instead of allowing the task to overtake them.
            if (completed_command_epoch < active_task_command_epochs[curr_qid] ||
                num_commands.load(std::memory_order_acquire) != 0) {
                continue;
            }
            executor_submit_epoch.fetch_add(1, std::memory_order_relaxed);
            task.resume();
#ifdef __ANDROID__
            if (ExecutorTracePm4()) {
                __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                    "[EXECUTOR_GNM_THREAD] after_task_resume q=%d done=%u submits=%u commands=%u",
                                    curr_qid, task.done() ? 1u : 0u, num_submits.load(),
                                    num_commands.load());
            }
#endif

            if (task.done()) {
#ifdef __ANDROID__
                if (ExecutorTracePm4()) {
                    __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                        "[EXECUTOR_GNM_THREAD] before_task_destroy q=%d submits=%u",
                                        curr_qid, num_submits.load());
                }
#endif
                active_tasks[curr_qid] = {};
                active_task_command_epochs[curr_qid] = 0;
#ifdef __ANDROID__
                ReleaseParkedMemoryWaitForExecutor(curr_qid);
#if !defined(LSX4_PS5_DESKTOP_PATH)
                ReleaseParkedPm4HostWaitForExecutor(curr_qid);
#endif
#endif
                task.destroy();
#ifdef __ANDROID__
                ++executor_guest_submit_count;
                if (ExecutorTracePm4()) {
                    __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                        "[EXECUTOR_GNM_THREAD] after_task_destroy q=%d submits=%u",
                                        curr_qid, num_submits.load());
                }
#endif

                u32 remaining_submits = 0;
                {
                    ASSERT_MSG(!queue.submits.empty(),
                               "Liverpool submit queue emptied during execution");
                    queue.submits.pop();
                    if (queue.submits.empty()) {
                        const u64 queue_bit = u64{1} << curr_qid;
                        submit_ready_mask.fetch_and(~queue_bit, std::memory_order_acq_rel);
                        if (!queue.submits.empty()) {
                            submit_ready_mask.fetch_or(queue_bit, std::memory_order_release);
                        }
                    }
                    ASSERT_MSG(num_submits.load(std::memory_order_relaxed) != 0,
                               "Liverpool submit counter underflow");
                    remaining_submits =
                        num_submits.fetch_sub(1, std::memory_order_release) - 1;
#ifdef __ANDROID__
                    if (ExecutorTracePm4()) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_GNM_THREAD] after_submit_decrement q=%d submits=%u commands=%u submit_done=%u",
                                            curr_qid, num_submits.load(), num_commands.load(),
                                            submit_done ? 1u : 0u);
                    }
#endif
                }
                if (Common::GetCpuTuningPolicy().cpu_gpu_sync == 1) {
                    // Synchronize the CV notification with producers' final
                    // predicate check, including intermediate low-water wakes.
                    std::scoped_lock submit_lock{submit_mutex};
                    submit_cv.notify_all();
                }
                if (remaining_submits == 0) {
#ifdef __ANDROID__
                    if (!submit_done) {
                        FlushGpuCompletionBatchForExecutor(false, false);
                    }
#endif
                    std::scoped_lock submit_lock{submit_mutex};
                    submit_cv.notify_all();
                }
            }
        }

        if (stoken.stop_requested()) {
            break;
        }
        if (submit_done) {
#ifdef __ANDROID__
            if (ExecutorTracePm4()) {
                __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                    "[EXECUTOR_GNM_THREAD] before_submit_done_tail rasterizer=%u",
                                    rasterizer ? 1u : 0u);
            }
#endif
            VideoCore::EndCapture();
            if (rasterizer && !IsRendererTerminal()) {
#ifdef __ANDROID__
                PublishGpuCompletionBatchForExecutor();
#endif
                rasterizer->OnSubmit();
#ifdef __ANDROID__
                if (ExecutorBoundedRasterizerPipeline()) {
                    // A guest GNM submit is not a Vulkan publication boundary.
                    // Keep the current command buffer/render scope alive until
                    // a real dependency, presentation, or a bounded backlog
                    // requires publication. This mirrors the command-list
                    // batching used by mature Vulkan emulators and avoids
                    // beginning a fresh command buffer for every guest packet.
                    // Presentation and real dependency waits force
                    // publication. Keep intermediate guest command lists in
                    // the same primary command buffer so a 10-15-submit frame
                    // no longer incurs an extra vkEnd/vkBegin/queue-submit in
                    // its middle.
                    const u32 max_deferred_submit_boundaries =
                        rasterizer->MaximumDeferredGuestSubmitBoundaries();
                    ++executor_deferred_submit_boundaries;
                    if (executor_deferred_submit_boundaries >=
                        max_deferred_submit_boundaries) {
                        FlushGpuCompletionBatchForExecutor(true, false);
                    }
                } else {
                    FlushGpuCompletionBatchForExecutor(true, false);
                }
#endif
#ifdef __ANDROID__
                const bool bounded_pipeline = ExecutorBoundedRasterizerPipeline();
                auto& scheduler = rasterizer->GetScheduler();
#endif
#ifdef __ANDROID__
                if (bounded_pipeline) {
                    const u64 current_tick = scheduler.CurrentTick();
                    const u64 latest_submitted_tick = current_tick > 1 ? current_tick - 1 : 0;
                    if (latest_submitted_tick != 0 &&
                        latest_submitted_tick != executor_async_last_tick) {
                        const u32 tail = (executor_async_frame_head + executor_async_frame_count) %
                                         executor_async_frame_ticks.size();
                        executor_async_frame_ticks[tail] = latest_submitted_tick;
                        executor_async_last_tick = latest_submitted_tick;
                        ++executor_async_frame_count;
                    }
                }
                if (!IsRendererTerminal() && !bounded_pipeline &&
                    !ExecutorSkipRasterizerFinish()) {
                    rasterizer->Finish();
                }
#endif
            }
#ifdef __ANDROID__
            if (ExecutorTracePm4()) {
                __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                    "[EXECUTOR_GNM_THREAD] after_submit_done_tail");
            }
#endif
            {
                std::scoped_lock lock2{submit_mutex};
                submit_done = false;
                submit_cv.notify_all();
            }
#ifdef __ANDROID__
            ++executor_submit_done_frame_count;
            if ((executor_submit_done_frame_count & 15u) == 0u && rasterizer != nullptr &&
                !VideoCore::IsExecutorLiveQuiet()) {
                const u64 scheduler_tick = rasterizer->GetScheduler().CurrentTick();
                const u64 guest_delta =
                    executor_guest_submit_count - executor_metrics_last_guest_submits;
                const u64 completion_delta =
                    executor_completion_point_count - executor_metrics_last_completion_points;
                const u64 host_submit_delta =
                    scheduler_tick - executor_metrics_last_scheduler_tick;
                const u64 wait_flush_delta =
                    executor_metrics_wait_flushes - executor_metrics_last_wait_flushes;
                const u64 untracked_wait_delta =
                    executor_untracked_wait_stalls -
                    executor_metrics_last_untracked_wait_stalls;
                const u64 untracked_wait_ns_delta =
                    executor_untracked_wait_stall_ns -
                    executor_metrics_last_untracked_wait_stall_ns;
                const u64 parked_wait_delta =
                    executor_parked_wait_count - executor_metrics_last_parked_wait_count;
                const u64 parked_wake_delta =
                    executor_parked_wait_wake_count -
                    executor_metrics_last_parked_wait_wake_count;
                const u64 parked_poll_delta =
                    executor_parked_wait_poll_count -
                    executor_metrics_last_parked_wait_poll_count;
                const u64 parked_event_sleep_delta =
                    executor_parked_event_sleep_count -
                    executor_metrics_last_parked_event_sleep_count;
                const u64 parked_event_wake_delta =
                    executor_parked_event_wake_count -
                    executor_metrics_last_parked_event_wake_count;
                const u64 parked_event_timeout_delta =
                    executor_parked_event_timeout_count -
                    executor_metrics_last_parked_event_timeout_count;
                const u64 parked_event_sleep_ns_delta =
                    executor_parked_event_sleep_ns -
                    executor_metrics_last_parked_event_sleep_ns;
                const u64 wait_stall_delta =
                    executor_completion_wait_stalls -
                    executor_metrics_last_completion_wait_stalls;
                const u64 wait_stall_ns_delta =
                    executor_completion_wait_stall_ns -
                    executor_metrics_last_completion_wait_stall_ns;
                const u64 logical_wait_delta =
                    executor_logical_wait_count - executor_metrics_last_logical_waits;
                const u64 admission_wait_delta =
                    executor_admission_wait_count - executor_metrics_last_admission_wait_count;
                const u64 admission_wait_ns_delta =
                    executor_admission_wait_ns - executor_metrics_last_admission_wait_ns;
                const u64 admission_free_delta =
                    executor_admission_free_retirements -
                    executor_metrics_last_admission_free_retirements;
                __android_log_print(
                    ANDROID_LOG_INFO, "LSX4Native",
                    "[EXECUTOR_GPU_SUBMIT_COALESCE] frames=16 guestSubmits=%llu "
                    "completionPoints=%llu hostSubmits=%llu waitFlushes=%llu "
                    "untrackedWaits=%llu untrackedWaitMs=%.3f untrackedWaitMaxMs=%.3f "
                    "parkedWaits=%llu parkedWakes=%llu parkedPolls=%llu parkedNow=%u "
                    "eventSleeps=%llu eventWakes=%llu eventTimeouts=%llu eventSleepMs=%.3f "
                    "completionWaits=%llu completionWaitMs=%.3f completionWaitMaxMs=%.3f "
                    "logicalWaits=%llu admissionWaits=%llu admissionWaitMs=%.3f "
                    "admissionWaitMaxMs=%.3f admissionFree=%llu",
                    static_cast<unsigned long long>(guest_delta),
                    static_cast<unsigned long long>(completion_delta),
                    static_cast<unsigned long long>(host_submit_delta),
                    static_cast<unsigned long long>(wait_flush_delta),
                    static_cast<unsigned long long>(untracked_wait_delta),
                    static_cast<double>(untracked_wait_ns_delta) / 1'000'000.0,
                    static_cast<double>(executor_untracked_wait_stall_max_ns) / 1'000'000.0,
                    static_cast<unsigned long long>(parked_wait_delta),
                    static_cast<unsigned long long>(parked_wake_delta),
                    static_cast<unsigned long long>(parked_poll_delta),
                    static_cast<unsigned>(std::popcount(executor_parked_memory_wait_mask)),
                    static_cast<unsigned long long>(parked_event_sleep_delta),
                    static_cast<unsigned long long>(parked_event_wake_delta),
                    static_cast<unsigned long long>(parked_event_timeout_delta),
                    static_cast<double>(parked_event_sleep_ns_delta) / 1'000'000.0,
                    static_cast<unsigned long long>(wait_stall_delta),
                    static_cast<double>(wait_stall_ns_delta) / 1'000'000.0,
                    static_cast<double>(executor_completion_wait_stall_max_ns) / 1'000'000.0,
                    static_cast<unsigned long long>(logical_wait_delta),
                    static_cast<unsigned long long>(admission_wait_delta),
                    static_cast<double>(admission_wait_ns_delta) / 1'000'000.0,
                    static_cast<double>(executor_admission_wait_max_ns) / 1'000'000.0,
                    static_cast<unsigned long long>(admission_free_delta));
                executor_metrics_last_guest_submits = executor_guest_submit_count;
                executor_metrics_last_completion_points = executor_completion_point_count;
                executor_metrics_last_scheduler_tick = scheduler_tick;
                executor_metrics_last_wait_flushes = executor_metrics_wait_flushes;
                executor_metrics_last_untracked_wait_stalls = executor_untracked_wait_stalls;
                executor_metrics_last_untracked_wait_stall_ns =
                    executor_untracked_wait_stall_ns;
                executor_untracked_wait_stall_max_ns = 0;
                executor_metrics_last_parked_wait_count = executor_parked_wait_count;
                executor_metrics_last_parked_wait_wake_count = executor_parked_wait_wake_count;
                executor_metrics_last_parked_wait_poll_count = executor_parked_wait_poll_count;
                executor_metrics_last_parked_event_sleep_count =
                    executor_parked_event_sleep_count;
                executor_metrics_last_parked_event_wake_count =
                    executor_parked_event_wake_count;
                executor_metrics_last_parked_event_timeout_count =
                    executor_parked_event_timeout_count;
                executor_metrics_last_parked_event_sleep_ns = executor_parked_event_sleep_ns;
                executor_metrics_last_completion_wait_stalls =
                    executor_completion_wait_stalls;
                executor_metrics_last_completion_wait_stall_ns =
                    executor_completion_wait_stall_ns;
                executor_completion_wait_stall_max_ns = 0;
                executor_metrics_last_logical_waits = executor_logical_wait_count;
                executor_metrics_last_admission_wait_count = executor_admission_wait_count;
                executor_metrics_last_admission_wait_ns = executor_admission_wait_ns;
                executor_metrics_last_admission_free_retirements =
                    executor_admission_free_retirements;
                executor_admission_wait_max_ns = 0;
            }
#endif
        } else {
#ifdef __ANDROID__
            if (!ExecutorEopWaitBatchingV2()) {
                FlushGpuCompletionBatchForExecutor(false, false);
            }
#endif
        }
    }
}

Liverpool::Task Liverpool::ProcessCeUpdate(std::span<const u32> ccb,
                                           std::vector<u32> owned_ccb,
                                           Pm4SubmissionStatePtr state, u32 ib_depth) {
    if (!owned_ccb.empty()) {
        ccb = std::span<const u32>{owned_ccb};
    }
    if (!state) {
        state = std::make_shared<Pm4SubmissionState>();
    }
    FIBER_ENTER(ccb_task_name);

    if (ib_depth > 32) {
        state->abort = true;
        FIBER_EXIT;
        co_return;
    }
    u32 chain_hops = 0;

    const u32* descriptor_base = ccb.data();
    std::shared_ptr<const Pm4DescriptorPlan> descriptor_plan;
    std::shared_ptr<const Pm4DescriptorPlan> descriptor_candidate;
    std::size_t descriptor_cursor = 0;
    const auto bind_descriptor_plan = [&] {
        descriptor_base = ccb.data();
        descriptor_plan.reset();
        descriptor_candidate.reset();
        descriptor_cursor = 0;
        const bool immutable_stream = !owned_ccb.empty() && ccb.data() == owned_ccb.data() &&
                                      ccb.size() == owned_ccb.size();
        if (!VideoCore::IsManagedVulkanDriverOptimization() ||
            !Pm4DescriptorCacheEnabled() || !immutable_stream || ccb.empty() ||
            ccb.size() > std::numeric_limits<u32>::max()) {
            return;
        }
        const auto layout_key = MakePm4LayoutKey(Pm4Engine::Constant, ccb);
        descriptor_plan = FindPm4DescriptorPlan(layout_key, ccb);
        if (!descriptor_plan && AdmitPm4DescriptorPlanBuild(layout_key)) {
            descriptor_candidate = BuildPm4DescriptorPlan(layout_key, ccb);
        }
    };
    bind_descriptor_plan();

    while (!ccb.empty() && !state->abort) {
        ProcessCommands();

        const auto* header = reinterpret_cast<const PM4Header*>(ccb.data());
        const Pm4PacketDescriptor* cached_descriptor = nullptr;
        if (descriptor_plan) {
            const std::size_t offset_words = static_cast<std::size_t>(ccb.data() - descriptor_base);
            while (descriptor_cursor < descriptor_plan->packets.size() &&
                   descriptor_plan->packets[descriptor_cursor].offset_words < offset_words) {
                ++descriptor_cursor;
            }
            if (descriptor_cursor < descriptor_plan->packets.size()) {
                const auto& descriptor = descriptor_plan->packets[descriptor_cursor];
                if (descriptor.offset_words == offset_words &&
                    descriptor.packet_words <= ccb.size()) {
                    cached_descriptor = &descriptor;
                }
            }
            if (cached_descriptor == nullptr) {
                // The immutable stream was fully checked before parsing. Do
                // not reinterpret a payload word as a header if control flow
                // lands anywhere other than a proven packet boundary.
                ++pm4_descriptor_cache_layout_mismatches_;
                state->abort = true;
                LOG_ERROR(Lib_GnmDriver,
                          "Validated CE PM4 plan lost packet boundary at dword {}",
                          offset_words);
                break;
            }
        }
        const u32 type = cached_descriptor ? cached_descriptor->type : header->type;
        if (type != 3) {
            state->abort = true;
            LOG_ERROR(Lib_GnmDriver, "Invalid CE PM4 type {}", type);
            break;
        }
        const size_t packet_words = cached_descriptor
                                        ? cached_descriptor->packet_words
                                        : static_cast<size_t>(header->type3.NumWords()) + 1;
        if (packet_words > ccb.size()) {
            state->abort = true;
            LOG_ERROR(Lib_GnmDriver,
                      "Truncated CE PM4 packet: packet words={}, remaining words={}", packet_words,
                      ccb.size());
            break;
        }

        const PM4ItOpcode opcode = cached_descriptor
                                       ? static_cast<PM4ItOpcode>(cached_descriptor->opcode)
                                       : header->type3.opcode;
#ifdef __ANDROID__
        if (Pm4DiffTrace::Active()) {
            const auto packet = ccb.first(packet_words);
            const u64 packet_hash = Pm4DiffTrace::HashWords(packet, 0x5041434b4554ull);
            state->diff_packet_prefix = Pm4DiffTrace::ExtendPrefix(
                state->diff_packet_prefix, packet_hash, 3u, static_cast<u32>(opcode),
                static_cast<u32>(packet_words));
            Pm4DiffTrace::Packet(
                Pm4DiffTrace::Engine::Constant, state->diff_submit_sequence, ib_depth,
                ++state->diff_semantic_sequence, 3u, static_cast<u32>(opcode), packet,
                state->diff_packet_prefix, ExecutorPm4DiffAliasEpoch(),
                ExecutorPm4DiffWriteEpoch());
        }
#endif
        const auto* it_body = reinterpret_cast<const u32*>(header) + 1;
        switch (opcode) {
        case PM4ItOpcode::Nop: {
            break;
        }
        case PM4ItOpcode::WriteConstRam: {
            const auto* write_const = reinterpret_cast<const PM4WriteConstRam*>(header);
            const u32 heap_size = static_cast<u32>(cblock.constants_heap.size());
            const u32 off = write_const->Offset();
            const u32 sz = write_const->Size();
            if (off < heap_size) {
                const u32 clamped = std::min(sz, heap_size - off);
                memcpy(cblock.constants_heap.data() + off, &write_const->data, clamped);
                if (clamped != sz) {
                    static std::atomic<u32> b{0};
                    if (b.fetch_add(1, std::memory_order_relaxed) < 16)
                        __android_log_print(ANDROID_LOG_WARN, "LSX4Native",
                                            "[EXECUTOR_CE_WRITE_CLAMP] off=%u size=%u heap=%u clamped=%u",
                                            off, sz, heap_size, clamped);
                }
            } else {
                static std::atomic<u32> b{0};
                if (b.fetch_add(1, std::memory_order_relaxed) < 16)
                    __android_log_print(ANDROID_LOG_WARN, "LSX4Native",
                                        "[EXECUTOR_CE_WRITE_DROP] off=%u size=%u heap=%u (out of range)",
                                        off, sz, heap_size);
            }
            break;
        }
        case PM4ItOpcode::DumpConstRam: {
            const auto* dump_const = reinterpret_cast<const PM4DumpConstRam*>(header);
            const u32 heap_size = static_cast<u32>(cblock.constants_heap.size());
            const u32 off = dump_const->Offset();
            const u32 sz = dump_const->Size();
            if (off < heap_size) {
                const u32 clamped = std::min(sz, heap_size - off);
                void* const destination = dump_const->Address<void*>();
#ifdef __ANDROID__
                Pm4DiffTrace::CeDump(
                    state->diff_submit_sequence,
                    reinterpret_cast<VAddr>(destination), off, clamped,
                    cblock.constants_heap.data() + off,
                    ExecutorPm4DiffAliasEpoch(), ExecutorPm4DiffWriteEpoch());
                // CE writes guest-visible memory from GpuComm. Preflight the
                // entire contiguous range once, before bionic memcpy touches
                // watched PTEs page by page. This preserves buffer/texture
                // cache coherence while avoiding a signal + recursive cache
                // invalidation for every 4 KiB of every frame.
                VideoCore::PageManager::PrepareBulkGuestWrite(
                    reinterpret_cast<VAddr>(destination), clamped);
                VideoCore::PageManager::EnterBulkGuestWrite(
                    reinterpret_cast<VAddr>(destination), clamped);
                VideoCore::BeginBulkGuestWrite(
                    reinterpret_cast<VAddr>(destination), clamped);
#endif
                memcpy(destination, cblock.constants_heap.data() + off, clamped);
                InvalidateIndirectSnapshotsForWrite(
                    state, reinterpret_cast<VAddr>(destination), clamped);
#ifdef __ANDROID__
                VideoCore::PageManager::LeaveBulkGuestWrite(
                    reinterpret_cast<VAddr>(destination), clamped);
                VideoCore::EndBulkGuestWrite();
#endif
            }
            break;
        }
        case PM4ItOpcode::IncrementCeCounter: {
            ++cblock.ce_count;
            break;
        }
        case PM4ItOpcode::WaitOnDeCounterDiff: {
            const auto diff = it_body[0];
            while ((cblock.de_count - cblock.ce_count) >= diff && !state->abort) {
                YIELD_CE();
            }
            break;
        }
        case PM4ItOpcode::IndirectBufferConst: {
            if (packet_words != sizeof(PM4CmdIndirectBuffer) / sizeof(u32)) {
                state->abort = true;
                LOG_ERROR(Lib_GnmDriver, "Malformed CE indirect-buffer packet size {}",
                          packet_words);
                break;
            }
            const auto* indirect_buffer = reinterpret_cast<const PM4CmdIndirectBuffer*>(header);
            const VAddr address =
                reinterpret_cast<VAddr>(indirect_buffer->Address<const u32>());
            const u32 num_words = indirect_buffer->ib_size.Value();
            const bool chain = indirect_buffer->chain.Value() != 0;
            std::vector<u32> child;
            if (!CopyIndirectAtEncounter(Pm4Engine::Constant, address, num_words, child, state,
                                         ib_depth + 1)) {
                break;
            }
            if (chain) {
                if (++chain_hops > 4096) {
                    state->abort = true;
                    break;
                }
                if (descriptor_candidate && !state->abort) {
                    RememberPm4DescriptorPlan(std::move(descriptor_candidate));
                }
                owned_ccb = std::move(child);
                ccb = std::span<const u32>{owned_ccb};
                bind_descriptor_plan();
                continue;
            }
            auto task = ProcessCeUpdate({}, std::move(child), state, ib_depth + 1);
            SCOPE_EXIT {
                if (task.handle) {
                    task.handle.destroy();
                }
            };
            RESUME_CE(task);

            while (!task.handle.done()) {
                YIELD_CE();
                RESUME_CE(task);
            }
            break;
        }
        default:
            state->abort = true;
            LOG_ERROR(Lib_GnmDriver, "Unknown CE PM4 type 3 opcode {:#x} with count {}",
                      static_cast<u32>(opcode), header->type3.NumWords());
            break;
        }
        ccb = NextPacket(ccb, packet_words);
    }

    if (!state->abort && descriptor_candidate) {
        RememberPm4DescriptorPlan(std::move(descriptor_candidate));
    }

    FIBER_EXIT;
}

Liverpool::Task Liverpool::ProcessGraphics(std::span<const u32> dcb, std::span<const u32> ccb,
                                           std::vector<u32> owned_dcb,
                                           std::vector<u32> owned_ccb,
                                           Pm4SubmissionStatePtr state, u32 ib_depth,
                                           Task* inherited_ce_task, VAddr logical_dcb_base,
                                           std::shared_ptr<const Pm4DescriptorPlan>
                                               captured_root_plan) {
    if (!owned_dcb.empty()) {
        dcb = std::span<const u32>{owned_dcb};
    }
    if (!owned_ccb.empty()) {
        ccb = std::span<const u32>{owned_ccb};
    }
    if (!state) {
        state = std::make_shared<Pm4SubmissionState>();
    }
    if (logical_dcb_base == 0) {
        logical_dcb_base = reinterpret_cast<VAddr>(dcb.data());
    }
    FIBER_ENTER(dcb_task_name);

    if (ib_depth > 32) {
        state->abort = true;
        FIBER_EXIT;
        co_return;
    }
    u32 chain_hops = 0;

#ifdef __ANDROID__
    const bool kTracePm4 = ExecutorTracePm4();
    const bool kLiveChecks = ExecutorLiveGnmChecks();
    ExecutorPm4LiveSummary exec_live_summary{};
    if (kTracePm4) {
        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR", "[EXECUTOR_PM4_TRACE] ProcessGraphics enter dcbDw=%zu",
                            dcb.size());
    }
    if (kLiveChecks) {
        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                            "[EXECUTOR_LIVE_PM4_BEGIN] dcbDw=%zu ccbDw=%zu rasterizer=%u",
                            dcb.size(), ccb.size(), rasterizer ? 1u : 0u);
    }
#endif

    const bool owns_ce_context = inherited_ce_task == nullptr;
    Task local_ce_task{};
    Task& ce_task = owns_ce_context ? local_ce_task : *inherited_ce_task;
    SCOPE_EXIT {
        if (owns_ce_context && ce_task.handle) {
            ce_task.handle.destroy();
        }
    };

    if (owns_ce_context) {
        cblock.Reset();
    }
    if (owns_ce_context && !ccb.empty()) {
        ce_task = ProcessCeUpdate(ccb, {}, state, ib_depth);
        RESUME_GFX(ce_task);
        if (state->abort) {
            FIBER_EXIT;
            co_return;
        }
    }
    const bool host_markers_enabled = rasterizer && Config::getVkHostMarkersEnabled();
    const bool guest_markers_enabled = rasterizer && Config::getVkGuestMarkersEnabled();
#ifdef __ANDROID__
    const auto trace_pm4_diff_draw = [&](const PM4ItOpcode draw_opcode, const PM4Header* draw_header) {
        static const bool predicate_diagnostic =
            Common::TitleScopedOptimizationMarkerEnabled("run-diagnostic-pm4-predicate");
        if (predicate_diagnostic) {
            // Observe packet intent only. Never evaluate/skip a draw on the CPU:
            // its predicate may be produced by GPU commands still in flight.
            static std::unordered_map<u64, u32> seen_programs;
            const u64 ps_address = regs.ps_program.Address<u64>();
            if (seen_programs.size() < 256 || seen_programs.contains(ps_address)) {
                auto& samples = seen_programs[ps_address];
                if (samples < 2) {
                    ++samples;
                    const auto shader = RenderWaveTrace::ResolveShader(regs.ps_program);
                    LOG_WARNING(Render,
                                "[PM4_PREDICATE_DRAW] op={} raw={:#x} predicate={} ps={:#x} "
                                "hash={:#x} shaderReadable={} indices={}",
                                static_cast<u32>(draw_opcode), draw_header->raw, draw_header->raw & 1u,
                                ps_address, shader.hash, shader.readable, regs.num_indices);
                }
            }
        }
        Pm4DiffTrace::ProbeRequestedResourceWriteWatch(regs);
        Pm4DiffTrace::Draw(
            state->diff_submit_sequence, ib_depth, state->diff_semantic_sequence,
            static_cast<u32>(draw_opcode), regs, state->diff_packet_prefix,
            GraphicsStateGeneration(), GraphicsShaderProgramGeneration(),
            GraphicsShaderUserDataGeneration(),
            ExecutorPm4DiffAliasEpoch(), ExecutorPm4DiffWriteEpoch());
    };
#endif

    auto base_addr = reinterpret_cast<uintptr_t>(dcb.data());
    std::shared_ptr<const Pm4DescriptorPlan> descriptor_plan;
    std::shared_ptr<const Pm4DescriptorPlan> descriptor_candidate;
    std::size_t descriptor_cursor = 0;
    const auto bind_descriptor_plan = [&] {
        descriptor_plan.reset();
        descriptor_candidate.reset();
        descriptor_cursor = 0;
        const bool immutable_stream = !owned_dcb.empty() && dcb.data() == owned_dcb.data() &&
                                      dcb.size() == owned_dcb.size();
        if (captured_root_plan) {
            // SubmitGfx built or fully matched this plan against the exact
            // owned vector before the guest could reuse its DCB. Moving the
            // vector into the coroutine preserves both bytes and allocation,
            // so consuming that plan needs no second packet scan here.
            if (immutable_stream && captured_root_plan->key.engine == Pm4Engine::Graphics &&
                captured_root_plan->key.words == dcb.size()) {
                descriptor_plan = std::move(captured_root_plan);
                return;
            }
            captured_root_plan.reset();
        }
        if (!VideoCore::IsManagedVulkanDriverOptimization() ||
            !Pm4DescriptorCacheEnabled() || !immutable_stream || dcb.empty() ||
            dcb.size() > std::numeric_limits<u32>::max()) {
            return;
        }
        bool malformed = false;
        const auto layout_key = MakePm4LayoutKey(Pm4Engine::Graphics, dcb);
        descriptor_plan = FindPm4DescriptorPlan(layout_key, dcb);
        if (!descriptor_plan) {
            descriptor_candidate = BuildPm4DescriptorPlan(layout_key, dcb, &malformed);
            // A cache miss is rare, and the builder has already validated
            // every packet boundary. Use that immutable plan for this
            // submission rather than parsing the same stream unchecked.
            descriptor_plan = descriptor_candidate;
        }
        if (malformed) {
            state->abort = true;
#ifdef __ANDROID__
            __android_log_print(
                ANDROID_LOG_ERROR, "LSX4Native",
                "[EXECUTOR_PM4_SNAPSHOT_REJECTED] engine=graphics addr=0x%llx words=%u "
                "reason=malformed-immutable-snapshot",
                static_cast<unsigned long long>(logical_dcb_base),
                static_cast<u32>(dcb.size()));
#endif
        }
    };
    bind_descriptor_plan();
#ifdef __ANDROID__
    bool gnm_dma_batch_open = false;
    const auto flush_gnm_dma_batch = [&] {
        if (!gnm_dma_batch_open) {
            return;
        }
        if (rasterizer && !IsRendererTerminal()) {
            rasterizer->FlushPendingGnmDmaTransfers();
        }
        gnm_dma_batch_open = false;
    };
    u32 eop_trace_dcb_dw = static_cast<u32>(dcb.size());
    ExecutorEopTraceParserBegin(base_addr, eop_trace_dcb_dw);
#endif
    while (!dcb.empty() && !state->abort && !IsRendererTerminal()) {
        ProcessCommands();

        const auto* header = reinterpret_cast<const PM4Header*>(dcb.data());
        const Pm4PacketDescriptor* cached_descriptor = nullptr;
        if (descriptor_plan) {
            const auto* stream_base = reinterpret_cast<const u32*>(base_addr);
            const std::size_t offset_words = static_cast<std::size_t>(dcb.data() - stream_base);
            while (descriptor_cursor < descriptor_plan->packets.size() &&
                   descriptor_plan->packets[descriptor_cursor].offset_words < offset_words) {
                ++descriptor_cursor;
            }
            if (descriptor_cursor < descriptor_plan->packets.size()) {
                const auto& descriptor = descriptor_plan->packets[descriptor_cursor];
                if (descriptor.offset_words == offset_words &&
                    descriptor.packet_words <= dcb.size()) {
                    cached_descriptor = &descriptor;
                }
            }
            if (cached_descriptor == nullptr) {
                ++pm4_descriptor_cache_layout_mismatches_;
                state->abort = true;
                LOG_ERROR(Lib_GnmDriver,
                          "Validated graphics PM4 plan lost packet boundary at dword {}",
                          offset_words);
                break;
            }
        }
        const u32 type = cached_descriptor ? cached_descriptor->type : header->type;
        size_t packet_words = 1;
        if (type == 0) {
            packet_words = cached_descriptor
                               ? cached_descriptor->packet_words
                               : static_cast<size_t>(header->type0.NumWords()) + 1;
            if (packet_words > dcb.size()) {
                state->abort = true;
                LOG_ERROR(Lib_GnmDriver,
                          "Truncated graphics PM4 type-0 packet: packet words={}, remaining words={}",
                          packet_words, dcb.size());
                break;
            }
        } else if (type == 3) {
            packet_words = cached_descriptor
                               ? cached_descriptor->packet_words
                               : static_cast<size_t>(header->type3.NumWords()) + 1;
            if (packet_words > dcb.size()) {
                state->abort = true;
                LOG_ERROR(Lib_GnmDriver,
                          "Truncated graphics PM4 packet: packet words={}, remaining words={}",
                          packet_words, dcb.size());
                break;
            }
        }

        switch (type) {
        default:
#ifdef __ANDROID__
            {
                const auto* const base = reinterpret_cast<const u32*>(base_addr);
                const auto* const current = dcb.data();
                const size_t offset_dw = static_cast<size_t>(current - base);
                const u32 word0 = dcb.size() > 0 ? dcb[0] : 0;
                const u32 word1 = dcb.size() > 1 ? dcb[1] : 0;
                const u32 word2 = dcb.size() > 2 ? dcb[2] : 0;
                const u32 word3 = dcb.size() > 3 ? dcb[3] : 0;
                const u32 prev1 = offset_dw > 0 ? base[offset_dw - 1] : 0;
                const u32 prev2 = offset_dw > 1 ? base[offset_dw - 2] : 0;
                __android_log_print(
                    ANDROID_LOG_ERROR, "LSX4Native",
                    "[EXECUTOR_PM4_INVALID_TYPE] base=0x%llx current=0x%llx offDw=%zu "
                    "remainingDw=%zu type=%u words=%08x,%08x,%08x,%08x prev=%08x,%08x",
                    static_cast<unsigned long long>(base_addr),
                    static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(current)),
                    offset_dw, dcb.size(), type, word0, word1, word2, word3, prev1, prev2);
            }
#endif
            state->abort = true;
            LOG_ERROR(Lib_GnmDriver, "Wrong PM4 type {}", type);
            break;
        case 0:
#ifdef __ANDROID__
            {
                static std::atomic<u32> type0_logs{0};
                if (type0_logs.fetch_add(1, std::memory_order_relaxed) < 16) {
                    __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                        "[EXECUTOR_PM4_TYPE0] base=0x%x words=%u "
                                        "remainingDw=%zu value0=%08x",
                                        header->type0.base.Value(), header->type0.NumWords(),
                                        dcb.size(), dcb.size() > 1 ? dcb[1] : 0u);
                }
            }
#endif
            if (ExecutorSafeRegArrayWrite(
                    regs.reg_array.data(), Regs::NumRegs, header->type0.base.Value(), header + 1,
                    header->type0.NumWords(), "type0")) {
                NotifyGraphicsStateChanged();
            }
            dcb = NextPacket(dcb, packet_words);
            continue;
        case 2:
#ifdef __ANDROID__
            flush_gnm_dma_batch();
#endif
            dcb = NextPacket(dcb, 1);
            continue;
        case 3:
            const u32 count = static_cast<u32>(packet_words - 1);
            const PM4ItOpcode opcode = cached_descriptor
                                           ? static_cast<PM4ItOpcode>(cached_descriptor->opcode)
                                           : header->type3.opcode;
#ifdef __ANDROID__
            const u64 executor_dma4_dependency = executor_pm4_host_completion_ticks[0];
            if (executor_pm4_host_completion_ticks[0] != 0 &&
                ((executor_pm4_gds_cp_sync_pending[0] &&
                  !ExecutorCanRecordAfterGdsCpSync(opcode)) ||
                 (ExecutorPm4UsesHostMemory(opcode, header, packet_words, false) &&
                  !ExecutorVoBusyLabelWritePacket(opcode, header, packet_words, vo_port) &&
                  !(opcode == PM4ItOpcode::DmaData &&
                    ExecutorSmallDmaCopyWithoutHostDrain(header, packet_words))))) {
#if !defined(LSX4_PS5_DESKTOP_PATH)
                if (!state->abort && ParkPm4HostWaitForExecutor(0)) {
                    YIELD_GFX();
                }
#endif
                for (u32 attempt = 0; attempt < 8 && !state->abort &&
                                      ShouldYieldPm4HostAccessForExecutor(0, attempt == 0);
                     ++attempt) {
                    YIELD_GFX();
                }
                SynchronizePm4HostPacketForExecutor(0, opcode);
                ExecutorRecordPm4HostDmaShape(opcode, header, packet_words, false);
                ExecutorRecordPm4HostStoreShape(opcode, header, packet_words, false, vo_port);
            }
            ExecutorTraceDma4Packet(opcode, header, packet_words, executor_dma4_dependency,
                                    rasterizer);
            ExecutorNoteMarkerDraws(opcode, header, regs);
            switch (ExecutorApplyDepthPrepassElision(opcode, regs)) {
            case ExecutorDepthPrepassAction::Skip:
                dcb = NextPacket(dcb, packet_words);
                continue;
            case ExecutorDepthPrepassAction::StateChanged:
                NotifyGraphicsStateChanged();
                break;
            case ExecutorDepthPrepassAction::Draw:
                break;
            }
            if (Pm4DiffTrace::Active()) {
                const auto packet = dcb.first(packet_words);
                const u64 packet_hash =
                    Pm4DiffTrace::HashWords(packet, 0x5041434b4554ull);
                state->diff_packet_prefix = Pm4DiffTrace::ExtendPrefix(
                    state->diff_packet_prefix, packet_hash, 3u,
                    static_cast<u32>(opcode), static_cast<u32>(packet_words));
                Pm4DiffTrace::Packet(
                    Pm4DiffTrace::Engine::Graphics, state->diff_submit_sequence,
                    ib_depth, ++state->diff_semantic_sequence, 3u,
                    static_cast<u32>(opcode), packet, state->diff_packet_prefix,
                    ExecutorPm4DiffAliasEpoch(), ExecutorPm4DiffWriteEpoch());
            }
            if (opcode == PM4ItOpcode::DmaData) {
                gnm_dma_batch_open = true;
            } else {
                flush_gnm_dma_batch();
            }
            if (kLiveChecks) {
                ++exec_live_summary.packets;
                exec_live_summary.last_opcode = static_cast<u32>(opcode);
                exec_live_summary.last_off_dw =
                    static_cast<size_t>(reinterpret_cast<const u32*>(header) -
                                        reinterpret_cast<const u32*>(base_addr));
                switch (opcode) {
                case PM4ItOpcode::SetContextReg:
                    ++exec_live_summary.set_context;
                    break;
                case PM4ItOpcode::SetShReg:
                    ++exec_live_summary.set_sh;
                    break;
                case PM4ItOpcode::SetUconfigReg:
                    ++exec_live_summary.set_uconfig;
                    break;
                case PM4ItOpcode::DmaData:
                    ++exec_live_summary.dma;
                    break;
                case PM4ItOpcode::WriteData:
                    ++exec_live_summary.writes;
                    break;
                case PM4ItOpcode::WaitRegMem:
                case PM4ItOpcode::WaitOnCeCounter:
                    ++exec_live_summary.waits;
                    break;
                case PM4ItOpcode::IndirectBuffer:
                case PM4ItOpcode::IndirectBufferConst:
                    ++exec_live_summary.indirect;
                    break;
                case PM4ItOpcode::EventWrite:
                case PM4ItOpcode::EventWriteEop:
                case PM4ItOpcode::EventWriteEos:
                    ++exec_live_summary.events;
                    break;
                case PM4ItOpcode::DispatchDirect:
                case PM4ItOpcode::DispatchIndirect:
                    ++exec_live_summary.dispatches;
                    break;
                default:
                    break;
                }
            }
            if (kTracePm4) {
                __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                    "[EXECUTOR_PM4_TRACE] op=0x%02x count=%u off=%zu",
                                    static_cast<unsigned>(opcode), count,
                                    static_cast<size_t>(reinterpret_cast<const u32*>(header) -
                                                        reinterpret_cast<const u32*>(base_addr)));
            }
#endif
#ifdef __ANDROID__
            if (RenderWaveTrace::Enabled()) {
                const bool is_draw = [opcode] {
                    switch (opcode) {
                    case PM4ItOpcode::DrawIndex2:
                    case PM4ItOpcode::DrawIndexOffset2:
                    case PM4ItOpcode::DrawIndexAuto:
                    case PM4ItOpcode::DrawIndirect:
                    case PM4ItOpcode::DrawIndirectMulti:
                    case PM4ItOpcode::DrawIndexIndirect:
                    case PM4ItOpcode::DrawIndexIndirectMulti:
                    case PM4ItOpcode::DrawIndexIndirectCountMulti:
                        return true;
                    default:
                        return false;
                    }
                }();
                if (is_draw) {
                    RenderWaveTrace::Pm4Draw(
                        regs, state->trace_submit_sequence, state->trace_root_dcb,
                        state->trace_root_hash, logical_dcb_base, ib_depth,
                        static_cast<u32>(opcode), ++state->trace_semantic_sequence);
                }
            }
#endif
            switch (opcode) {
            case PM4ItOpcode::Nop: {
                const auto* nop = reinterpret_cast<const PM4CmdNop*>(header);
                if (nop->header.count.Value() == 0) {
                    break;
                }

                switch (nop->data_block[0]) {
                case PM4CmdNop::PayloadType::PatchedFlip: {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
                    if (!VideoCore::IsExecutorLiveQuiet()) {
                        Pm4DiffTrace::PollRequestedResourceWriteWatchMarker();
                        if (Pm4DiffTrace::ConsumeArmMarker()) {
                            Pm4DiffTrace::Arm(Pm4DiffTrace::NextEpoch());
                        } else if (Pm4DiffTrace::Active()) {
                            Pm4DiffTrace::Finish(Pm4DiffTrace::CurrentEpoch());
                        }
                    }
                    if (RenderWaveTrace::ConsumeLateFrameArmMarker()) {
                        const u64 epoch = RenderWaveTrace::ArmLateFrameCapture();
                        Vulkan::ExecutorVkJournalArmFrameCapture(epoch);
                    } else if (RenderWaveTrace::LateFrameCaptureActive()) {
                        const u64 epoch = RenderWaveTrace::LateFrameCaptureEpoch();
                        Vulkan::ExecutorVkJournalFinishFrameCapture(epoch);
                        RenderWaveTrace::FinishLateFrameCapture();
                    }
                    static std::atomic<u32> patched_flip_log_count{0};
                    const u32 patched_flip_log =
                        patched_flip_log_count.fetch_add(1, std::memory_order_relaxed);
                    if (patched_flip_log < 8) {
                        __android_log_print(
                            ANDROID_LOG_INFO, "LSX4Native",
                            "[EXECUTOR_PATCHED_FLIP_PARSED] ordinal=%u dcb=0x%llx offDw=%zu count=%u",
                            patched_flip_log + 1,
                            static_cast<unsigned long long>(base_addr),
                            static_cast<size_t>(reinterpret_cast<const u32*>(header) -
                                                reinterpret_cast<const u32*>(base_addr)),
                            nop->header.count.Value());
                    }
                    if (kTracePm4) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_NOP] patched_flip before_signal count=%u",
                                            nop->header.count.Value());
                    }
#endif
                    Platform::IrqC::Instance()->Signal(Platform::InterruptId::GfxFlip);
#ifdef __ANDROID__
                    if (kTracePm4) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_NOP] patched_flip after_signal");
                    }
#endif
                    break;
                }
                case PM4CmdNop::PayloadType::DebugMarkerPush: {
                    if (guest_markers_enabled) {
                        const auto marker_sz = nop->header.count.Value() * 2;
                        const std::string_view label{
                            reinterpret_cast<const char*>(&nop->data_block[1]), marker_sz};
                        rasterizer->ScopeMarkerBegin(label, true);
                    }
                    break;
                }
                case PM4CmdNop::PayloadType::DebugColorMarkerPush: {
                    if (guest_markers_enabled) {
                        const auto marker_sz = nop->header.count.Value() * 2;
                        const std::string_view label{
                            reinterpret_cast<const char*>(&nop->data_block[1]), marker_sz};
                        const u32 color = *reinterpret_cast<const u32*>(
                            reinterpret_cast<const u8*>(&nop->data_block[1]) + marker_sz);
                        rasterizer->ScopedMarkerInsertColor(label, color, true);
                    }
                    break;
                }
                case PM4CmdNop::PayloadType::DebugMarkerPop: {
                    if (guest_markers_enabled) {
                        rasterizer->ScopeMarkerEnd(true);
                    }
                    break;
                }
                default:
                    break;
                }
                break;
            }
            case PM4ItOpcode::ContextControl: {
                break;
            }
            case PM4ItOpcode::ClearState: {
                regs.SetDefaults();
                NotifyGraphicsStateChanged();
                break;
            }
            case PM4ItOpcode::SetConfigReg: {
                const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
                const auto reg_addr = Regs::ConfigRegWordOffset + set_data->reg_offset;
                const auto* payload = reinterpret_cast<const u32*>(header + 2);
                if (ExecutorSafeRegArrayWrite(regs.reg_array.data(), Regs::NumRegs, reg_addr,
                                              payload, count - 1, "config")) {
                    NotifyGraphicsStateChanged();
                }
                break;
            }
            case PM4ItOpcode::SetContextReg: {
                const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
                const auto reg_addr = Regs::ContextRegWordOffset + set_data->reg_offset;
                const auto* payload = reinterpret_cast<const u32*>(header + 2);

                // Redundant context writes (same values between draws) otherwise bump
                // the graphics generation and defeat the pipeline state cache.
                const bool context_values_unchanged =
                    ExecutorContextRegChangeNotifyEnabled() && count >= 1 &&
                    reg_addr + (count - 1) <= Regs::NumRegs &&
                    std::memcmp(regs.reg_array.data() + reg_addr, payload,
                                (count - 1) * sizeof(u32)) == 0;
                if (ExecutorSafeRegArrayWrite(regs.reg_array.data(), Regs::NumRegs, reg_addr,
                                              payload, count - 1, "context") &&
                    !context_values_unchanged) {
#ifdef __ANDROID__
                    g_executor_gen_bump_histogram.Note(set_data->reg_offset, "context");
#endif
                    NotifyGraphicsStateChanged();
                }


                switch (reg_addr) {
                case ContextRegs::CbColor0Base:
                case ContextRegs::CbColor1Base:
                case ContextRegs::CbColor2Base:
                case ContextRegs::CbColor3Base:
                case ContextRegs::CbColor4Base:
                case ContextRegs::CbColor5Base:
                case ContextRegs::CbColor6Base:
                case ContextRegs::CbColor7Base: {
                    const auto col_buf_id = (reg_addr - ContextRegs::CbColor0Base) /
                                            (ContextRegs::CbColor1Base - ContextRegs::CbColor0Base);
                    ASSERT(col_buf_id < NUM_COLOR_BUFFERS);

                    const auto nop_offset = header->type3.count;
                    if (nop_offset == 0x0e || nop_offset == 0x0d || nop_offset == 0x0b) {
                        ASSERT_MSG(payload[nop_offset] == 0xc0001000,
                                   "NOP hint is missing in CB setup sequence");
                        last_cb_extent[col_buf_id].raw = payload[nop_offset + 1];
                    } else {
                        last_cb_extent[col_buf_id].raw = 0;
                    }
                    break;
                }
                case ContextRegs::CbColor0Cmask:
                case ContextRegs::CbColor1Cmask:
                case ContextRegs::CbColor2Cmask:
                case ContextRegs::CbColor3Cmask:
                case ContextRegs::CbColor4Cmask:
                case ContextRegs::CbColor5Cmask:
                case ContextRegs::CbColor6Cmask:
                case ContextRegs::CbColor7Cmask: {
                    const auto col_buf_id =
                        (reg_addr - ContextRegs::CbColor0Cmask) /
                        (ContextRegs::CbColor1Cmask - ContextRegs::CbColor0Cmask);
                    ASSERT(col_buf_id < NUM_COLOR_BUFFERS);

                    const auto nop_offset = header->type3.count;
                    if (nop_offset == 0x04) {
                        ASSERT_MSG(payload[nop_offset] == 0xc0001000,
                                   "NOP hint is missing in CB setup sequence");
                        last_cb_extent[col_buf_id].raw = payload[nop_offset + 1];
                    }
                    break;
                }
                case ContextRegs::DbZInfo: {
                    if (header->type3.count == 8) {
                        ASSERT_MSG(payload[20] == 0xc0001000,
                                   "NOP hint is missing in DB setup sequence");
                        last_db_extent.raw = payload[21];
                    } else {
                        last_db_extent.raw = 0;
                    }
                    break;
                }
                default:
                    break;
                }
                break;
            }
            case PM4ItOpcode::SetShReg: {
                const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
                const auto set_size = (count - 1) * sizeof(u32);

                if (set_data->reg_offset >= 0x200 &&
                    set_data->reg_offset <= (0x200 + sizeof(ComputeProgram) / 4)) {
                    ASSERT(set_size <= sizeof(ComputeProgram));
                    auto* addr = reinterpret_cast<u32*>(&mapped_queues[GfxQueueId].cs_state) +
                                 (set_data->reg_offset - 0x200);
                    std::memcpy(addr, header + 2, set_size);
                } else {
#ifdef __ANDROID__
                    const u32 dirty_sources = ExecutorGraphicsShDirtySources(
                        regs.reg_array.data(), Regs::NumRegs,
                        Regs::ShRegWordOffset + set_data->reg_offset, set_data->reg_offset,
                        reinterpret_cast<const u32*>(header + 2), count - 1);
#endif
                    if (ExecutorSafeRegArrayWrite(
                            regs.reg_array.data(), Regs::NumRegs,
                            Regs::ShRegWordOffset + set_data->reg_offset, header + 2, count - 1,
                            "sh")) {
#ifdef __ANDROID__
                        g_executor_gen_bump_histogram.Note(set_data->reg_offset, "sh");
                        NotifyGraphicsStateChanged(dirty_sources);
#else
                        NotifyGraphicsStateChanged();
#endif
                    }
                }
#ifdef __ANDROID__
                if (RenderWaveTrace::Enabled()) {
                    struct StageRegister {
                        u32 offset;
                        RenderWaveTrace::Stage stage;
                    };
                    static constexpr std::array stage_registers{
                        StageRegister{0x08u, RenderWaveTrace::Stage::Ps},
                        StageRegister{0x48u, RenderWaveTrace::Stage::Vs},
                        StageRegister{0x88u, RenderWaveTrace::Stage::Gs},
                        StageRegister{0xc8u, RenderWaveTrace::Stage::Es},
                        StageRegister{0x108u, RenderWaveTrace::Stage::Hs},
                        StageRegister{0x148u, RenderWaveTrace::Stage::Ls},
                    };
                    const u32 payload_words = count > 1 ? count - 1 : 0;
                    const u64 write_begin = set_data->reg_offset;
                    const u64 write_end = write_begin + payload_words;
                    for (const auto& stage_register : stage_registers) {
                        if (stage_register.offset < write_begin || stage_register.offset >= write_end) {
                            continue;
                        }
                        const auto& program =
                            RenderWaveTrace::ProgramForStage(regs, stage_register.stage);
                        const auto shader = RenderWaveTrace::ResolveShader(program);
                        RenderWaveTrace::Pm4Shader(
                            stage_register.stage, shader, state->trace_submit_sequence,
                            state->trace_root_dcb, state->trace_root_hash, logical_dcb_base,
                            ib_depth, ++state->trace_semantic_sequence);
                    }
                }
#endif
                break;
            }
            case PM4ItOpcode::SetUconfigReg: {
                const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
                if (ExecutorSafeRegArrayWrite(regs.reg_array.data(), Regs::NumRegs,
                                              Regs::UconfigRegWordOffset + set_data->reg_offset,
                                              header + 2, count - 1, "uconfig")) {
                    NotifyGraphicsStateChanged();
                }
                break;
            }
            case PM4ItOpcode::SetPredication: {
#ifdef __ANDROID__
                static const bool diagnostic =
                    Common::TitleScopedOptimizationMarkerEnabled("run-diagnostic-pm4-predicate");
                static u32 diagnostic_count = 0;
                if (diagnostic && diagnostic_count < 32) {
                    ++diagnostic_count;
                    LOG_WARNING(Render, "[PM4_PREDICATE_SET] count={} raw={:#x} lo={:#x} hi={:#x}",
                                count, header->raw, count >= 1 ? header[1].raw : 0,
                                count >= 2 ? header[2].raw : 0);
                }
#endif
                LOG_WARNING(Render, "Unimplemented IT_SET_PREDICATION");
                break;
            }
            case PM4ItOpcode::IndexType: {
                const auto* index_type = reinterpret_cast<const PM4CmdDrawIndexType*>(header);
                regs.index_buffer_type.raw = index_type->raw;
                break;
            }
            case PM4ItOpcode::DrawIndex2: {
                const auto* draw_index = reinterpret_cast<const PM4CmdDrawIndex2*>(header);
                #ifdef __ANDROID__
                if (kLiveChecks) {
                    ++exec_live_summary.draws;
                    if (exec_live_summary.draws <= 32) {
                        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                            "[EXECUTOR_LIVE_PM4_DRAW] n=%u op=DrawIndex2 off=%zu "
                                            "idx=%u max=%u baseLo=0x%x baseHi=0x%x rasterizer=%u",
                                            exec_live_summary.draws, exec_live_summary.last_off_dw,
                                            draw_index->index_count, draw_index->max_size,
                                            draw_index->index_base_lo, draw_index->index_base_hi,
                                            rasterizer ? 1u : 0u);
                    }
                }
                #endif
                regs.max_index_size = draw_index->max_size;
                regs.index_base_address.base_addr_lo = draw_index->index_base_lo;
                regs.index_base_address.base_addr_hi = draw_index->index_base_hi;
                regs.num_indices = draw_index->index_count;
                regs.draw_initiator = draw_index->draw_initiator;
#ifdef __ANDROID__
                trace_pm4_diff_draw(opcode, header);
#endif
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (rasterizer) {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
#endif
                    const auto cmd_address = reinterpret_cast<const void*>(header);
                    if (host_markers_enabled) {
                        rasterizer->ScopeMarkerBegin(fmt::format("gfx:{}:DrawIndex2", cmd_address));
                        rasterizer->Draw(true);
                        rasterizer->ScopeMarkerEnd();
                    } else {
                        rasterizer->Draw(true);
                    }
                }
                break;
            }
            case PM4ItOpcode::DrawIndexOffset2: {
                const auto* draw_index_off =
                    reinterpret_cast<const PM4CmdDrawIndexOffset2*>(header);
                #ifdef __ANDROID__
                if (kLiveChecks) {
                    ++exec_live_summary.draws;
                    if (exec_live_summary.draws <= 32) {
                        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                            "[EXECUTOR_LIVE_PM4_DRAW] n=%u op=DrawIndexOffset2 "
                                            "off=%zu idx=%u idxOff=%u max=%u rasterizer=%u",
                                            exec_live_summary.draws, exec_live_summary.last_off_dw,
                                            draw_index_off->index_count,
                                            draw_index_off->index_offset, draw_index_off->max_size,
                                            rasterizer ? 1u : 0u);
                    }
                }
                #endif
                regs.max_index_size = draw_index_off->max_size;
                regs.num_indices = draw_index_off->index_count;
                regs.draw_initiator = draw_index_off->draw_initiator;
#ifdef __ANDROID__
                trace_pm4_diff_draw(opcode, header);
#endif
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (rasterizer) {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
#endif
                    const auto cmd_address = reinterpret_cast<const void*>(header);
                    if (host_markers_enabled) {
                        rasterizer->ScopeMarkerBegin(
                            fmt::format("gfx:{}:DrawIndexOffset2", cmd_address));
                        rasterizer->Draw(true, draw_index_off->index_offset);
                        rasterizer->ScopeMarkerEnd();
                    } else {
                        rasterizer->Draw(true, draw_index_off->index_offset);
                    }
                }
                break;
            }
            case PM4ItOpcode::DrawIndexAuto: {
                const auto* draw_index = reinterpret_cast<const PM4CmdDrawIndexAuto*>(header);
                #ifdef __ANDROID__
                if (kLiveChecks) {
                    ++exec_live_summary.draws;
                    if (exec_live_summary.draws <= 32) {
                        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                            "[EXECUTOR_LIVE_PM4_DRAW] n=%u op=DrawIndexAuto off=%zu "
                                            "idx=%u rasterizer=%u",
                                            exec_live_summary.draws, exec_live_summary.last_off_dw,
                                            draw_index->index_count, rasterizer ? 1u : 0u);
                    }
                }
                #endif
                regs.num_indices = draw_index->index_count;
                regs.draw_initiator = draw_index->draw_initiator;
#ifdef __ANDROID__
                trace_pm4_diff_draw(opcode, header);
#endif
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (rasterizer) {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
#endif
                    const auto cmd_address = reinterpret_cast<const void*>(header);
                    if (host_markers_enabled) {
                        rasterizer->ScopeMarkerBegin(
                            fmt::format("gfx:{}:DrawIndexAuto", cmd_address));
                        rasterizer->Draw(false);
                        rasterizer->ScopeMarkerEnd();
                    } else {
                        rasterizer->Draw(false);
                    }
                }
                break;
            }
            case PM4ItOpcode::DrawIndirect: {
                const auto* draw_indirect = reinterpret_cast<const PM4CmdDrawIndirect*>(header);
                #ifdef __ANDROID__
                if (kLiveChecks) {
                    ++exec_live_summary.draws;
                    if (exec_live_summary.draws <= 32) {
                        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                            "[EXECUTOR_LIVE_PM4_DRAW] n=%u op=DrawIndirect off=%zu "
                                            "dataOff=%u rasterizer=%u",
                                            exec_live_summary.draws, exec_live_summary.last_off_dw,
                                            draw_indirect->data_offset, rasterizer ? 1u : 0u);
                    }
                }
                #endif
                const auto offset = draw_indirect->data_offset;
                const auto stride = sizeof(DrawIndirectArgs);
#ifdef __ANDROID__
                trace_pm4_diff_draw(opcode, header);
#endif
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (rasterizer) {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
#endif
                    const auto cmd_address = reinterpret_cast<const void*>(header);
                    if (host_markers_enabled) {
                        rasterizer->ScopeMarkerBegin(
                            fmt::format("gfx:{}:DrawIndirect", cmd_address));
                        rasterizer->DrawIndirect(false, indirect_args_addr, offset, stride, 1, 0);
                        rasterizer->ScopeMarkerEnd();
                    } else {
                        rasterizer->DrawIndirect(false, indirect_args_addr, offset, stride, 1, 0);
                    }
                }
                break;
            }
            case PM4ItOpcode::DrawIndirectMulti: {
                const auto* draw_indirect =
                    reinterpret_cast<const PM4CmdDrawIndirectMulti*>(header);
                #ifdef __ANDROID__
                if (kLiveChecks) {
                    ++exec_live_summary.draws;
                    if (exec_live_summary.draws <= 32) {
                        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                            "[EXECUTOR_LIVE_PM4_DRAW] n=%u op=DrawIndirectMulti "
                                            "off=%zu dataOff=%u count=%u rasterizer=%u",
                                            exec_live_summary.draws, exec_live_summary.last_off_dw,
                                            draw_indirect->data_offset, draw_indirect->count,
                                            rasterizer ? 1u : 0u);
                    }
                }
                #endif
                const auto offset = draw_indirect->data_offset;
#ifdef __ANDROID__
                trace_pm4_diff_draw(opcode, header);
#endif
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (rasterizer) {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
#endif
                    const auto cmd_address = reinterpret_cast<const void*>(header);
                    if (host_markers_enabled) {
                        rasterizer->ScopeMarkerBegin(
                            fmt::format("gfx:{}:DrawIndirectMulti", cmd_address));
                        rasterizer->DrawIndirect(false, indirect_args_addr, offset,
                                                 draw_indirect->stride, draw_indirect->count, 0);
                        rasterizer->ScopeMarkerEnd();
                    } else {
                        rasterizer->DrawIndirect(false, indirect_args_addr, offset,
                                                 draw_indirect->stride, draw_indirect->count, 0);
                    }
                }
                break;
            }
            case PM4ItOpcode::DrawIndexIndirect: {
                const auto* draw_index_indirect =
                    reinterpret_cast<const PM4CmdDrawIndexIndirect*>(header);
                #ifdef __ANDROID__
                if (kLiveChecks) {
                    ++exec_live_summary.draws;
                    if (exec_live_summary.draws <= 32) {
                        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                            "[EXECUTOR_LIVE_PM4_DRAW] n=%u op=DrawIndexIndirect "
                                            "off=%zu dataOff=%u rasterizer=%u",
                                            exec_live_summary.draws, exec_live_summary.last_off_dw,
                                            draw_index_indirect->data_offset, rasterizer ? 1u : 0u);
                    }
                }
                #endif
                const auto offset = draw_index_indirect->data_offset;
                const auto stride = sizeof(DrawIndexedIndirectArgs);
#ifdef __ANDROID__
                trace_pm4_diff_draw(opcode, header);
#endif
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (rasterizer) {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
#endif
                    const auto cmd_address = reinterpret_cast<const void*>(header);
                    if (host_markers_enabled) {
                        rasterizer->ScopeMarkerBegin(
                            fmt::format("gfx:{}:DrawIndexIndirect", cmd_address));
                        rasterizer->DrawIndirect(true, indirect_args_addr, offset, stride, 1, 0);
                        rasterizer->ScopeMarkerEnd();
                    } else {
                        rasterizer->DrawIndirect(true, indirect_args_addr, offset, stride, 1, 0);
                    }
                }
                break;
            }
            case PM4ItOpcode::DrawIndexIndirectMulti: {
                const auto* draw_index_indirect =
                    reinterpret_cast<const PM4CmdDrawIndexIndirectMulti*>(header);
                #ifdef __ANDROID__
                if (kLiveChecks) {
                    ++exec_live_summary.draws;
                    if (exec_live_summary.draws <= 32) {
                        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                            "[EXECUTOR_LIVE_PM4_DRAW] n=%u op=DrawIndexIndirectMulti "
                                            "off=%zu dataOff=%u count=%u rasterizer=%u",
                                            exec_live_summary.draws, exec_live_summary.last_off_dw,
                                            draw_index_indirect->data_offset,
                                            draw_index_indirect->count, rasterizer ? 1u : 0u);
                    }
                }
                #endif
                const auto offset = draw_index_indirect->data_offset;
#ifdef __ANDROID__
                trace_pm4_diff_draw(opcode, header);
#endif
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (rasterizer) {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
#endif
                    const auto cmd_address = reinterpret_cast<const void*>(header);
                    if (host_markers_enabled) {
                        rasterizer->ScopeMarkerBegin(
                            fmt::format("gfx:{}:DrawIndexIndirectMulti", cmd_address));
                        rasterizer->DrawIndirect(true, indirect_args_addr, offset,
                                                 draw_index_indirect->stride,
                                                 draw_index_indirect->count, 0);
                        rasterizer->ScopeMarkerEnd();
                    } else {
                        rasterizer->DrawIndirect(true, indirect_args_addr, offset,
                                                 draw_index_indirect->stride,
                                                 draw_index_indirect->count, 0);
                    }
                }
                break;
            }
            case PM4ItOpcode::DrawIndexIndirectCountMulti: {
                const auto* draw_index_indirect =
                    reinterpret_cast<const PM4CmdDrawIndexIndirectCountMulti*>(header);
                #ifdef __ANDROID__
                if (kLiveChecks) {
                    ++exec_live_summary.draws;
                    if (exec_live_summary.draws <= 32) {
                        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                            "[EXECUTOR_LIVE_PM4_DRAW] n=%u "
                                            "op=DrawIndexIndirectCountMulti off=%zu dataOff=%u "
                                            "countAddr=0x%llx rasterizer=%u",
                                            exec_live_summary.draws, exec_live_summary.last_off_dw,
                                            draw_index_indirect->data_offset,
                                            (unsigned long long)draw_index_indirect->count_addr,
                                            rasterizer ? 1u : 0u);
                    }
                }
                #endif
                const auto offset = draw_index_indirect->data_offset;
#ifdef __ANDROID__
                trace_pm4_diff_draw(opcode, header);
#endif
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDump(base_addr, reinterpret_cast<uintptr_t>(header), regs);
                }
                if (rasterizer) {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
#endif
                    const auto cmd_address = reinterpret_cast<const void*>(header);
                    if (host_markers_enabled) {
                        rasterizer->ScopeMarkerBegin(
                            fmt::format("gfx:{}:DrawIndexIndirectCountMulti", cmd_address));
                        rasterizer->DrawIndirect(true, indirect_args_addr, offset,
                                                 draw_index_indirect->stride,
                                                 draw_index_indirect->count,
                                                 draw_index_indirect->count_indirect_enable.Value()
                                                     ? draw_index_indirect->count_addr
                                                     : 0);
                        rasterizer->ScopeMarkerEnd();
                    } else {
                        rasterizer->DrawIndirect(true, indirect_args_addr, offset,
                                                 draw_index_indirect->stride,
                                                 draw_index_indirect->count,
                                                 draw_index_indirect->count_indirect_enable.Value()
                                                     ? draw_index_indirect->count_addr
                                                     : 0);
                    }
                }
                break;
            }
            case PM4ItOpcode::DispatchDirect: {
                const auto* dispatch_direct = reinterpret_cast<const PM4CmdDispatchDirect*>(header);
                auto& cs_program = GetCsRegs();
                cs_program.dim_x = dispatch_direct->dim_x;
                cs_program.dim_y = dispatch_direct->dim_y;
                cs_program.dim_z = dispatch_direct->dim_z;
                cs_program.dispatch_initiator = dispatch_direct->dispatch_initiator;
#ifdef __ANDROID__
                ExecutorNoteComputeDispatch(0x7f, cs_program, false);
#endif
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDumpCompute(base_addr, reinterpret_cast<uintptr_t>(header),
                                                   cs_program);
                }
                if (rasterizer && (cs_program.dispatch_initiator & 1)) {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
#endif
                    const auto cmd_address = reinterpret_cast<const void*>(header);
                    if (host_markers_enabled) {
                        rasterizer->ScopeMarkerBegin(
                            fmt::format("gfx:{}:DispatchDirect", cmd_address));
                        rasterizer->DispatchDirect();
                        rasterizer->ScopeMarkerEnd();
                    } else {
                        rasterizer->DispatchDirect();
                    }
                }
                break;
            }
            case PM4ItOpcode::DispatchIndirect: {
                const auto* dispatch_indirect =
                    reinterpret_cast<const PM4CmdDispatchIndirect*>(header);
                auto& cs_program = GetCsRegs();
                const auto offset = dispatch_indirect->data_offset;
                const auto size = sizeof(PM4CmdDispatchIndirect::GroupDimensions);
                if (DebugState.DumpingCurrentReg()) {
                    DebugState.PushRegsDumpCompute(base_addr, reinterpret_cast<uintptr_t>(header),
                                                   cs_program);
                }
                if (rasterizer && (cs_program.dispatch_initiator & 1)) {
#ifdef __ANDROID__
                    state->graphics_gpu_work_recorded = true;
#endif
                    const auto cmd_address = reinterpret_cast<const void*>(header);
                    if (host_markers_enabled) {
                        rasterizer->ScopeMarkerBegin(
                            fmt::format("gfx:{}:DispatchIndirect", cmd_address));
                        rasterizer->DispatchIndirect(indirect_args_addr, offset, size);
                        rasterizer->ScopeMarkerEnd();
                    } else {
                        rasterizer->DispatchIndirect(indirect_args_addr, offset, size);
                    }
                }
                break;
            }
            case PM4ItOpcode::NumInstances: {
                const auto* num_instances = reinterpret_cast<const PM4CmdDrawNumInstances*>(header);
                regs.num_instances.num_instances = num_instances->num_instances;
                break;
            }
            case PM4ItOpcode::IndexBase: {
                const auto* index_base = reinterpret_cast<const PM4CmdDrawIndexBase*>(header);
                regs.index_base_address.base_addr_lo = index_base->addr_lo;
                regs.index_base_address.base_addr_hi = index_base->addr_hi;
                break;
            }
            case PM4ItOpcode::IndexBufferSize: {
                const auto* index_size = reinterpret_cast<const PM4CmdDrawIndexBufferSize*>(header);
                regs.num_indices = index_size->num_indices;
                break;
            }
            case PM4ItOpcode::SetBase: {
                const auto* set_base = reinterpret_cast<const PM4CmdSetBase*>(header);
                ASSERT(set_base->base_index == PM4CmdSetBase::BaseIndex::DrawIndexIndirPatchTable);
                indirect_args_addr = set_base->Address<u64>();
                break;
            }
            case PM4ItOpcode::EventWrite: {
                const auto* event = reinterpret_cast<const PM4CmdEventWrite*>(header);
                LOG_DEBUG(Render, "Encountered EventWrite: event_type = {}, event_index = {}",
                          magic_enum::enum_name(event->event_type.Value()),
                          magic_enum::enum_name(event->event_index.Value()));
                if (event->event_type.Value() == EventType::SoVgtStreamoutFlush) {
                    regs.cp_strmout_cntl.offset_update_done = 1;
                } else if (event->event_index.Value() == EventIndex::ZpassDone) {
                    if (event->event_type.Value() == EventType::PixelPipeStatDump) {
                        static constexpr u64 OcclusionCounterValidMask = 0x8000000000000000ULL;
                        static constexpr u64 OcclusionCounterStep = 0x2FFFFFFULL;
                        u64* const results_base = event->Address<u64*>();
#ifdef __ANDROID__
                        if (ExecutorDeferredOcclusionQueryDumpEnabled() &&
                            executor_pm4_host_completion_ticks[0] != 0) {
                            if (DeferOcclusionQueryDumpForExecutor(
                                    state, results_base,
                                    pixel_counter | OcclusionCounterValidMask)) {
                                pixel_counter += OcclusionCounterStep;
                                break;
                            }
                            SynchronizePm4HostPacketForExecutor(0, PM4ItOpcode::EventWrite);
                        }
#endif
                        u64* results = results_base;
                        for (s32 i = 0; i < num_counter_pairs; ++i, results += 2) {
                            *results = pixel_counter | OcclusionCounterValidMask;
                        }
                        if (num_counter_pairs != 0) {
                            const u64 result_span =
                                (u64{num_counter_pairs - 1} * 2 + 1) * sizeof(u64);
                            InvalidateIndirectSnapshotsForWrite(
                                state, reinterpret_cast<VAddr>(results_base), result_span);
                        }
                        pixel_counter += OcclusionCounterStep;
                    }
                }
                break;
            }
            case PM4ItOpcode::EventWriteEos: {
                const auto* event_eos = reinterpret_cast<const PM4CmdEventWriteEos*>(header);
                if (rasterizer) {
                    rasterizer->ProcessDownloadImages();
                }
                if (event_eos->command == PM4CmdEventWriteEos::Command::GdsStore) {
                    ASSERT(event_eos->size == 1);
                    if (rasterizer) {
                        rasterizer->Finish();
                        const u32 value = rasterizer->ReadDataFromGds(event_eos->gds_index);
                        auto* const destination = event_eos->Address();
                        *destination = value;
                        InvalidateIndirectSnapshotsForWrite(
                            state, reinterpret_cast<VAddr>(destination), sizeof(value));
                    }
                } else {
                    const bool defer_completion =
#ifdef __ANDROID__
                        rasterizer && ExecutorBoundedRasterizerPipeline();
#else
                        false;
#endif
                    if (defer_completion) {
                        InvalidateIndirectSnapshotsForWrite(
                            state, reinterpret_cast<VAddr>(event_eos->Address()), sizeof(u32));
                    }
#ifdef __ANDROID__
                    const u64 completion_tick =
                        defer_completion ? ArmGpuCompletionTickForExecutor() : 0;
#else
                    constexpr u64 completion_tick = 0;
#endif
                    auto signal_eos = [this, state, packet = *event_eos,
                                       invalidate_snapshot = !defer_completion,
                                       completion_tick] {
                        packet.SignalFence(
                            [this, state, invalidate_snapshot,
                             completion_tick](void* address, u64 data, u32 num_bytes) {
                                if (ExecutorWriteFenceToCpuAddress("eos", address, data,
                                                                   num_bytes)) {
                                    if (invalidate_snapshot) {
                                        InvalidateIndirectSnapshotsForWrite(
                                            state, reinterpret_cast<VAddr>(address), num_bytes);
                                    }
#ifdef __ANDROID__
                                    CompletePendingCompletionWriteForExecutor(
                                        reinterpret_cast<VAddr>(address), data,
                                        Pm4Engine::Graphics, num_bytes, completion_tick);
#endif
                                }
                            });
                    };
#ifdef __ANDROID__
                    if (defer_completion) {
                        if (completion_tick != 0) {
                            RecordCompletionWriteForExecutor(
                                state, Pm4Engine::Graphics,
                                reinterpret_cast<VAddr>(event_eos->Address()),
                                event_eos->DataDWord(), sizeof(u32), completion_tick);
                            if (ExecutorTypedGpuCompletionBatchEnabled()) {
                                QueueTypedGpuCompletionForExecutor({
                                    .state = state,
                                    .address = reinterpret_cast<VAddr>(event_eos->Address()),
                                    .value = event_eos->DataDWord(),
                                    .gpu_tick = completion_tick,
                                    .data_select = static_cast<u32>(DataSelect::Data32Low),
                                    .kind = ExecutorGpuCompletionKind::GraphicsEos,
                                    .invalidate_snapshot = !defer_completion,
                                });
                            } else {
                                QueueGpuCompletionForExecutor(completion_tick,
                                                             std::move(signal_eos));
                            }
                        } else {
                            signal_eos();
                        }
                    } else
#endif
                    {
                        signal_eos();
                    }
                }
                break;
            }
            case PM4ItOpcode::EventWriteEop: {
                const auto* event_eop = reinterpret_cast<const PM4CmdEventWriteEop*>(header);
                if (rasterizer) {
                    rasterizer->ProcessDownloadImages();
                }
#ifdef __ANDROID__
                const u32 eop_offset_dw = static_cast<u32>(
                    reinterpret_cast<const u32*>(header) - reinterpret_cast<const u32*>(base_addr));
                const u32 eop_int_sel = static_cast<u32>(event_eop->int_sel.Value());
                const u32 eop_data_sel = static_cast<u32>(event_eop->data_sel.Value());
                const u64 eop_address = reinterpret_cast<uintptr_t>(event_eop->Address<u32>());
                ExecutorEopTraceParserEop(base_addr, eop_trace_dcb_dw, eop_offset_dw, eop_int_sel,
                                          eop_data_sel, eop_address);
                const bool defer_completion =
                    rasterizer && ExecutorBoundedRasterizerPipeline();
                const u32 eop_write_size = [&] {
                    switch (event_eop->data_sel.Value()) {
                    case DataSelect::None:
                        return 0u;
                    case DataSelect::Data32Low:
                        return static_cast<u32>(sizeof(u32));
                    case DataSelect::Data64:
                    case DataSelect::GpuClock64:
                    case DataSelect::PerfCounter:
                        return static_cast<u32>(sizeof(u64));
                    default:
                        return 0u;
                    }
                }();
                if (defer_completion && eop_write_size != 0) {
                    InvalidateIndirectSnapshotsForWrite(
                        state, reinterpret_cast<VAddr>(event_eop->Address<u32>()),
                        eop_write_size);
                }
                const u64 completion_tick =
                    defer_completion ? ArmGpuCompletionTickForExecutor() : 0;
                auto signal_eop =
                    [this, state, packet = *event_eop,
                     eop_dcb = reinterpret_cast<uintptr_t>(base_addr), eop_trace_dcb_dw,
                     eop_offset_dw, eop_int_sel, eop_data_sel, eop_address,
                     invalidate_snapshot = !defer_completion, completion_tick] {
                        packet.SignalFence(
                            [this, state, invalidate_snapshot,
                             completion_tick](void* address, u64 data, u32 num_bytes) {
                                if (ExecutorWriteFenceToCpuAddress("eop", address, data,
                                                                   num_bytes)) {
                                    if (invalidate_snapshot) {
                                        InvalidateIndirectSnapshotsForWrite(
                                            state, reinterpret_cast<VAddr>(address), num_bytes);
                                    }
                                    CompletePendingCompletionWriteForExecutor(
                                        reinterpret_cast<VAddr>(address), data,
                                        Pm4Engine::Graphics, num_bytes, completion_tick);
                                }
                            },
                            [eop_dcb, eop_trace_dcb_dw, eop_offset_dw, eop_int_sel,
                             eop_data_sel, eop_address] {
                                ExecutorEopTraceIrqSignal(
                                    eop_dcb, eop_trace_dcb_dw, eop_offset_dw, eop_int_sel,
                                    eop_data_sel, eop_address);
                                Platform::IrqC::Instance()->Signal(
                                    Platform::InterruptId::GfxEop);
                            });
                    };
                if (defer_completion) {
                    if (completion_tick != 0) {
                        if (event_eop->data_sel.Value() == DataSelect::Data32Low) {
                            RecordCompletionWriteForExecutor(
                                state, Pm4Engine::Graphics,
                                reinterpret_cast<VAddr>(event_eop->Address<u32>()),
                                event_eop->DataDWord(), sizeof(u32), completion_tick);
                        } else if (event_eop->data_sel.Value() == DataSelect::Data64) {
                            RecordCompletionWriteForExecutor(
                                state, Pm4Engine::Graphics,
                                reinterpret_cast<VAddr>(event_eop->Address<u32>()),
                                event_eop->DataQWord(), sizeof(u64), completion_tick);
                        }
                        if (ExecutorTypedGpuCompletionBatchEnabled()) {
                            QueueTypedGpuCompletionForExecutor({
                                .state = state,
                                .address = eop_address,
                                .value = event_eop->DataQWord(),
                                .gpu_tick = completion_tick,
                                .trace_dcb = reinterpret_cast<uintptr_t>(base_addr),
                                .trace_dcb_dw = eop_trace_dcb_dw,
                                .trace_offset_dw = eop_offset_dw,
                                .data_select = eop_data_sel,
                                .interrupt_select = eop_int_sel,
                                .kind = ExecutorGpuCompletionKind::GraphicsEop,
                                .invalidate_snapshot = !defer_completion,
                            });
                        } else {
                            QueueGpuCompletionForExecutor(completion_tick,
                                                         std::move(signal_eop));
                        }
                        if (event_eop->data_sel.Value() == DataSelect::Data32Low ||
                            event_eop->data_sel.Value() == DataSelect::Data64) {
                            state->cpu_visible_graphics_eop_queued = true;
                        }
                    } else {
                        signal_eop();
                    }
                } else {
                    signal_eop();
                }
#else
                event_eop->SignalFence(
                    [this, state](void* address, u64 data, u32 num_bytes) {
                        if (ExecutorWriteFenceToCpuAddress("eop", address, data, num_bytes)) {
                            InvalidateIndirectSnapshotsForWrite(
                                state, reinterpret_cast<VAddr>(address), num_bytes);
                        }
                    },
                    [] { Platform::IrqC::Instance()->Signal(Platform::InterruptId::GfxEop); });
#endif
                break;
            }
            case PM4ItOpcode::DmaData: {
                const auto* dma_data = reinterpret_cast<const PM4DmaData*>(header);
                const bool accurate_dma_timing =
                    Common::GetCpuTuningPolicy().accurate_dma_timing != 0;
#ifdef __ANDROID__
                const bool cpu_mirrored = ExecutorMirrorDmaDataToCpuBacking(*dma_data, "gfx");
                const char* dma_decision = "exec";
                if (dma_data->dst_addr_lo == 0x3022C) {
                    dma_decision = "skip-magic-dst";
                    ExecutorLogMagicDmaPayload(*dma_data, "gfx", exec_live_summary.last_off_dw);
                } else if (!rasterizer) {
                    dma_decision = "skip-no-rasterizer";
                }
                ExecutorLogLiveDmaData(*dma_data, "gfx", exec_live_summary.last_off_dw,
                                       cpu_mirrored, dma_decision);
#endif
                if (dma_data->dst_addr_lo == 0x3022C || !rasterizer) {
                    break;
                }
#ifdef __ANDROID__
                state->graphics_gpu_work_recorded = true;
#endif
                if (dma_data->src_sel == DmaDataSrc::Data && dma_data->dst_sel == DmaDataDst::Gds) {
                    rasterizer->FillBuffer(dma_data->dst_addr_lo, dma_data->NumBytes(),
                                           dma_data->data, true, ExecutorGpuOnlyGdsFillEnabled() ||
                                               ExecutorGpuGdsDmaEnabled());
#ifdef __ANDROID__
                    if (ExecutorGpuOnlyGdsFillPacket(header, packet_words)) {
                        RecordGpuOnlyGdsFillForExecutor(*dma_data, 0);
                    }
#endif
                } else if ((dma_data->src_sel == DmaDataSrc::Memory ||
                            dma_data->src_sel == DmaDataSrc::MemoryUsingL2) &&
                           dma_data->dst_sel == DmaDataDst::Gds) {
                    rasterizer->CopyBuffer(dma_data->dst_addr_lo, dma_data->SrcAddress<VAddr>(),
                                           dma_data->NumBytes(), true, false,
                                           !accurate_dma_timing);
                } else if (dma_data->src_sel == DmaDataSrc::Data &&
                           (dma_data->dst_sel == DmaDataDst::Memory ||
                            dma_data->dst_sel == DmaDataDst::MemoryUsingL2)) {
                    rasterizer->FillBuffer(dma_data->DstAddress<VAddr>(), dma_data->NumBytes(),
                                           dma_data->data, false);
                } else if (dma_data->src_sel == DmaDataSrc::Gds &&
                           (dma_data->dst_sel == DmaDataDst::Memory ||
                            dma_data->dst_sel == DmaDataDst::MemoryUsingL2)) {
                    rasterizer->CopyBuffer(dma_data->DstAddress<VAddr>(), dma_data->src_addr_lo,
                                           dma_data->NumBytes(), false, true,
                                           !accurate_dma_timing);
                } else if ((dma_data->src_sel == DmaDataSrc::Memory ||
                            dma_data->src_sel == DmaDataSrc::MemoryUsingL2) &&
                           (dma_data->dst_sel == DmaDataDst::Memory ||
                            dma_data->dst_sel == DmaDataDst::MemoryUsingL2)) {
                    rasterizer->CopyBuffer(dma_data->DstAddress<VAddr>(),
                                           dma_data->SrcAddress<VAddr>(), dma_data->NumBytes(),
                                           false, false, !accurate_dma_timing);
                } else {
                    UNREACHABLE_MSG("WriteData src_sel = {}, dst_sel = {}",
                                    u32(dma_data->src_sel.Value()), u32(dma_data->dst_sel.Value()));
                }
                if (accurate_dma_timing) {
                    rasterizer->FlushPendingGnmDmaTransfers();
                    Common::NoteCpuTuningEvent(Common::CpuTuningEvent::DmaDelays);
                }
                break;
            }
            case PM4ItOpcode::WriteData: {
                const auto* write_data = reinterpret_cast<const PM4CmdWriteData*>(header);
                ASSERT(write_data->dst_sel.Value() == 2 || write_data->dst_sel.Value() == 5);
                const u32 data_size = (header->type3.count.Value() - 2) * 4;
                void* address = write_data->Address<void*>();
                if (!write_data->wr_one_addr.Value()) {
#ifdef __ANDROID__
                    if (kTracePm4) {
                        const uintptr_t raw_addr = reinterpret_cast<uintptr_t>(address);
                        const uintptr_t canonical_addr =
                            Libraries::VideoOut::VideoOutPort::CanonicalLabelAddress(raw_addr);
                        const uintptr_t label_start =
                            vo_port ? Libraries::VideoOut::VideoOutPort::CanonicalLabelAddress(
                                          reinterpret_cast<uintptr_t>(vo_port->buffer_labels.data()))
                                    : 0;
                        const uintptr_t label_end =
                            vo_port ? label_start + sizeof(vo_port->buffer_labels) : 0;
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_WRITEDATA] raw=0x%llx canonical=0x%llx size=%u dst=%u labelStart=0x%llx labelEnd=0x%llx isVo=%u data0=0x%08x",
                                            static_cast<unsigned long long>(raw_addr),
                                            static_cast<unsigned long long>(canonical_addr),
                                            data_size, write_data->dst_sel.Value(),
                                            static_cast<unsigned long long>(label_start),
                                            static_cast<unsigned long long>(label_end),
                                            vo_port && vo_port->IsVoLabel(static_cast<const u64*>(address)) ? 1u : 0u,
                                            data_size ? write_data->data[0] : 0u);
                    }
#endif
                    bool is_vo_label =
                        vo_port && vo_port->IsVoLabel(static_cast<const u64*>(address));
#ifdef __ANDROID__
                    if (!is_vo_label && LooksLikeAndroidHostPointer(address)) {
                        if (kTracePm4) {
                            __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                                "[EXECUTOR_PM4_WRITEDATA] skip_unowned_host_write_pre_alias raw=0x%llx size=%u data0=0x%08x",
                                                static_cast<unsigned long long>(
                                                    reinterpret_cast<uintptr_t>(address)),
                                                data_size,
                                                data_size ? write_data->data[0] : 0u);
                        }
                        break;
                    }
#endif
                    bool wrote_alias = false;
#ifdef __ANDROID__
                    if (kTracePm4) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_WRITEDATA] before_alias");
                    }
#endif
                    wrote_alias = Libraries::VideoOut::ExecutorTryWriteVoLabelAlias(
                        address, write_data->data, data_size);
#ifdef __ANDROID__
                    if (kTracePm4) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_WRITEDATA] after_alias hit=%u",
                                            wrote_alias ? 1u : 0u);
                    }
#endif
                    if (wrote_alias) {
                        break;
                    }
#ifdef __ANDROID__
                    if (kTracePm4) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_WRITEDATA] before_port_label_check");
                    }
#endif
#ifdef __ANDROID__
                    if (kTracePm4) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_WRITEDATA] after_port_label_check hit=%u",
                                            is_vo_label ? 1u : 0u);
                    }
#endif
                    if (is_vo_label) {
#ifdef __ANDROID__
                        if (kTracePm4) {
                            __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                                "[EXECUTOR_PM4_WRITEDATA] before_vo_label_write");
                        }
#endif
                        if (vo_port->TryWriteVoLabel(address, write_data->data, data_size)) {
#ifdef __ANDROID__
                            if (kTracePm4) {
                                __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                                    "[EXECUTOR_PM4_WRITEDATA] after_vo_label_write");
                            }
#endif
                            break;
                        }
                    }
#ifdef __ANDROID__
                    if (kTracePm4) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_WRITEDATA] before_hostptr_filter");
                    }
                    if (LooksLikeAndroidHostPointer(address)) {
                        if (kTracePm4) {
                            __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                                "[EXECUTOR_PM4_WRITEDATA] skip_unowned_host_write raw=0x%llx size=%u data0=0x%08x",
                                                static_cast<unsigned long long>(
                                                    reinterpret_cast<uintptr_t>(address)),
                                                data_size,
                                                data_size ? write_data->data[0] : 0u);
                        }
                        break;
                    }
#endif
                    auto* memory = Core::Memory::Instance();
#ifdef __ANDROID__
                    if (kTracePm4) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_WRITEDATA] before_try_backing");
                    }
#endif
                    const bool wrote_backing =
                        memory && memory->TryWriteBacking(address, write_data->data, data_size);
                    if (wrote_backing) {
                        InvalidateIndirectSnapshotsForWrite(
                            state, reinterpret_cast<VAddr>(address), data_size);
                    }
#ifdef __ANDROID__
                    if (ExecutorLiveGnmChecks()) {
                        static u32 logged_write_data = 0;
                        if (logged_write_data++ < 64) {
                            __android_log_print(
                                ANDROID_LOG_INFO, "LSX4Native",
                                "[EXECUTOR_LIVE_PM4_WRITEDATA_WRITE] phase=gfx result=%s raw=0x%llx "
                                "size=%u dstSel=%u data0=0x%08x",
                                wrote_backing ? "memory_backing" : "miss",
                                static_cast<unsigned long long>(
                                    reinterpret_cast<uintptr_t>(address)),
                                data_size, write_data->dst_sel.Value(),
                                data_size ? write_data->data[0] : 0u);
                        }
                    }
#endif
                    if (!wrote_backing) {
#ifdef __ANDROID__
                        if (kTracePm4) {
                            __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                                "[EXECUTOR_PM4_WRITEDATA] skip_unowned_host_write raw=0x%llx size=%u data0=0x%08x",
                                                static_cast<unsigned long long>(
                                                    reinterpret_cast<uintptr_t>(address)),
                                                data_size,
                                                data_size ? write_data->data[0] : 0u);
                        }
#else
                        std::memcpy(address, write_data->data, data_size);
                        InvalidateIndirectSnapshotsForWrite(
                            state, reinterpret_cast<VAddr>(address), data_size);
#endif
                    }
                } else {
                    UNREACHABLE();
                }
                break;
            }
            case PM4ItOpcode::CopyData: {
                const auto* copy_data = reinterpret_cast<const PM4CmdCopyData*>(header);
                LOG_WARNING(Render,
                            "unhandled IT_COPY_DATA src_sel = {}, dst_sel = {}, "
                            "count_sel = {}, wr_confirm = {}, engine_sel = {}",
                            u32(copy_data->src_sel.Value()), u32(copy_data->dst_sel.Value()),
                            copy_data->count_sel.Value(), copy_data->wr_confirm.Value(),
                            u32(copy_data->engine_sel.Value()));
                break;
            }
            case PM4ItOpcode::MemSemaphore: {
                const auto* mem_semaphore = reinterpret_cast<const PM4CmdMemSemaphore*>(header);
                const VAddr semaphore_address = mem_semaphore->Address<VAddr>();
                if (mem_semaphore->IsSignaling()) {
                    mem_semaphore->Signal();
                    InvalidateIndirectSnapshotsForWrite(state, semaphore_address, sizeof(u64));
                } else {
                    while (!mem_semaphore->Signaled() && !state->abort) {
                        YIELD_GFX();
                    }
                    if (!state->abort) {
                        mem_semaphore->Decrement();
                        InvalidateIndirectSnapshotsForWrite(state, semaphore_address, sizeof(u64));
                    }
                }
                break;
            }
            case PM4ItOpcode::AcquireMem: {
                break;
            }
            case PM4ItOpcode::Rewind: {
                if (!rasterizer) {
                    break;
                }
                if (packet_words != sizeof(PM4CmdRewind) / sizeof(u32)) {
                    state->abort = true;
                    break;
                }
                const PM4CmdRewind* rewind = reinterpret_cast<const PM4CmdRewind*>(header);
                bool ready = rewind->Valid();
                while (!ready && !state->abort && !IsRendererTerminal()) {
                    if (!RefreshRewindAtEncounter(logical_dcb_base, base_addr, dcb, owned_dcb,
                                                   ready)) {
                        state->abort = true;
                        LOG_ERROR(Lib_GnmDriver, "Invalid graphics REWIND publication");
                        break;
                    }
                    if (ready) {
                        descriptor_plan.reset();
                        descriptor_candidate.reset();
                        state->submit_snapshots.clear();
                        break;
                    }
                    YIELD_GFX();
                }
                break;
            }
            case PM4ItOpcode::WaitRegMem: {
                constexpr size_t WaitPacketWords =
                    sizeof(PM4CmdWaitRegMem) / sizeof(u32);
                if (packet_words != WaitPacketWords) {
                    state->abort = true;
                    LOG_ERROR(Lib_GnmDriver,
                              "Malformed graphics WAIT_REG_MEM packet size: words={}",
                              packet_words);
                    break;
                }
                const auto* wait_reg_mem = reinterpret_cast<const PM4CmdWaitRegMem*>(header);
                if (!ValidateWaitRegMemPacket(*wait_reg_mem, packet_words,
                                              regs.reg_array.size(), false)) {
                    state->abort = true;
                    LOG_ERROR(Lib_GnmDriver,
                              "Malformed graphics WAIT_REG_MEM packet: words={}, function={}, "
                              "mem_space={}, reg={:#x}",
                              packet_words, static_cast<u32>(wait_reg_mem->function.Value()),
                              static_cast<u32>(wait_reg_mem->mem_space.Value()),
                              wait_reg_mem->Reg());
                    break;
                }
                if (wait_reg_mem->function.Value() == PM4CmdWaitRegMem::Function::Always) {
                    break;
                }
                const u64* wait_addr = wait_reg_mem->Address<u64*>();
#ifdef __ANDROID__
                if (kLiveChecks && exec_live_summary.waits <= 32) {
                    __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                        "[EXECUTOR_LIVE_PM4_WAIT] off=%zu memSpace=%u func=%u "
                                        "addr=0x%llx ref=0x%x mask=0x%x",
                                        exec_live_summary.last_off_dw,
                                        (unsigned)wait_reg_mem->mem_space.Value(),
                                        (unsigned)wait_reg_mem->function.Value(),
                                        (unsigned long long)reinterpret_cast<uintptr_t>(wait_addr),
                                        wait_reg_mem->ref, wait_reg_mem->mask);
                }
                // Consult the completion sidecar before touching the watched guest page.
                // Reading the page first turns every already-known EOP/EOS dependency into
                // a synchronous 4 KiB GPU->CPU download and timeline wait.  The recorded
                // completion tick carries the same ordering contract entirely on the GPU.
                const u64 sidecar_dependency_tick = ConsumeCompletionWaitForExecutor(
                    state, Pm4Engine::Graphics, *wait_reg_mem);
                if (sidecar_dependency_tick != 0) {
                    OrderGpuWorkAfterCompletionForExecutor(sidecar_dependency_tick, 0);
                    ++executor_logical_wait_count;
                    break;
                }
#endif
                u32 wait_value{};
#ifdef __ANDROID__
                auto wait_source =
                    ExecutorReadWaitRegMemValue(*wait_reg_mem, regs.reg_array, &wait_value);
                if (wait_source == ExecutorWaitValueSource::Unresolved) {
                    static std::atomic<u32> unresolved_wait_logs{0};
                    if (unresolved_wait_logs.fetch_add(1, std::memory_order_relaxed) < 16) {
                        __android_log_print(
                            ANDROID_LOG_ERROR, "LSX4Native",
                            "[EXECUTOR_PM4_WAIT_UNMAPPED] engine=gfx addr=0x%llx "
                            "function=%u ref=0x%x mask=0x%x",
                            static_cast<unsigned long long>(
                                reinterpret_cast<uintptr_t>(wait_addr)),
                            static_cast<u32>(wait_reg_mem->function.Value()), wait_reg_mem->ref,
                            wait_reg_mem->mask);
                    }
                    state->abort = true;
                    break;
                }
                if (kLiveChecks && exec_live_summary.waits <= 32) {
                    __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                        "[EXECUTOR_LIVE_PM4_WAIT_VALUE] off=%zu src=%s "
                                        "value=0x%x pass=%u",
                                        exec_live_summary.last_off_dw,
                                        ExecutorWaitValueSourceName(wait_source), wait_value,
                                        TestWaitRegMemValue(*wait_reg_mem, wait_value) ? 1u : 0u);
                }
#else
                const auto wait_source = ExecutorWaitValueSource::Unresolved;
#endif
#ifdef __ANDROID__
                const bool untracked_wait_pending =
                    !TestWaitRegMemValue(*wait_reg_mem, wait_value);
                bool untracked_gpu_publication_deferred = false;
                const bool untracked_gpu_publication_managed =
                    untracked_wait_pending &&
                    ExecutorWaitValueSourceIsManagedMemory(wait_source);
                const auto untracked_wait_start =
                    untracked_wait_pending ? std::chrono::steady_clock::now()
                                           : std::chrono::steady_clock::time_point{};
                SCOPE_EXIT {
                    if (untracked_wait_pending) {
                        const u64 elapsed_ns = static_cast<u64>(
                            std::chrono::duration_cast<std::chrono::nanoseconds>(
                                std::chrono::steady_clock::now() - untracked_wait_start)
                                .count());
                        ++executor_untracked_wait_stalls;
                        executor_untracked_wait_stall_ns += elapsed_ns;
                        executor_untracked_wait_stall_max_ns =
                            std::max(executor_untracked_wait_stall_max_ns, elapsed_ns);
                    }
                };
                if (untracked_wait_pending &&
                    SynchronizeUntrackedMemoryWaitForExecutor(
                        *wait_reg_mem, wait_value,
                        ExecutorWaitValueSourceIsManagedMemory(wait_source),
                        untracked_gpu_publication_deferred)) {
                    ++executor_logical_wait_count;
                    break;
                }
                const bool completion_wait_stall =
                    !untracked_gpu_publication_managed &&
                    executor_completion_flush_pending &&
                    !TestWaitRegMemValue(*wait_reg_mem, wait_value);
                const auto completion_wait_start =
                    completion_wait_stall ? std::chrono::steady_clock::now()
                                          : std::chrono::steady_clock::time_point{};
                bool completion_wait_recorded = false;
                const auto record_completion_wait = [&] {
                    if (!completion_wait_stall || completion_wait_recorded) {
                        return;
                    }
                    completion_wait_recorded = true;
                    const u64 elapsed_ns = static_cast<u64>(
                        std::chrono::duration_cast<std::chrono::nanoseconds>(
                            std::chrono::steady_clock::now() - completion_wait_start)
                            .count());
                    ++executor_completion_wait_stalls;
                    executor_completion_wait_stall_ns += elapsed_ns;
                    executor_completion_wait_stall_max_ns =
                        std::max(executor_completion_wait_stall_max_ns, elapsed_ns);
                };
                if (!untracked_gpu_publication_managed &&
                    executor_completion_flush_pending &&
                    !TestWaitRegMemValue(*wait_reg_mem, wait_value)) {
                    FlushGpuCompletionBatchForExecutor(false, true);
                }
#endif
                if (wait_reg_mem->mem_space.Value() == PM4CmdWaitRegMem::MemSpace::Memory &&
                    wait_source == ExecutorWaitValueSource::VoLabelAlias) {
                    bool can_park_gpu_thread = false;
                    if (vo_port != nullptr) {
                        auto& gfx_queue = mapped_queues[GfxQueueId];
                        can_park_gpu_thread =
                            num_submits.load(std::memory_order_acquire) == gfx_queue.submits.size();
                    }
                    if (can_park_gpu_thread) {
                        vo_port->WaitVoLabel([&] {
                            return vo_port->TryReadVoLabelLocked(
                                       wait_addr, &wait_value, sizeof(wait_value)) &&
                                   TestWaitRegMemValue(*wait_reg_mem, wait_value);
                        });
                        record_completion_wait();
                        break;
                    }
                    u32 local_yields = 0;
                    while ((!Libraries::VideoOut::ExecutorTryReadVoLabelAlias(wait_addr,
                                                                              &wait_value) ||
                            !TestWaitRegMemValue(*wait_reg_mem, wait_value)) &&
                           !state->abort) {
#ifdef __ANDROID__
                        ++exec_live_summary.wait_yields;
                        ++local_yields;
                        if (kLiveChecks && ExecutorShouldLogWaitYield(local_yields)) {
                            __android_log_print(
                                ANDROID_LOG_INFO, "LSX4Native",
                                "[EXECUTOR_LIVE_PM4_WAIT_YIELD] kind=vo_alias "
                                "off=%zu yields=%u value=0x%x ref=0x%x mask=0x%x",
                                exec_live_summary.last_off_dw, local_yields, wait_value,
                                wait_reg_mem->ref, wait_reg_mem->mask);
                        }
#endif
                        YIELD_GFX();
                    }
                    record_completion_wait();
                    break;
                }
                if (wait_reg_mem->mem_space.Value() == PM4CmdWaitRegMem::MemSpace::Memory &&
                    ExecutorWaitValueSourceIsManagedMemory(wait_source)) {
                    u32 local_yields = 0;
                    while (!state->abort &&
                           !TestWaitRegMemValue(*wait_reg_mem, wait_value)) {
#ifdef __ANDROID__
                        ++exec_live_summary.wait_yields;
                        ++local_yields;
                        if (kLiveChecks && ExecutorShouldLogWaitYield(local_yields)) {
                            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                                "[EXECUTOR_LIVE_PM4_WAIT_YIELD] kind=managed_memory "
                                                "off=%zu yields=%u value=0x%x ref=0x%x mask=0x%x",
                                                exec_live_summary.last_off_dw, local_yields,
                                                wait_value, wait_reg_mem->ref,
                                                wait_reg_mem->mask);
                        }
#endif
#ifdef __ANDROID__
                        ParkMemoryWaitForExecutor(GfxQueueId, *wait_reg_mem,
                                                  untracked_gpu_publication_deferred);
#endif
                        YIELD_GFX();
#ifdef __ANDROID__
                        wait_source = ExecutorReadWaitRegMemValue(
                            *wait_reg_mem, regs.reg_array, &wait_value);
                        if (!ExecutorWaitValueSourceIsManagedMemory(wait_source)) {
                            state->abort = true;
                            break;
                        }
#endif
                    }
                    record_completion_wait();
                    break;
                }
                if (vo_port && vo_port->IsVoLabel(wait_addr)) {
                    bool can_park_gpu_thread = false;
                    {
                        auto& gfx_queue = mapped_queues[GfxQueueId];
                        can_park_gpu_thread =
                            num_submits.load(std::memory_order_acquire) == gfx_queue.submits.size();
                    }
                    if (can_park_gpu_thread) {
                        vo_port->WaitVoLabel([&] {
                            u32 v = 0;
                            return vo_port->TryReadVoLabelLocked(wait_addr, &v, sizeof(v)) &&
                                   TestWaitRegMemValue(*wait_reg_mem, v);
                        });
                        record_completion_wait();
                        break;
                    }
                }
                u32 local_yields = 0;
#ifdef __ANDROID__
                while (!TestWaitRegMemValue(*wait_reg_mem, wait_value) && !state->abort) {
                    ++exec_live_summary.wait_yields;
                    ++local_yields;
                    if (kLiveChecks && ExecutorShouldLogWaitYield(local_yields)) {
                        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                            "[EXECUTOR_LIVE_PM4_WAIT_YIELD] kind=generic off=%zu "
                                            "yields=%u src=%s value=0x%x ref=0x%x mask=0x%x",
                                            exec_live_summary.last_off_dw, local_yields,
                                            ExecutorWaitValueSourceName(wait_source), wait_value,
                                            wait_reg_mem->ref, wait_reg_mem->mask);
                    }
                    YIELD_GFX();
                    wait_source = ExecutorReadWaitRegMemValue(
                        *wait_reg_mem, regs.reg_array, &wait_value);
                    if (wait_source == ExecutorWaitValueSource::Unresolved) {
                        state->abort = true;
                        break;
                    }
                }
#else
                while (!wait_reg_mem->Test(regs.reg_array) && !state->abort) {
                    ++local_yields;
                    YIELD_GFX();
                }
#endif
                record_completion_wait();
                break;
            }
            case PM4ItOpcode::IndirectBuffer: {
                if (packet_words != sizeof(PM4CmdIndirectBuffer) / sizeof(u32)) {
                    state->abort = true;
                    LOG_ERROR(Lib_GnmDriver, "Malformed graphics indirect-buffer packet size {}",
                              packet_words);
                    break;
                }
                const auto* indirect_buffer = reinterpret_cast<const PM4CmdIndirectBuffer*>(header);
                const VAddr address =
                    reinterpret_cast<VAddr>(indirect_buffer->Address<const u32>());
                const u32 num_words = indirect_buffer->ib_size.Value();
                const bool chain = indirect_buffer->chain.Value() != 0;
                std::vector<u32> child;
                if (!CopyIndirectAtEncounter(Pm4Engine::Graphics, address, num_words, child, state,
                                             ib_depth + 1)) {
                    break;
                }
                if (chain) {
                    if (++chain_hops > 4096) {
                        state->abort = true;
                        break;
                    }
                    if (descriptor_candidate && !state->abort) {
                        RememberPm4DescriptorPlan(std::move(descriptor_candidate));
                    }
                    owned_dcb = std::move(child);
                    dcb = std::span<const u32>{owned_dcb};
                    base_addr = reinterpret_cast<uintptr_t>(dcb.data());
                    logical_dcb_base = address;
                    bind_descriptor_plan();
#ifdef __ANDROID__
                    eop_trace_dcb_dw = static_cast<u32>(dcb.size());
#endif
                    continue;
                }
                auto task = ProcessGraphics({}, {}, std::move(child), {}, state, ib_depth + 1,
                                            &ce_task, address);
                SCOPE_EXIT {
                    if (task.handle) {
                        task.handle.destroy();
                    }
                };
                RESUME_GFX(task);

                while (!task.handle.done()) {
                    YIELD_GFX();
                    RESUME_GFX(task);
                }
                break;
            }
            case PM4ItOpcode::IncrementDeCounter: {
                ++cblock.de_count;
                break;
            }
            case PM4ItOpcode::WaitOnCeCounter: {
                if (!ce_task.handle) {
                    state->abort = true;
                    LOG_ERROR(Lib_GnmDriver,
                              "WAIT_ON_CE_COUNTER encountered without a root constant-engine task");
                    break;
                }
                u32 local_yields = 0;
                while (cblock.ce_count <= cblock.de_count && !ce_task.handle.done() &&
                       !state->abort) {
#ifdef __ANDROID__
                    ++exec_live_summary.wait_yields;
                    ++local_yields;
                    if (kLiveChecks &&
                        (local_yields == 1 || local_yields == 64 || local_yields == 4096)) {
                        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                            "[EXECUTOR_LIVE_PM4_WAIT_YIELD] kind=ce off=%zu "
                                            "yields=%u ce=%u de=%u",
                                            exec_live_summary.last_off_dw, local_yields,
                                            cblock.ce_count, cblock.de_count);
                    }
#endif
                    RESUME_GFX(ce_task);
                }
                break;
            }
            case PM4ItOpcode::PfpSyncMe: {
                if (rasterizer) {
                    rasterizer->CpSync();
                }
                break;
            }
            case PM4ItOpcode::StrmoutBufferUpdate: {
                const auto* strmout = reinterpret_cast<const PM4CmdStrmoutBufferUpdate*>(header);
                LOG_WARNING(Render_Vulkan,
                            "Unimplemented IT_STRMOUT_BUFFER_UPDATE, update_memory = {}, "
                            "source_select = {}, buffer_select = {}",
                            strmout->update_memory.Value(),
                            magic_enum::enum_name(strmout->source_select.Value()),
                            strmout->buffer_select.Value());
                break;
            }
            case PM4ItOpcode::GetLodStats: {
                LOG_WARNING(Render_Vulkan, "Unimplemented IT_GET_LOD_STATS");
                break;
            }
            case PM4ItOpcode::CondExec: {
                const auto* cond_exec = reinterpret_cast<const PM4CmdCondExec*>(header);
                if (cond_exec->command.Value() != 0) {
                    LOG_WARNING(Render, "IT_COND_EXEC used a reserved command");
                }
                const auto skip = *cond_exec->Address() == false;
                if (skip) {
                    const u64 skip_words =
                        static_cast<u64>(packet_words) + cond_exec->exec_count.Value();
                    if (skip_words > dcb.size()) [[unlikely]] {
                        state->abort = true;
                        LOG_ERROR(Lib_GnmDriver,
                                  "COND_EXEC skips past graphics PM4 stream: skip words={}, "
                                  "remaining words={}",
                                  skip_words, dcb.size());
                        break;
                    }
                    dcb = NextPacket(dcb, static_cast<std::size_t>(skip_words));
                    continue;
                }
                break;
            }
            default:
                state->abort = true;
                LOG_ERROR(Lib_GnmDriver,
                          "Unknown graphics PM4 type 3 opcode {:#x} with count {}",
                          static_cast<u32>(opcode), count);
                break;
            }
            dcb = NextPacket(dcb, packet_words);
            break;
        }
    }

#ifdef __ANDROID__
    flush_gnm_dma_batch();
#endif
    if (owns_ce_context && ce_task.handle && !ce_task.handle.done()) {
        while (!ce_task.handle.done() && !state->abort && !IsRendererTerminal()) {
            RESUME_GFX(ce_task);
        }
    }
    if (!state->abort && descriptor_candidate) {
        RememberPm4DescriptorPlan(std::move(descriptor_candidate));
    }

#ifdef __ANDROID__
    // A root graphics submission which only publishes a CPU-visible EOP is an
    // explicit guest synchronization submit. Deferring it until a later
    // draw/present deadlocks a guest which immediately polls the label. The
    // state is shared with indirect buffers, so every real draw, dispatch, DMA,
    // or flip in the full submission keeps the normal bounded batching path.
    const bool completion_only_eop_submit =
        ib_depth == 0 && !state->abort && state->cpu_visible_graphics_eop_queued &&
        !state->graphics_gpu_work_recorded;
    if (completion_only_eop_submit) {
        FlushGpuCompletionBatchForExecutor(true, false);
    }
    ExecutorEopTraceParserEnd(base_addr, eop_trace_dcb_dw);
    if (kTracePm4) {
        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                            "[EXECUTOR_PM4_TRACE] ProcessGraphics exit");
    }
    if (kLiveChecks) {
        __android_log_print(
            ANDROID_LOG_INFO, "LSX4Native",
            "[EXECUTOR_LIVE_PM4_END] packets=%u draws=%u dispatches=%u waits=%u waitYields=%u "
            "dma=%u writes=%u setCtx=%u setSh=%u setUcfg=%u indirect=%u events=%u "
            "lastOp=0x%02x lastOff=%zu",
            exec_live_summary.packets, exec_live_summary.draws, exec_live_summary.dispatches,
            exec_live_summary.waits, exec_live_summary.wait_yields, exec_live_summary.dma,
            exec_live_summary.writes, exec_live_summary.set_context, exec_live_summary.set_sh,
            exec_live_summary.set_uconfig, exec_live_summary.indirect, exec_live_summary.events,
            exec_live_summary.last_opcode, exec_live_summary.last_off_dw);
        if (exec_live_summary.draws == 0 && exec_live_summary.dispatches == 0) {
            __android_log_print(
                ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_LIVE_NO_DRAW_SUBMIT] packets=%u waits=%u waitYields=%u dma=%u "
                "writes=%u setCtx=%u setSh=%u setUcfg=%u lastOp=0x%02x lastOff=%zu",
                exec_live_summary.packets, exec_live_summary.waits, exec_live_summary.wait_yields,
                exec_live_summary.dma, exec_live_summary.writes, exec_live_summary.set_context,
                exec_live_summary.set_sh, exec_live_summary.set_uconfig,
                exec_live_summary.last_opcode, exec_live_summary.last_off_dw);
        }
    }
#endif
    FIBER_EXIT;
}

template <bool is_indirect>
Liverpool::Task Liverpool::ProcessCompute(std::span<const u32> acb, u32 vqid,
                                           std::vector<u32> owned_acb,
                                           Pm4SubmissionStatePtr state, u32 ib_depth,
                                           VAddr logical_acb_base) {
    if (logical_acb_base == 0) {
        logical_acb_base = reinterpret_cast<VAddr>(acb.data());
    }
    if (!owned_acb.empty()) {
        acb = std::span<const u32>{owned_acb};
    }
    if (!state) {
        state = std::make_shared<Pm4SubmissionState>();
    }
    FIBER_ENTER(acb_task_name[vqid]);
    if (ib_depth > 32) {
        state->abort = true;
        FIBER_EXIT;
        co_return;
    }
    u32 chain_hops = 0;
#ifdef __ANDROID__
    const bool kTracePm4 = ExecutorTracePm4();
#endif
    auto& queue = asc_queues[{vqid}];
    const bool host_markers_enabled = rasterizer && Config::getVkHostMarkersEnabled();
    bool advances_ring = !is_indirect;

    struct IndirectPatch {
        const PM4Header* header;
        VAddr indirect_addr;
    };
    boost::container::small_vector<IndirectPatch, 4> indirect_patches;

    auto base_addr = reinterpret_cast<VAddr>(acb.data());
    size_t acb_size = acb.size_bytes();
    const u32* descriptor_base = acb.data();
    std::shared_ptr<const Pm4DescriptorPlan> descriptor_plan;
    std::shared_ptr<const Pm4DescriptorPlan> descriptor_candidate;
    std::size_t descriptor_cursor = 0;
    const auto bind_descriptor_plan = [&] {
        descriptor_base = acb.data();
        descriptor_plan.reset();
        descriptor_candidate.reset();
        descriptor_cursor = 0;
        const bool immutable_stream = !owned_acb.empty() && acb.data() == owned_acb.data() &&
                                      acb.size() == owned_acb.size();
        if (!VideoCore::IsManagedVulkanDriverOptimization() ||
            !Pm4DescriptorCacheEnabled() || !immutable_stream ||
            queue.tmp_dwords != 0 || acb.empty() ||
            acb.size() > std::numeric_limits<u32>::max()) {
            return;
        }
        const auto layout_key = MakePm4LayoutKey(Pm4Engine::Compute, acb);
        descriptor_plan = FindPm4DescriptorPlan(layout_key, acb);
        if (!descriptor_plan && AdmitPm4DescriptorPlanBuild(layout_key)) {
            descriptor_candidate = BuildPm4DescriptorPlan(layout_key, acb);
        }
    };
    bind_descriptor_plan();
#ifdef __ANDROID__
    bool gnm_dma_batch_open = false;
    const auto flush_gnm_dma_batch = [&] {
        if (!gnm_dma_batch_open) {
            return;
        }
        if (rasterizer && !IsRendererTerminal()) {
            rasterizer->FlushPendingGnmDmaTransfers();
        }
        gnm_dma_batch_open = false;
    };
#endif
    while (!acb.empty() && !state->abort && !IsRendererTerminal()) {
        ProcessCommands();

        auto* header = reinterpret_cast<const PM4Header*>(acb.data());
        u32 packet_total_words = 1;
        u32 next_dw_off = 1;
        const Pm4PacketDescriptor* cached_descriptor = nullptr;
        if (descriptor_plan) {
            const std::size_t offset_words = static_cast<std::size_t>(acb.data() - descriptor_base);
            while (descriptor_cursor < descriptor_plan->packets.size() &&
                   descriptor_plan->packets[descriptor_cursor].offset_words < offset_words) {
                ++descriptor_cursor;
            }
            if (descriptor_cursor < descriptor_plan->packets.size()) {
                const auto& descriptor = descriptor_plan->packets[descriptor_cursor];
                if (descriptor.offset_words == offset_words &&
                    descriptor.packet_words <= acb.size()) {
                    cached_descriptor = &descriptor;
                }
            }
            if (cached_descriptor == nullptr) {
                ++pm4_descriptor_cache_layout_mismatches_;
                state->abort = true;
                LOG_ERROR(Lib_GnmDriver,
                          "Validated compute PM4 plan lost packet boundary at dword {}",
                          offset_words);
                break;
            }
        }
        const u32 packet_type = cached_descriptor ? cached_descriptor->type : header->type.Value();

        if (queue.tmp_dwords > 0) [[unlikely]] {
            if (!advances_ring || queue.tmp_dwords > queue.tmp_packet.size()) {
                state->abort = true;
                break;
            }
            header = reinterpret_cast<const PM4Header*>(queue.tmp_packet.data());
            if (header->type != 3) {
                state->abort = true;
                break;
            }
            packet_total_words = header->type3.NumWords() + 1;
            if (queue.tmp_dwords >= packet_total_words ||
                packet_total_words > queue.tmp_packet.size()) {
                state->abort = true;
                break;
            }
            next_dw_off = packet_total_words - queue.tmp_dwords;
            if (next_dw_off > acb.size()) {
                if (queue.tmp_dwords + acb.size() > queue.tmp_packet.size()) {
                    state->abort = true;
                    break;
                }
                std::memcpy(queue.tmp_packet.data() + queue.tmp_dwords, acb.data(),
                            acb.size_bytes());
                queue.tmp_dwords += static_cast<u32>(acb.size());
                *queue.read_addr += acb.size();
                *queue.read_addr %= queue.ring_size_dw;
                break;
            }
            std::memcpy(queue.tmp_packet.data() + queue.tmp_dwords, acb.data(),
                        next_dw_off * sizeof(u32));
            queue.tmp_dwords = 0;
        } else if (packet_type == 2) {
#ifdef __ANDROID__
            flush_gnm_dma_batch();
#endif
            acb = NextPacket(acb, next_dw_off);
            if (advances_ring) {
                *queue.read_addr += next_dw_off;
                *queue.read_addr %= queue.ring_size_dw;
            }
            continue;
        } else if (packet_type != 3) {
            state->abort = true;
            LOG_ERROR(Lib_GnmDriver, "Invalid compute PM4 type {}", packet_type);
            break;
        } else {
            packet_total_words = cached_descriptor ? cached_descriptor->packet_words
                                                   : header->type3.NumWords() + 1;
            next_dw_off = packet_total_words;
            if (next_dw_off > acb.size()) [[unlikely]] {
                if (!advances_ring || packet_total_words > queue.tmp_packet.size() ||
                    acb.size() > queue.tmp_packet.size()) {
                    state->abort = true;
                    break;
                }
                std::memcpy(queue.tmp_packet.data(), acb.data(), acb.size_bytes());
                queue.tmp_dwords = static_cast<u32>(acb.size());
                *queue.read_addr += acb.size();
                *queue.read_addr %= queue.ring_size_dw;
                break;
            }
        }

        const PM4ItOpcode opcode = cached_descriptor
                                       ? static_cast<PM4ItOpcode>(cached_descriptor->opcode)
                                       : header->type3.opcode;

#ifdef __ANDROID__
        if (executor_pm4_host_completion_ticks[vqid + 1] != 0 &&
            ((executor_pm4_gds_cp_sync_pending[vqid + 1] &&
              !ExecutorCanRecordAfterGdsCpSync(opcode)) ||
             ExecutorPm4UsesHostMemory(opcode, header, packet_total_words, true))) {
#if !defined(LSX4_PS5_DESKTOP_PATH)
            if (!state->abort && ParkPm4HostWaitForExecutor(vqid + 1)) {
                YIELD_ASC(vqid);
            }
#endif
            for (u32 attempt = 0; attempt < 8 && !state->abort &&
                                  ShouldYieldPm4HostAccessForExecutor(vqid + 1, attempt == 0);
                 ++attempt) {
                YIELD_ASC(vqid);
            }
            SynchronizePm4HostPacketForExecutor(vqid + 1, opcode);
            ExecutorRecordPm4HostDmaShape(opcode, header, packet_total_words, true);
            ExecutorRecordPm4HostStoreShape(opcode, header, packet_total_words, true, vo_port);
        }
        if (Pm4DiffTrace::Active()) {
            const std::span<const u32> packet{
                reinterpret_cast<const u32*>(header), packet_total_words};
            const u64 packet_hash =
                Pm4DiffTrace::HashWords(packet, 0x5041434b4554ull);
            state->diff_packet_prefix = Pm4DiffTrace::ExtendPrefix(
                state->diff_packet_prefix, packet_hash, 3u,
                static_cast<u32>(opcode), packet_total_words);
            Pm4DiffTrace::Packet(
                Pm4DiffTrace::Engine::Compute, state->diff_submit_sequence,
                ib_depth, ++state->diff_semantic_sequence, 3u,
                static_cast<u32>(opcode), packet, state->diff_packet_prefix,
                ExecutorPm4DiffAliasEpoch(), ExecutorPm4DiffWriteEpoch());
        }
        if (opcode == PM4ItOpcode::DmaData) {
            gnm_dma_batch_open = true;
        } else {
            flush_gnm_dma_batch();
        }
#endif
        const auto* it_body = reinterpret_cast<const u32*>(header) + 1;
        switch (opcode) {
        case PM4ItOpcode::Nop: {
            const auto* nop = reinterpret_cast<const PM4CmdNop*>(header);
            break;
        }
        case PM4ItOpcode::IndirectBuffer: {
            if (packet_total_words != sizeof(PM4CmdIndirectBuffer) / sizeof(u32)) {
                state->abort = true;
                LOG_ERROR(Lib_GnmDriver, "Malformed compute indirect-buffer packet size {}",
                          packet_total_words);
                break;
            }
            const auto* indirect_buffer = reinterpret_cast<const PM4CmdIndirectBuffer*>(header);
            const VAddr address =
                reinterpret_cast<VAddr>(indirect_buffer->Address<const u32>());
            const u32 num_words = indirect_buffer->ib_size.Value();
            const bool chain = indirect_buffer->chain.Value() != 0;
            std::vector<u32> child;
            if (!CopyIndirectAtEncounter(Pm4Engine::Compute, address, num_words, child, state,
                                         ib_depth + 1)) {
                break;
            }
            if (chain) {
                if (++chain_hops > 4096) {
                    state->abort = true;
                    break;
                }
                if (advances_ring) {
                    *queue.read_addr += next_dw_off;
                    *queue.read_addr %= queue.ring_size_dw;
                }
                if (descriptor_candidate && !state->abort) {
                    RememberPm4DescriptorPlan(std::move(descriptor_candidate));
                }
                owned_acb = std::move(child);
                acb = std::span<const u32>{owned_acb};
                base_addr = reinterpret_cast<VAddr>(acb.data());
                acb_size = acb.size_bytes();
                logical_acb_base = address;
                advances_ring = false;
                indirect_patches.clear();
                bind_descriptor_plan();
                continue;
            }
            auto task = ProcessCompute<true>({}, vqid, std::move(child), state, ib_depth + 1,
                                             address);
            SCOPE_EXIT {
                if (task.handle) {
                    task.handle.destroy();
                }
            };
            RESUME_ASC(task, vqid);

            while (!task.handle.done()) {
                YIELD_ASC(vqid);
                RESUME_ASC(task, vqid);
            }
            break;
        }
        case PM4ItOpcode::DmaData: {
            const auto* dma_data = reinterpret_cast<const PM4DmaData*>(header);
#ifdef __ANDROID__
            const bool cpu_mirrored = ExecutorMirrorDmaDataToCpuBacking(*dma_data, "asc");
            const char* dma_decision = "exec";
            if (dma_data->dst_addr_lo == 0x3022C) {
                dma_decision = "skip-magic-dst";
                ExecutorLogMagicDmaPayload(*dma_data, "asc", 0);
            } else if (!rasterizer) {
                dma_decision = "skip-no-rasterizer";
            }
            ExecutorLogLiveDmaData(*dma_data, "asc", 0, cpu_mirrored, dma_decision);
#endif
            if (dma_data->dst_addr_lo == 0x3022C || !rasterizer) {
                break;
            }
            if (dma_data->src_sel == DmaDataSrc::Data && dma_data->dst_sel == DmaDataDst::Gds) {
                rasterizer->FillBuffer(dma_data->dst_addr_lo, dma_data->NumBytes(), dma_data->data,
                                       true,
                                       ExecutorGpuOnlyGdsFillEnabled() || ExecutorGpuGdsDmaEnabled());
#ifdef __ANDROID__
                if (ExecutorGpuOnlyGdsFillPacket(header, packet_total_words)) {
                    RecordGpuOnlyGdsFillForExecutor(*dma_data, vqid + 1);
                }
#endif
            } else if ((dma_data->src_sel == DmaDataSrc::Memory ||
                        dma_data->src_sel == DmaDataSrc::MemoryUsingL2) &&
                       dma_data->dst_sel == DmaDataDst::Gds) {
                rasterizer->CopyBuffer(dma_data->dst_addr_lo, dma_data->SrcAddress<VAddr>(),
                                       dma_data->NumBytes(), true, false, true);
            } else if (dma_data->src_sel == DmaDataSrc::Data &&
                       (dma_data->dst_sel == DmaDataDst::Memory ||
                        dma_data->dst_sel == DmaDataDst::MemoryUsingL2)) {
                rasterizer->FillBuffer(dma_data->DstAddress<VAddr>(), dma_data->NumBytes(),
                                       dma_data->data, false);
            } else if (dma_data->src_sel == DmaDataSrc::Gds &&
                       (dma_data->dst_sel == DmaDataDst::Memory ||
                        dma_data->dst_sel == DmaDataDst::MemoryUsingL2)) {
                rasterizer->CopyBuffer(dma_data->DstAddress<VAddr>(), dma_data->src_addr_lo,
                                       dma_data->NumBytes(), false, true, true);
            } else if ((dma_data->src_sel == DmaDataSrc::Memory ||
                        dma_data->src_sel == DmaDataSrc::MemoryUsingL2) &&
                       (dma_data->dst_sel == DmaDataDst::Memory ||
                        dma_data->dst_sel == DmaDataDst::MemoryUsingL2)) {
                const u32 num_bytes = dma_data->NumBytes();
                const VAddr src_addr = dma_data->SrcAddress<VAddr>();
                const VAddr dst_addr = dma_data->DstAddress<VAddr>();
                constexpr u64 patch_bytes =
                    sizeof(PM4CmdDispatchIndirect::GroupDimensions);
                const bool valid_logical_range =
                    logical_acb_base <= std::numeric_limits<VAddr>::max() - acb_size;
                const VAddr logical_acb_end =
                    valid_logical_range ? logical_acb_base + acb_size : 0;
                const bool target_in_acb =
                    valid_logical_range && acb_size >= sizeof(PM4Header) + patch_bytes &&
                    dst_addr >= logical_acb_base + sizeof(PM4Header) &&
                    dst_addr <= logical_acb_end - patch_bytes && num_bytes == patch_bytes;
                const u64 header_offset =
                    target_in_acb ? dst_addr - logical_acb_base - sizeof(PM4Header) : 0;
                const auto* patched_header =
                    target_in_acb && header_offset + sizeof(PM4Header) <= acb_size
                        ? reinterpret_cast<const PM4Header*>(base_addr + header_offset)
                        : nullptr;
                if (patched_header != nullptr && patched_header->type == 3 &&
                    patched_header->type3.opcode == PM4ItOpcode::DispatchDirect) {
                    indirect_patches.emplace_back(patched_header, src_addr);
                } else {
                    rasterizer->CopyBuffer(dst_addr, src_addr, num_bytes, false, false, true);
                }
            } else {
                UNREACHABLE_MSG("WriteData src_sel = {}, dst_sel = {}",
                                u32(dma_data->src_sel.Value()), u32(dma_data->dst_sel.Value()));
            }
            break;
        }
        case PM4ItOpcode::AcquireMem: {
            break;
        }
        case PM4ItOpcode::Rewind: {
            if (!rasterizer) {
                break;
            }
            if (packet_total_words != sizeof(PM4CmdRewind) / sizeof(u32)) {
                state->abort = true;
                break;
            }
            const PM4CmdRewind* rewind = reinterpret_cast<const PM4CmdRewind*>(header);
            bool ready = rewind->Valid();
            while (!ready && !state->abort && !IsRendererTerminal()) {
                if (!RefreshRewindAtEncounter(logical_acb_base, base_addr, acb, owned_acb,
                                               ready)) {
                    state->abort = true;
                    LOG_ERROR(Lib_GnmDriver, "Invalid compute REWIND publication");
                    break;
                }
                if (ready) {
                    descriptor_plan.reset();
                    descriptor_candidate.reset();
                    state->submit_snapshots.clear();
                    break;
                }
                YIELD_ASC(vqid);
            }
            break;
        }
        case PM4ItOpcode::SetShReg: {
            const auto* set_data = reinterpret_cast<const PM4CmdSetData*>(header);
            const auto set_size = (header->type3.NumWords() - 1) * sizeof(u32);

            if (set_data->reg_offset >= 0x200 &&
                set_data->reg_offset <= (0x200 + sizeof(ComputeProgram) / 4)) {
                ASSERT(set_size <= sizeof(ComputeProgram));
                auto* addr = reinterpret_cast<u32*>(&mapped_queues[vqid + 1].cs_state) +
                             (set_data->reg_offset - 0x200);
                std::memcpy(addr, header + 2, set_size);
            } else {
                ExecutorSafeRegArrayWrite(regs.reg_array.data(), Regs::NumRegs,
                                          Regs::ShRegWordOffset + set_data->reg_offset, header + 2,
                                          header->type3.NumWords() - 1, "sh-compute");
            }
            break;
        }
        case PM4ItOpcode::SetQueueReg: {
            const auto* set_data = reinterpret_cast<const PM4CmdSetQueueReg*>(header);
            LOG_WARNING(Render, "Encountered compute SetQueueReg: vqid = {}, reg_offset = {:#x}",
                        set_data->vqid.Value(), set_data->reg_offset.Value());
            break;
        }
        case PM4ItOpcode::DispatchDirect: {
            const auto* dispatch_direct = reinterpret_cast<const PM4CmdDispatchDirect*>(header);
            if (auto it = std::ranges::find(indirect_patches, header, &IndirectPatch::header);
                it != indirect_patches.end()) {
                const auto size = sizeof(PM4CmdDispatchIndirect::GroupDimensions);
                rasterizer->DispatchIndirect(it->indirect_addr, 0, size);
                break;
            }
            auto& cs_program = GetCsRegs();
            cs_program.dim_x = dispatch_direct->dim_x;
            cs_program.dim_y = dispatch_direct->dim_y;
            cs_program.dim_z = dispatch_direct->dim_z;
            cs_program.dispatch_initiator = dispatch_direct->dispatch_initiator;
#ifdef __ANDROID__
            ExecutorNoteComputeDispatch(vqid, cs_program, false);
#endif
            if (DebugState.DumpingCurrentReg()) {
                DebugState.PushRegsDumpCompute(base_addr, reinterpret_cast<uintptr_t>(header),
                                               cs_program);
            }
            if (rasterizer && (cs_program.dispatch_initiator & 1)) {
                const auto cmd_address = reinterpret_cast<const void*>(header);
                if (host_markers_enabled) {
                    rasterizer->ScopeMarkerBegin(
                        fmt::format("asc[{}]:{}:DispatchDirect", vqid, cmd_address));
                    rasterizer->DispatchDirect();
                    rasterizer->ScopeMarkerEnd();
                } else {
                    rasterizer->DispatchDirect();
                }
            }
            break;
        }
        case PM4ItOpcode::DispatchIndirect: {
            const auto* dispatch_indirect =
                reinterpret_cast<const PM4CmdDispatchIndirectMec*>(header);
            auto& cs_program = GetCsRegs();
            const auto ib_address = dispatch_indirect->Address<VAddr>();
            const auto size = sizeof(PM4CmdDispatchIndirect::GroupDimensions);
#ifdef __ANDROID__
            ExecutorNoteComputeDispatch(vqid, cs_program, true);
#endif
            if (DebugState.DumpingCurrentReg()) {
                DebugState.PushRegsDumpCompute(base_addr, reinterpret_cast<uintptr_t>(header),
                                               cs_program);
            }
            if (rasterizer && (cs_program.dispatch_initiator & 1)) {
                const auto cmd_address = reinterpret_cast<const void*>(header);
                if (host_markers_enabled) {
                    rasterizer->ScopeMarkerBegin(
                        fmt::format("asc[{}]:{}:DispatchIndirect", vqid, cmd_address));
                    rasterizer->DispatchIndirect(ib_address, 0, size);
                    rasterizer->ScopeMarkerEnd();
                } else {
                    rasterizer->DispatchIndirect(ib_address, 0, size);
                }
            }
            break;
        }
        case PM4ItOpcode::WriteData: {
            const auto* write_data = reinterpret_cast<const PM4CmdWriteData*>(header);
            ASSERT(write_data->dst_sel.Value() == 2 || write_data->dst_sel.Value() == 5);
            const u32 data_size = (header->type3.count.Value() - 2) * 4;
            if (!write_data->wr_one_addr.Value()) {
                void* address = write_data->Address<void*>();
                if (Libraries::VideoOut::ExecutorTryWriteVoLabelAlias(address, write_data->data,
                                                                       data_size)) {
                    break;
                }
                if (vo_port && vo_port->TryWriteVoLabel(address, write_data->data, data_size)) {
                    break;
                }
#ifdef __ANDROID__
                if (LooksLikeAndroidHostPointer(address)) {
                    if (kTracePm4) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_WRITEDATA] skip_unowned_host_write raw=0x%llx size=%u data0=0x%08x",
                                            static_cast<unsigned long long>(
                                                reinterpret_cast<uintptr_t>(address)),
                                            data_size, data_size ? write_data->data[0] : 0u);
                    }
                    break;
                }
#endif
                auto* memory = Core::Memory::Instance();
                const bool wrote_backing =
                    memory && memory->TryWriteBacking(address, write_data->data, data_size);
                if (wrote_backing) {
                    InvalidateIndirectSnapshotsForWrite(
                        state, reinterpret_cast<VAddr>(address), data_size);
                }
#ifdef __ANDROID__
                if (ExecutorLiveGnmChecks()) {
                    static u32 logged_asc_write_data = 0;
                    if (logged_asc_write_data++ < 64) {
                        __android_log_print(
                            ANDROID_LOG_INFO, "LSX4Native",
                            "[EXECUTOR_LIVE_PM4_WRITEDATA_WRITE] phase=asc result=%s raw=0x%llx "
                            "size=%u dstSel=%u data0=0x%08x",
                            wrote_backing ? "memory_backing" : "miss",
                            static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(address)),
                            data_size, write_data->dst_sel.Value(),
                            data_size ? write_data->data[0] : 0u);
                    }
                }
#endif
                if (!wrote_backing) {
#ifdef __ANDROID__
                    if (kTracePm4) {
                        __android_log_print(ANDROID_LOG_INFO, "EXECUTOR",
                                            "[EXECUTOR_PM4_WRITEDATA] skip_unowned_host_write raw=0x%llx size=%u data0=0x%08x",
                                            static_cast<unsigned long long>(
                                                reinterpret_cast<uintptr_t>(address)),
                                            data_size, data_size ? write_data->data[0] : 0u);
                    }
#else
                    std::memcpy(address, write_data->data, data_size);
                    InvalidateIndirectSnapshotsForWrite(
                        state, reinterpret_cast<VAddr>(address), data_size);
#endif
                }
            } else {
                UNREACHABLE();
            }
            break;
        }
        case PM4ItOpcode::MemSemaphore: {
            const auto* mem_semaphore = reinterpret_cast<const PM4CmdMemSemaphore*>(header);
            const VAddr semaphore_address = mem_semaphore->Address<VAddr>();
            if (mem_semaphore->IsSignaling()) {
                mem_semaphore->Signal();
                InvalidateIndirectSnapshotsForWrite(state, semaphore_address, sizeof(u64));
            } else {
                while (!mem_semaphore->Signaled() && !state->abort) {
                    YIELD_ASC(vqid);
                }
                if (!state->abort) {
                    mem_semaphore->Decrement();
                    InvalidateIndirectSnapshotsForWrite(state, semaphore_address, sizeof(u64));
                }
            }
            break;
        }
        case PM4ItOpcode::WaitRegMem: {
            constexpr size_t WaitPacketWords =
                sizeof(PM4CmdWaitRegMem) / sizeof(u32);
            if (packet_total_words != WaitPacketWords) {
                state->abort = true;
                LOG_ERROR(Lib_GnmDriver,
                          "Malformed compute WAIT_REG_MEM packet size: words={}",
                          packet_total_words);
                break;
            }
            const auto* wait_reg_mem = reinterpret_cast<const PM4CmdWaitRegMem*>(header);
            if (!ValidateWaitRegMemPacket(*wait_reg_mem, packet_total_words,
                                          regs.reg_array.size(),
                                          true)) {
                state->abort = true;
                LOG_ERROR(Lib_GnmDriver,
                          "Malformed compute WAIT_REG_MEM packet: words={}, function={}, "
                          "engine={}, mem_space={}, reg={:#x}",
                          packet_total_words,
                          static_cast<u32>(wait_reg_mem->function.Value()),
                          static_cast<u32>(wait_reg_mem->engine.Value()),
                          static_cast<u32>(wait_reg_mem->mem_space.Value()), wait_reg_mem->Reg());
                break;
            }
            if (wait_reg_mem->function.Value() == PM4CmdWaitRegMem::Function::Always) {
                break;
            }
            const u64* wait_addr = wait_reg_mem->Address<u64*>();
            u32 wait_value{};
            if (wait_reg_mem->mem_space.Value() == PM4CmdWaitRegMem::MemSpace::Memory &&
                Libraries::VideoOut::ExecutorTryReadVoLabelAlias(wait_addr, &wait_value)) {
#ifdef __ANDROID__
                const bool completion_wait_stall =
                    executor_completion_flush_pending &&
                    !TestWaitRegMemValue(*wait_reg_mem, wait_value);
                const auto completion_wait_start =
                    completion_wait_stall ? std::chrono::steady_clock::now()
                                          : std::chrono::steady_clock::time_point{};
                if (executor_completion_flush_pending &&
                    !TestWaitRegMemValue(*wait_reg_mem, wait_value)) {
                    FlushGpuCompletionBatchForExecutor(false, true);
                }
#endif
                while ((!Libraries::VideoOut::ExecutorTryReadVoLabelAlias(wait_addr, &wait_value) ||
                        !TestWaitRegMemValue(*wait_reg_mem, wait_value)) &&
                       !state->abort) {
                    YIELD_ASC(vqid);
                }
#ifdef __ANDROID__
                if (completion_wait_stall) {
                    const u64 elapsed_ns = static_cast<u64>(
                        std::chrono::duration_cast<std::chrono::nanoseconds>(
                            std::chrono::steady_clock::now() - completion_wait_start)
                            .count());
                    ++executor_completion_wait_stalls;
                    executor_completion_wait_stall_ns += elapsed_ns;
                    executor_completion_wait_stall_max_ns =
                        std::max(executor_completion_wait_stall_max_ns, elapsed_ns);
                }
#endif
                break;
            }
#ifdef __ANDROID__
            {
                const u64 sidecar_dependency_tick = ConsumeCompletionWaitForExecutor(
                    state, Pm4Engine::Compute, *wait_reg_mem);
                if (sidecar_dependency_tick != 0) {
                    OrderGpuWorkAfterCompletionForExecutor(sidecar_dependency_tick, vqid + 1);
                    ++executor_logical_wait_count;
                    break;
                }
                u32 current_value{};
                auto wait_source =
                    ExecutorReadWaitRegMemValue(*wait_reg_mem, regs.reg_array, &current_value);
                if (wait_source == ExecutorWaitValueSource::Unresolved) {
                    static std::atomic<u32> unresolved_wait_logs{0};
                    if (unresolved_wait_logs.fetch_add(1, std::memory_order_relaxed) < 16) {
                        __android_log_print(
                            ANDROID_LOG_ERROR, "LSX4Native",
                            "[EXECUTOR_PM4_WAIT_UNMAPPED] engine=compute queue=%u addr=0x%llx "
                            "function=%u ref=0x%x mask=0x%x",
                            vqid, static_cast<unsigned long long>(
                                      reinterpret_cast<uintptr_t>(wait_addr)),
                            static_cast<u32>(wait_reg_mem->function.Value()), wait_reg_mem->ref,
                            wait_reg_mem->mask);
                    }
                    state->abort = true;
                    break;
                }
                const bool untracked_wait_pending =
                    !TestWaitRegMemValue(*wait_reg_mem, current_value);
                bool untracked_gpu_publication_deferred = false;
                const auto untracked_wait_start =
                    untracked_wait_pending ? std::chrono::steady_clock::now()
                                           : std::chrono::steady_clock::time_point{};
                SCOPE_EXIT {
                    if (untracked_wait_pending) {
                        const u64 elapsed_ns = static_cast<u64>(
                            std::chrono::duration_cast<std::chrono::nanoseconds>(
                                std::chrono::steady_clock::now() - untracked_wait_start)
                                .count());
                        ++executor_untracked_wait_stalls;
                        executor_untracked_wait_stall_ns += elapsed_ns;
                        executor_untracked_wait_stall_max_ns =
                            std::max(executor_untracked_wait_stall_max_ns, elapsed_ns);
                    }
                };
                if (untracked_wait_pending &&
                    SynchronizeUntrackedMemoryWaitForExecutor(
                        *wait_reg_mem, current_value,
                        ExecutorWaitValueSourceIsManagedMemory(wait_source),
                        untracked_gpu_publication_deferred)) {
                    ++executor_logical_wait_count;
                    break;
                }
                while (!TestWaitRegMemValue(*wait_reg_mem, current_value) && !state->abort) {
                    if (ExecutorWaitValueSourceIsManagedMemory(wait_source)) {
                        ParkMemoryWaitForExecutor(vqid + 1, *wait_reg_mem,
                                                  untracked_gpu_publication_deferred);
                    }
                    YIELD_ASC(vqid);
                    wait_source = ExecutorReadWaitRegMemValue(
                        *wait_reg_mem, regs.reg_array, &current_value);
                    if (wait_source == ExecutorWaitValueSource::Unresolved) {
                        state->abort = true;
                        break;
                    }
                }
                break;
            }
#else
            while (!wait_reg_mem->Test(regs.reg_array) && !state->abort) {
                YIELD_ASC(vqid);
            }
#endif
            break;
        }
        case PM4ItOpcode::ReleaseMem: {
            const auto* release_mem = reinterpret_cast<const PM4CmdReleaseMem*>(header);
            if (rasterizer) {
                rasterizer->ProcessDownloadImages();
            }
            const u32 direct_write_size = [&] {
                switch (release_mem->data_sel.Value()) {
                case DataSelect::Data32Low:
                    return static_cast<u32>(sizeof(u32));
                case DataSelect::Data64:
                case DataSelect::GpuClock64:
                case DataSelect::PerfCounter:
                    return static_cast<u32>(sizeof(u64));
                default:
                    return 0u;
                }
            }();
#ifdef __ANDROID__
            if (rasterizer && ExecutorBoundedRasterizerPipeline()) {
                const auto packet = *release_mem;
                const auto signal_irq = [pipe_id = queue.pipe_id,
                                         int_sel = packet.int_sel.Value()] {
                    switch (int_sel) {
                    case InterruptSelect::None:
                        break;
                    case InterruptSelect::IrqUndocumented:
                    case InterruptSelect::IrqWhenWriteConfirm:
                        Platform::IrqC::Instance()->Signal(
                            static_cast<Platform::InterruptId>(pipe_id));
                        break;
                    default:
                        UNREACHABLE();
                    }
                };

                if (packet.data_sel.Value() == DataSelect::GdsMemStore) {
                    rasterizer->CopyBuffer(packet.Address<VAddr>(), packet.gds_index,
                                           packet.num_dw * sizeof(u32), false, true);
                    const u64 completion_tick = ArmGpuCompletionTickForExecutor();
                    if (completion_tick != 0) {
                        if (ExecutorTypedGpuCompletionBatchEnabled()) {
                            QueueTypedGpuCompletionForExecutor({
                                .gpu_tick = completion_tick,
                                .interrupt_select = static_cast<u32>(packet.int_sel.Value()),
                                .pipe_id = queue.pipe_id,
                                .kind = ExecutorGpuCompletionKind::ComputeIrq,
                            });
                        } else {
                            QueueGpuCompletionForExecutor(completion_tick, signal_irq);
                        }
                    } else {
                        signal_irq();
                    }
                } else {
                    const u64 completion_tick = ArmGpuCompletionTickForExecutor();
                    auto complete_release = [this, packet, signal_irq, completion_tick] {
                        void* const address = packet.Address<void*>();
                        bool wrote_completion = false;
                        u32 completion_bytes = 0;
                        u64 completion_value = 0;
                        switch (packet.data_sel.Value()) {
                        case DataSelect::Data32Low:
                            completion_bytes = sizeof(u32);
                            completion_value = packet.DataDWord();
                            wrote_completion = ExecutorWriteFenceToCpuAddress(
                                "release_mem", address, completion_value, sizeof(u32));
                            break;
                        case DataSelect::Data64:
                            completion_bytes = sizeof(u64);
                            completion_value = packet.DataQWord();
                            wrote_completion = ExecutorWriteFenceToCpuAddress(
                                "release_mem", address, completion_value, sizeof(u64));
                            break;
                        case DataSelect::GpuClock64:
                            completion_bytes = sizeof(u64);
                            completion_value = GetGpuClock64();
                            wrote_completion = ExecutorWriteFenceToCpuAddress(
                                "release_mem", address, completion_value, sizeof(u64));
                            break;
                        case DataSelect::PerfCounter:
                            completion_bytes = sizeof(u64);
                            completion_value = GetGpuPerfCounter();
                            wrote_completion = ExecutorWriteFenceToCpuAddress(
                                "release_mem", address, completion_value, sizeof(u64));
                            break;
                        default:
                            UNREACHABLE_MSG(
                                "Deferred direct RELEASE_MEM has unsupported data selector {}",
                                static_cast<u32>(packet.data_sel.Value()));
                        }
                        if (wrote_completion) {
                            CompletePendingCompletionWriteForExecutor(
                                reinterpret_cast<VAddr>(address), completion_value,
                                Pm4Engine::Compute, completion_bytes, completion_tick);
                        }
                        signal_irq();
                    };
                    if (direct_write_size != 0) {
                        InvalidateIndirectSnapshotsForWrite(
                            state, packet.Address<VAddr>(), direct_write_size);
                    }
                    if (completion_tick != 0) {
                        if (packet.data_sel.Value() == DataSelect::Data32Low) {
                            RecordCompletionWriteForExecutor(
                                state, Pm4Engine::Compute, packet.Address<VAddr>(),
                                packet.DataDWord(), sizeof(u32), completion_tick);
                        } else if (packet.data_sel.Value() == DataSelect::Data64) {
                            RecordCompletionWriteForExecutor(
                                state, Pm4Engine::Compute, packet.Address<VAddr>(),
                                packet.DataQWord(), sizeof(u64), completion_tick);
                        }
                        if (ExecutorTypedGpuCompletionBatchEnabled()) {
                            QueueTypedGpuCompletionForExecutor({
                                .state = state,
                                .address = packet.Address<VAddr>(),
                                .value = packet.DataQWord(),
                                .gpu_tick = completion_tick,
                                .data_select = static_cast<u32>(packet.data_sel.Value()),
                                .interrupt_select = static_cast<u32>(packet.int_sel.Value()),
                                .pipe_id = queue.pipe_id,
                                .kind = ExecutorGpuCompletionKind::ComputeRelease,
                            });
                        } else {
                            QueueGpuCompletionForExecutor(completion_tick,
                                                         std::move(complete_release));
                        }
                    } else {
                        complete_release();
                    }
                }
                break;
            }
#endif
            release_mem->SignalFence(
                [pipe_id = queue.pipe_id] {
                    Platform::IrqC::Instance()->Signal(static_cast<Platform::InterruptId>(pipe_id));
                },
                [this](VAddr dst, u16 gds_index, u16 num_dwords) {
                    rasterizer->CopyBuffer(dst, gds_index, num_dwords * sizeof(u32), false, true);
                });
            if (direct_write_size != 0) {
                InvalidateIndirectSnapshotsForWrite(
                    state, release_mem->Address<VAddr>(), direct_write_size);
            }
            break;
        }
        case PM4ItOpcode::EventWrite: {
            break;
        }
        default:
            state->abort = true;
            LOG_ERROR(Lib_GnmDriver, "Unknown compute PM4 type 3 opcode {:#x} with count {}",
                      static_cast<u32>(opcode), header->type3.NumWords());
            break;
        }

        acb = NextPacket(acb, next_dw_off);

        if (advances_ring) {
            *queue.read_addr += next_dw_off;
            *queue.read_addr %= queue.ring_size_dw;
        }
    }

#ifdef __ANDROID__
    flush_gnm_dma_batch();
#endif
    if (state->abort && advances_ring) {
        queue.tmp_dwords = 0;
    }
    if (!state->abort && descriptor_candidate) {
        RememberPm4DescriptorPlan(std::move(descriptor_candidate));
    }
    FIBER_EXIT;
}

Liverpool::CmdBuffer Liverpool::CopyCmdBuffers(std::span<const u32> dcb, std::span<const u32> ccb) {
    auto& queue = mapped_queues[GfxQueueId];
    ASSERT_MSG(queue.dcb_buffer.capacity() >= queue.dcb_buffer_offset + dcb.size(),
               "dcb copy buffer out of reserved space");
    ASSERT_MSG(queue.ccb_buffer.capacity() >= queue.ccb_buffer_offset + ccb.size(),
               "ccb copy buffer out of reserved space");

    queue.dcb_buffer.resize(
        std::max(queue.dcb_buffer.size(), queue.dcb_buffer_offset + dcb.size()));
    queue.ccb_buffer.resize(
        std::max(queue.ccb_buffer.size(), queue.ccb_buffer_offset + ccb.size()));

    const u32 prev_dcb_buffer_offset = queue.dcb_buffer_offset;
    const u32 prev_ccb_buffer_offset = queue.ccb_buffer_offset;
    if (!dcb.empty()) {
        std::memcpy(queue.dcb_buffer.data() + queue.dcb_buffer_offset, dcb.data(),
                    dcb.size_bytes());
        queue.dcb_buffer_offset += dcb.size();
        dcb = std::span<const u32>{queue.dcb_buffer.begin() + prev_dcb_buffer_offset,
                                   queue.dcb_buffer.begin() + queue.dcb_buffer_offset};
    }

    if (!ccb.empty()) {
        std::memcpy(queue.ccb_buffer.data() + queue.ccb_buffer_offset, ccb.data(),
                    ccb.size_bytes());
        queue.ccb_buffer_offset += ccb.size();
        ccb = std::span<const u32>{queue.ccb_buffer.begin() + prev_ccb_buffer_offset,
                                   queue.ccb_buffer.begin() + queue.ccb_buffer_offset};
    }

    return std::make_pair(dcb, ccb);
}

void Liverpool::SubmitGfx(std::span<const u32> dcb, std::span<const u32> ccb) {
#ifdef __ANDROID__
    ExecutorEopTraceLiverpoolReceive(dcb, ccb, IsRendererTerminal());
#endif
    if (IsRendererTerminal()) {
        Platform::IrqC::Instance()->Signal(Platform::InterruptId::GpuIdle);
        return;
    }
#ifdef __ANDROID__
    // Publish deferred FEX writes before taking the immutable command-buffer
    // snapshot. The boundary was already required for every submission, but
    // doing it after CopyGuestPm4Words allowed a partially published DCB to be
    // captured and then dropped as malformed.
    bool epoch_boundary =
        VideoCore::PageManager::BeginFexDeferredWriteSubmitBoundary();
    SCOPE_EXIT {
        VideoCore::PageManager::EndFexDeferredWriteSubmitBoundary(
            epoch_boundary);
    };
    if (epoch_boundary) {
        VideoCore::PageManager::DrainFexDeferredWriteEpochs(true, 0, 0,
                                                            true);
    }
#endif
    std::vector<u32> owned_dcb;
    std::vector<u32> owned_ccb;
    bool own_submitted_buffers = Config::copyGPUCmdBuffers();
#ifdef __ANDROID__
    own_submitted_buffers = true;
#endif
    if (own_submitted_buffers) {
        const bool copied_dcb =
            dcb.empty() ||
            CopyGuestPm4Words(reinterpret_cast<VAddr>(dcb.data()),
                              static_cast<u32>(dcb.size()), owned_dcb);
        const bool copied_ccb =
            ccb.empty() ||
            CopyGuestPm4Words(reinterpret_cast<VAddr>(ccb.data()),
                              static_cast<u32>(ccb.size()), owned_ccb);
        if (!copied_dcb || !copied_ccb) {
#ifdef __ANDROID__
            ExecutorPrepareGuestPm4Read(dcb);
            ExecutorPrepareGuestPm4Read(ccb);
#endif
            owned_dcb.assign(dcb.begin(), dcb.end());
            owned_ccb.assign(ccb.begin(), ccb.end());
        }
    }

    const VAddr logical_dcb_base = reinterpret_cast<VAddr>(dcb.data());
    auto state = std::make_shared<Pm4SubmissionState>();
    std::shared_ptr<const Pm4DescriptorPlan> captured_root_plan;
    if (VideoCore::IsManagedVulkanDriverOptimization() && Pm4DescriptorCacheEnabled() &&
        !owned_dcb.empty() && owned_dcb.size() <= std::numeric_limits<u32>::max()) {
        auto captured_dcb = std::span<const u32>{owned_dcb};
        bool malformed = false;
        bool layout_mismatch = false;
        captured_root_plan = CapturePm4DescriptorPlan(
            MakePm4LayoutKey(Pm4Engine::Graphics, captured_dcb), captured_dcb, &malformed,
            &layout_mismatch);
        if (malformed || layout_mismatch) {
            // The first copy can overlap a guest worker publishing a packet.
            // Recopy the whole root immediately, while SubmitGfx still owns
            // the capture boundary and before the guest can reuse the DCB.
            std::vector<u32> refreshed;
            const bool recopied = CopyGuestPm4Words(
                logical_dcb_base, static_cast<u32>(owned_dcb.size()), refreshed);
            if (recopied) {
                owned_dcb = std::move(refreshed);
                captured_dcb = std::span<const u32>{owned_dcb};
                captured_root_plan = CapturePm4DescriptorPlan(
                    MakePm4LayoutKey(Pm4Engine::Graphics, captured_dcb), captured_dcb,
                    &malformed, &layout_mismatch, true);
            }
            if (!recopied || malformed) {
#ifdef __ANDROID__
                __android_log_print(
                    ANDROID_LOG_ERROR, "LSX4Native",
                    "[EXECUTOR_PM4_CAPTURE_REJECTED] engine=graphics addr=0x%llx words=%u "
                    "reason=%s",
                    static_cast<unsigned long long>(logical_dcb_base),
                    static_cast<u32>(owned_dcb.size()),
                    recopied ? "malformed-after-immediate-recopy" : "recopy-unreadable");
#endif
                Platform::IrqC::Instance()->Signal(Platform::InterruptId::GpuIdle);
                return;
            }
#ifdef __ANDROID__
            static std::atomic<u32> capture_recopy_logs{0};
            if (capture_recopy_logs.fetch_add(1, std::memory_order_relaxed) < 16) {
                __android_log_print(
                    ANDROID_LOG_WARN, "LSX4Native",
                    "[EXECUTOR_PM4_CAPTURE_RECOPIED] engine=graphics addr=0x%llx words=%u",
                    static_cast<unsigned long long>(logical_dcb_base),
                    static_cast<u32>(owned_dcb.size()));
            }
#endif
        }
    }
#ifdef __ANDROID__
    if (Pm4DiffTrace::Active()) {
        state->diff_submit_sequence = Pm4DiffTrace::NextSubmitSequence();
        auto* const memory = Core::Memory::Instance();
        const auto submitted_dcb = owned_dcb.empty()
                                       ? dcb
                                       : std::span<const u32>{owned_dcb};
        const auto submitted_ccb = owned_ccb.empty()
                                       ? ccb
                                       : std::span<const u32>{owned_ccb};
        Pm4DiffTrace::Root(
            state->diff_submit_sequence, dcb, submitted_dcb, ccb, submitted_ccb,
            logical_dcb_base, reinterpret_cast<VAddr>(ccb.data()),
            ExecutorPm4DiffAliasEpoch(), ExecutorPm4DiffWriteEpoch(),
            memory != nullptr && memory->PhysicalAliasingMayExist());
    }
    if (RenderWaveTrace::Enabled()) {
        state->trace_submit_sequence = RenderWaveTrace::NextSubmitSequence();
        state->trace_root_dcb = logical_dcb_base;
        state->trace_root_hash = RenderWaveTrace::HashWords(dcb);
        RenderWaveTrace::Submit(state->trace_submit_sequence, state->trace_root_dcb,
                                state->trace_root_hash, static_cast<u32>(dcb.size()),
                                static_cast<u32>(ccb.size()));
    }
#endif
    if (own_submitted_buffers) {
        SnapshotCpuIndirectGraph(Pm4Engine::Graphics, owned_dcb, state);
        SnapshotCpuIndirectGraph(Pm4Engine::Constant, owned_ccb, state);
    }
#ifdef __ANDROID__
    // All bytes consumed asynchronously are owned now; reopen FEX write
    // admission before enqueueing so the publication gate covers only the
    // bounded snapshot, not renderer scheduling.
    VideoCore::PageManager::EndFexDeferredWriteSubmitBoundary(epoch_boundary);
    epoch_boundary = false;
#endif
    auto task = ProcessGraphics(dcb, ccb, std::move(owned_dcb), std::move(owned_ccb),
                                std::move(state), 0, nullptr, logical_dcb_base,
                                std::move(captured_root_plan));
    u32 published_submit_count = 0;
    if (!PublishSubmit(GfxQueueId, task.handle, &published_submit_count)) {
        task.handle.destroy();
        Platform::IrqC::Instance()->Signal(Platform::InterruptId::GpuIdle);
        return;
    }
#ifdef __ANDROID__
    ExecutorEopTraceLiverpoolEnqueue(dcb, ccb, published_submit_count);
#endif
    const auto cpu_policy = Common::GetCpuTuningPolicy();
    if (!IsGpuThread() &&
        (cpu_policy.cpu_gpu_dual_thread == 0 || cpu_policy.cpu_gpu_sync == 0)) {
        std::unique_lock lock{submit_mutex};
        submit_cv.wait(lock, [this] {
            return IsRendererTerminal() ||
                   num_submits.load(std::memory_order_acquire) == 0;
        });
        Common::NoteCpuTuningEvent(Common::CpuTuningEvent::CpuGpuSyncs);
    } else if (!IsGpuThread() && cpu_policy.cpu_gpu_sync == 1 &&
               published_submit_count > AdaptiveCpuGpuQueueHighWater) {
        // Preserve the established asynchronous renderer overlap while still
        // bounding runaway producers. Drain to the low watermark so Adaptive
        // does not become a wait on every guest submit.
        std::unique_lock lock{submit_mutex};
        submit_cv.wait(lock, [this] {
            return IsRendererTerminal() ||
                   num_submits.load(std::memory_order_acquire) <=
                       AdaptiveCpuGpuQueueLowWater;
        });
        Common::NoteCpuTuningEvent(Common::CpuTuningEvent::CpuGpuSyncs);
    }
}

std::vector<u8> Liverpool::ExecutorCaptureGnmcapFrame(std::span<const u32> dcb,
                                                     std::span<const u32> ccb) const {
    using namespace Executor::GnmCap;
    Capture cap;
    const u32 dcb_section_idx = 1;
    const u32 ccb_section_idx = ccb.empty() ? 0xFFFFFFFFu : 2u;
    {
        auto& s = cap.AddSection(SectionType::Submit);
        SubmitRec rec{0u, ccb.empty() ? 1u : 2u, dcb_section_idx, ccb_section_idx};
        Capture::AppendPod(s.payload, rec);
    }
    {
        auto& s = cap.AddSection(SectionType::QueueBlob);
        QueueBlobHdr hdr{static_cast<uint32_t>(QueueType::Dcb), 0ull,
                         static_cast<uint32_t>(dcb.size()), 0u};
        Capture::AppendPod(s.payload, hdr);
        Capture::AppendBytes(s.payload, dcb.data(), dcb.size() * sizeof(u32));
    }
    if (!ccb.empty()) {
        auto& s = cap.AddSection(SectionType::QueueBlob);
        QueueBlobHdr hdr{static_cast<uint32_t>(QueueType::Ccb), 0ull,
                         static_cast<uint32_t>(ccb.size()), 0u};
        Capture::AppendPod(s.payload, hdr);
        Capture::AppendBytes(s.payload, ccb.data(), ccb.size() * sizeof(u32));
    }
    {
        auto& s = cap.AddSection(SectionType::Regs);
        RegsHdr hdr{0ull, static_cast<uint32_t>(sizeof(Regs)), 0u};
        Capture::AppendPod(s.payload, hdr);
        Capture::AppendBytes(s.payload, &regs, sizeof(Regs));
    }
    auto add_shader = [&](const auto& prog, uint32_t stage) {
        const u64 addr = reinterpret_cast<u64>(prog.template Address<const u8*>());
        if (addr == 0) {
            return;
        }
        try {
            const auto params = GetParams(prog);
            if (params.code.empty() || params.code.size() > (1u << 20)) {
                return;
            }
            auto& s = cap.AddSection(SectionType::Shader);
            ShaderHdr h{params.hash, stage,
                        static_cast<uint32_t>(params.code.size() * sizeof(u32)), 0u, 0u};
            Capture::AppendPod(s.payload, h);
            Capture::AppendBytes(s.payload, params.code.data(), params.code.size() * sizeof(u32));
        } catch (...) {
        }
    };
    add_shader(regs.ps_program, 0u);
    add_shader(regs.vs_program, 1u);
    return Serialize(cap);
}

Liverpool::ExecutorPm4ParseStats Liverpool::ExecutorParsePm4NoRaster(std::span<const u32> dcb) {
    ExecutorPm4ParseStats st{};
    st.rasterizer_bound = (rasterizer != nullptr);

    auto walk = dcb;
    while (walk.size() >= 1) {
        const auto* header = reinterpret_cast<const PM4Header*>(walk.data());
        if (header->type.Value() != 3) {
            break;
        }
        const u32 nwords = header->type3.NumWords();
        ++st.packets;
        switch (header->type3.opcode.Value()) {
        case PM4ItOpcode::SetContextReg:
            st.set_context_reg = true;
            break;
        case PM4ItOpcode::SetShReg:
            st.set_sh_reg = true;
            break;
        case PM4ItOpcode::DrawIndexAuto:
            st.draw_index_auto = true;
            break;
        default:
            break;
        }
        const u32 adv = nwords + 1;
        if (adv == 0 || adv > walk.size()) {
            break;
        }
        walk = walk.subspan(adv);
    }

    auto task = ProcessGraphics(dcb, {});
    task.handle.resume();
    while (!task.handle.done()) {
        task.handle.resume();
    }
    task.handle.destroy();

    st.num_indices = regs.num_indices;
    st.regs_mutated = (regs.num_indices != 0) || st.set_context_reg || st.set_sh_reg;
    return st;
}

void Liverpool::SubmitAsc(u32 gnm_vqid, std::span<const u32> acb) {
    if (IsRendererTerminal()) {
        Platform::IrqC::Instance()->Signal(Platform::InterruptId::GpuIdle);
        return;
    }
#ifdef __ANDROID__
    // Snapshot compute commands only after the already-required FEX deferred
    // write boundary has published the guest byte image.
    bool epoch_boundary =
        VideoCore::PageManager::BeginFexDeferredWriteSubmitBoundary();
    SCOPE_EXIT {
        VideoCore::PageManager::EndFexDeferredWriteSubmitBoundary(
            epoch_boundary);
    };
    if (epoch_boundary) {
        VideoCore::PageManager::DrainFexDeferredWriteEpochs(true, 0, 0,
                                                            true);
    }
#endif
    ASSERT_MSG(gnm_vqid > 0 && gnm_vqid < NumTotalQueues, "Invalid virtual ASC queue index");
    const auto vqid = gnm_vqid - 1;
    const VAddr logical_acb_base = reinterpret_cast<VAddr>(acb.data());
    std::vector<u32> owned_acb;
    if (!acb.empty() &&
        !CopyGuestPm4Words(logical_acb_base, static_cast<u32>(acb.size()), owned_acb)) {
#ifdef __ANDROID__
        ExecutorPrepareGuestPm4Read(acb);
#endif
        owned_acb.assign(acb.begin(), acb.end());
    }
    auto state = std::make_shared<Pm4SubmissionState>();
#ifdef __ANDROID__
    if (Pm4DiffTrace::Active()) {
        state->diff_submit_sequence = Pm4DiffTrace::NextSubmitSequence();
        Pm4DiffTrace::Indirect(
            "root", Pm4DiffTrace::Engine::Compute,
            state->diff_submit_sequence, 0, logical_acb_base, owned_acb, false,
            ExecutorPm4DiffAliasEpoch(), ExecutorPm4DiffWriteEpoch());
    }
#endif
    SnapshotCpuIndirectGraph(Pm4Engine::Compute, owned_acb, state);
#ifdef __ANDROID__
    VideoCore::PageManager::EndFexDeferredWriteSubmitBoundary(epoch_boundary);
    epoch_boundary = false;
#endif
    auto task = ProcessCompute(acb, vqid, std::move(owned_acb), std::move(state), 0,
                               logical_acb_base);
    u32 published_submit_count = 0;
    if (!PublishSubmit(gnm_vqid, task.handle, &published_submit_count)) {
        task.handle.destroy();
        Platform::IrqC::Instance()->Signal(Platform::InterruptId::GpuIdle);
        return;
    }
    const auto cpu_policy = Common::GetCpuTuningPolicy();
    if (!IsGpuThread() &&
        (cpu_policy.cpu_gpu_dual_thread == 0 || cpu_policy.cpu_gpu_sync == 0)) {
        std::unique_lock lock{submit_mutex};
        submit_cv.wait(lock, [this] {
            return IsRendererTerminal() ||
                   num_submits.load(std::memory_order_acquire) == 0;
        });
        Common::NoteCpuTuningEvent(Common::CpuTuningEvent::CpuGpuSyncs);
    } else if (!IsGpuThread() && cpu_policy.cpu_gpu_sync == 1 &&
               published_submit_count > AdaptiveCpuGpuQueueHighWater) {
        // Use the same hysteretic bound for compute submissions as graphics.
        std::unique_lock lock{submit_mutex};
        submit_cv.wait(lock, [this] {
            return IsRendererTerminal() ||
                   num_submits.load(std::memory_order_acquire) <=
                       AdaptiveCpuGpuQueueLowWater;
        });
        Common::NoteCpuTuningEvent(Common::CpuTuningEvent::CpuGpuSyncs);
    }
}

}

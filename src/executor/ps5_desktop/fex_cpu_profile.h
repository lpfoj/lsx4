// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "executor/cpu_tuning.h"
#include "executor/fex_backend_abi_v3.h"

namespace Lsx4::Ps5Desktop {
inline Lsx4FexCpuTuningV1 Ps5FexCpuTuning(const Executor::CpuTuning::ProfileV1& p) {
    return {
        .struct_size = sizeof(Lsx4FexCpuTuningV1),
        .abi_version = LSX4_FEX_CPU_TUNING_ABI_V1,
        .preset = static_cast<std::uint32_t>(p.preset),
        .execution_mode = static_cast<std::uint32_t>(p.execution_mode),
        .fast_memory = static_cast<std::uint32_t>(p.fast_memory),
        .memory_manager = static_cast<std::uint32_t>(p.memory_manager),
        .block_linking = p.block_linking,
        .persistent_cache = static_cast<std::uint32_t>(p.persistent_cache),
        .function_replacements = static_cast<std::uint32_t>(p.function_replacements),
        .guest_clock_percent = p.guest_clock_percent,
        .cycle_skip = static_cast<std::uint32_t>(p.cycle_skip),
        .idle_loop_skip = static_cast<std::uint32_t>(p.idle_loop_skip),
        .wait_loop_detection = static_cast<std::uint32_t>(p.wait_loop_detection),
        .spin_loop_detection = static_cast<std::uint32_t>(p.spin_loop_detection),
        .max_guest_workers = p.max_guest_workers,
        .fast_event_timing = p.fast_event_timing,
        .jit_block_size = static_cast<std::uint32_t>(p.jit_block_size),
        .fp_accuracy = static_cast<std::uint32_t>(p.fp_accuracy),
        .atomics = static_cast<std::uint32_t>(p.atomics),
        .accurate_cache_line_stores = p.accurate_cache_line_stores,
        .accurate_dma_timing = p.accurate_dma_timing,
        .memory_exceptions = p.memory_exceptions,
        .icache_accuracy = p.icache_accuracy,
        .ignore_bad_accesses = p.ignore_bad_accesses,
        .jit_feature_mask = static_cast<std::uint32_t>(p.jit_feature_mask),
        .jit_disable_mask = p.jit_disable_mask,
        .cpu_gpu_dual_thread = p.cpu_gpu_dual_thread,
        .scheduler = static_cast<std::uint32_t>(p.scheduler),
        .preferred_heavy_threads = p.preferred_heavy_threads,
        .subsystem_multithreading = p.subsystem_multithreading,
        .separate_io_thread = p.separate_io_thread,
        .separate_audio_hle_thread = p.separate_audio_hle_thread,
        .guest_thread_delay_mode = p.guest_thread_delay_mode,
        .guest_thread_delay_us = p.guest_thread_delay_us,
        .sync_on_idle_skip = p.sync_on_idle_skip,
        .cpu_gpu_sync = static_cast<std::uint32_t>(p.cpu_gpu_sync),
        .force_real_clock_sync = p.force_real_clock_sync,
        .hle_mode = static_cast<std::uint32_t>(p.hle_mode),
        .hle_fast_timers = p.hle_fast_timers,
        .per_game_profile = p.per_game_profile,
        .auto_game_db = p.auto_game_db,
        .reserved0 = 0,
        .identity = Executor::CpuTuning::HashProfile(p),
    };
}
}

// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <unistd.h>
#include <atomic>
#include <mutex>
#include <vector>
#include <boost/container/small_vector.hpp>
#include <xxhash.h>
#if defined(__aarch64__)
#include <arm_acle.h>
#endif
#include <atomic>
#include <array>
#include <mutex>

#include "common/config.h"
#include "common/crc32c_checksum.h"
#include "common/div_ceil.h"
#include "common/logging/log.h"
#include "common/title_scoped_optimization_marker.h"

#ifdef __linux__
#include "common/adaptive_mutex.h"
#endif
#if !defined(__linux__) || !defined(PTHREAD_ADAPTIVE_MUTEX_INITIALIZER_NP)
#include "common/spin_lock.h"
#endif
#include "common/debug.h"
#include "common/types.h"
#include "video_core/buffer_cache/region_definitions.h"
#include "video_core/page_manager.h"

namespace VideoCore {

enum class SnapshotOwnership : u8 {
    Unknown,
    Host,
    Gpu,
};

enum class SnapshotGpuConflictDisposition : u8 {
    ResolveGpu,
    PreferHost,
    CpuConflict,
    Unknown,
};

[[nodiscard]] constexpr u64 MakeSnapshotOwnershipStamp(
    const u64 epoch, const SnapshotOwnership ownership) noexcept {
    return (epoch << 2) | static_cast<u64>(ownership);
}

[[nodiscard]] constexpr SnapshotOwnership SnapshotOwnershipFromStamp(
    const u64 stamp) noexcept {
    return static_cast<SnapshotOwnership>(stamp & 3u);
}

#ifdef __ANDROID__
using LockType = Common::ParkingMutex;
#elif defined(PTHREAD_ADAPTIVE_MUTEX_INITIALIZER_NP)
using LockType = Common::AdaptiveMutex;
#else
using LockType = Common::SpinLock;
#endif

class RegionManager {
public:
    explicit RegionManager(PageManager* tracker_, VAddr cpu_addr_)
        : tracker{tracker_}, cpu_addr{cpu_addr_} {
        cpu.Fill();
        gpu.Clear();
        snapshot_stale.Clear();
        writeable.Fill();
        readable.Fill();
    }
    explicit RegionManager() = default;

    void SetCpuAddress(VAddr new_cpu_addr) {
        cpu_addr = new_cpu_addr;
    }

    VAddr GetCpuAddr() const {
        return cpu_addr;
    }

    static constexpr size_t SanitizeAddress(size_t address) {
        return static_cast<size_t>(std::max<s64>(static_cast<s64>(address), 0LL));
    }

    template <Type type>
    RegionBits& GetRegionBits() noexcept {
        if constexpr (type == Type::CPU) {
            return cpu;
        } else if constexpr (type == Type::GPU) {
            return gpu;
        }
    }

    template <Type type>
    const RegionBits& GetRegionBits() const noexcept {
        if constexpr (type == Type::CPU) {
            return cpu;
        } else if constexpr (type == Type::GPU) {
            return gpu;
        }
    }

    template <Type type, bool enable>
    void ChangeRegionState(u64 dirty_addr, u64 size,
                           u64 ownership_stamp = 0) noexcept(type == Type::GPU) {
        RENDERER_TRACE;
        const size_t offset = dirty_addr - cpu_addr;
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return;
        }

        RegionBits& bits = GetRegionBits<type>();
        if constexpr (enable) {
            bits.SetRange(start_page, end_page);
            if constexpr (type == Type::CPU || type == Type::GPU) {
                std::fill(ownership_stamps.begin() + start_page,
                          ownership_stamps.begin() + end_page,
                          ownership_stamp);
            }
            if constexpr (type == Type::GPU) {
                DropHotSticky(start_page, end_page);
            }
        } else {
            bits.UnsetRange(start_page, end_page);
            if constexpr (type == Type::CPU) {
                RestoreHotSticky(start_page, end_page);
            }
        }
        if constexpr (type == Type::CPU) {
            UpdateProtection<!enable, false>();
        } else if (Config::getReadbacksMode() == Config::GpuReadbacksMode::Precise) {
            UpdateProtection<enable, true>();
        }
    }

    template <Type type, bool clear>
    void ForEachModifiedRange(VAddr query_cpu_range, s64 size, auto&& func) {
        RENDERER_TRACE;
        const size_t offset = query_cpu_range - cpu_addr;
        if constexpr (type == Type::CPU) {
            if (hash_mode) {
                EvaluateHashTracked(offset, static_cast<u64>(size));
            }
        }
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return;
        }

        RegionBits& bits = GetRegionBits<type>();
        RegionBits mask(bits, start_page, end_page);

        if constexpr (clear) {
            bits.UnsetRange(start_page, end_page);
            if constexpr (type == Type::CPU) {
                RestoreHotSticky(start_page, end_page);
                UpdateProtection<true, false>();
            } else if (Config::getReadbacksMode() != Config::GpuReadbacksMode::Disabled) {
                UpdateProtection<false, true>();
            }
        }

        for (const auto& [start, end] : mask) {
            func(cpu_addr + start * TRACKER_BYTES_PER_PAGE, (end - start) * TRACKER_BYTES_PER_PAGE);
        }
    }

    void MarkSnapshotStale(VAddr dirty_addr, u64 size,
                           u64 ownership_stamp) noexcept {
        const size_t offset = dirty_addr - cpu_addr;
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return;
        }
        snapshot_stale.SetRange(start_page, end_page);
        std::fill(ownership_stamps.begin() + start_page,
                  ownership_stamps.begin() + end_page, ownership_stamp);
    }

    void MarkSnapshotStale(VAddr dirty_addr, u64 size) noexcept {
        MarkSnapshotStale(dirty_addr, size, 0);
    }

    void SetSnapshotOwnershipStamp(VAddr dirty_addr, u64 size,
                                   u64 ownership_stamp) noexcept {
        const size_t offset = dirty_addr - cpu_addr;
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return;
        }
        std::fill(ownership_stamps.begin() + start_page,
                  ownership_stamps.begin() + end_page, ownership_stamp);
    }

    void ClearSnapshotStale(VAddr clean_addr, u64 size) noexcept {
        const size_t offset = clean_addr - cpu_addr;
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return;
        }
        snapshot_stale.UnsetRange(start_page, end_page);
    }

    // L15: read-only queries without the region lock. Writers keep mutating
    // under the lock; a reader sees each word either before or after a
    // publication, which is the same guarantee the lock gave a query whose
    // result is consumed after unlock.
    template <Type type>
    [[nodiscard]] bool IsRegionModifiedLockFree(u64 offset, u64 size) const noexcept {
        if constexpr (type == Type::CPU) {
            if (hash_mode) {
                EvaluateHashTracked(offset, size);
            }
        }
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return false;
        }
        return GetRegionBits<type>().AnyInRangeAtomic(start_page, end_page);
    }

    [[nodiscard]] bool IsRegionSnapshotStaleLockFree(u64 offset, u64 size) const noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        return start_page < NUM_PAGES_PER_REGION && end_page > start_page &&
               snapshot_stale.AnyInRangeAtomic(start_page, end_page);
    }

    [[nodiscard]] bool IsRegionSnapshotStale(u64 offset, u64 size) const noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        return start_page < NUM_PAGES_PER_REGION && end_page > start_page &&
               snapshot_stale.AnyInRange(start_page, end_page);
    }

    void ForEachUploadRangeReadOnly(VAddr query_cpu_range, s64 size,
                                    bool include_full_range, auto&& func) const {
        const size_t offset = query_cpu_range - cpu_addr;
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return;
        }

        RegionBits upload_mask;
        if (include_full_range) {
            upload_mask.SetRange(start_page, end_page);
        } else {
            upload_mask = RegionBits(snapshot_stale, start_page, end_page);
            upload_mask |= RegionBits(cpu, start_page, end_page);
        }
        for (const auto& [start, end] : upload_mask) {
            func(cpu_addr + start * TRACKER_BYTES_PER_PAGE,
                 (end - start) * TRACKER_BYTES_PER_PAGE);
        }
    }

    void ForEachUploadRange(VAddr query_cpu_range, s64 size, auto&& func) {
        const size_t offset = query_cpu_range - cpu_addr;
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return;
        }
        if (hash_mode) {
            EvaluateHashTrackedPages(start_page, end_page);
        }

        RegionBits cpu_mask(cpu, start_page, end_page);
        RegionBits upload_mask(snapshot_stale, start_page, end_page);
        upload_mask |= cpu_mask;
        snapshot_stale |= cpu_mask;
        RegionBits retained_cpu_mask(read_only_streaming, start_page, end_page);
        if (!hash_mode) {
            retained_cpu_mask |= RegionBits(hot_sticky, start_page, end_page);
        }
        retained_cpu_mask &= cpu_mask;
        cpu.UnsetRange(start_page, end_page);
        cpu |= retained_cpu_mask;
        UpdateProtection<true, false>();

        for (const auto& [start, end] : upload_mask) {
            func(cpu_addr + start * TRACKER_BYTES_PER_PAGE,
                 (end - start) * TRACKER_BYTES_PER_PAGE);
        }
    }

    static u64 HotStickyResidentPages() noexcept {
        return hot_sticky_pages_total.load(std::memory_order_relaxed);
    }
    static u64 HotStickyDroppedPages() noexcept {
        return hot_sticky_dropped_total.load(std::memory_order_relaxed);
    }
    // L16d: pages bound as small read-only descriptor buffers are the only
    // sticky candidates; static vertex/index streams must keep the fault
    // protocol (a sticky page is re-uploaded on every bind).
    // ZC3: pages backed by a zero-copy buffer. Never write-protected by this
    // tracker (the GPU reads guest memory directly), never hash-tracked.
    void SetZeroCopyRange(u64 offset, u64 size, bool enable) noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page = std::min(
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE),
            NUM_PAGES_PER_REGION);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return;
        }
        if (enable) {
            zero_copy.SetRange(start_page, end_page);
            if (!hot_sticky.None()) {
                DropHotSticky(start_page, end_page);
            }
            UpdateProtection<false, false>();
        } else {
            zero_copy.UnsetRange(start_page, end_page);
            UpdateProtection<true, false>();
        }
    }
    [[nodiscard]] bool AnyHotStickyInRange(u64 offset, u64 size) const noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page = std::min(
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE),
            NUM_PAGES_PER_REGION);
        for (size_t page = start_page; page < end_page; ++page) {
            if (hot_sticky.Get(page)) {
                return true;
            }
        }
        return false;
    }
    [[nodiscard]] bool IsZeroCopyPage(size_t page) const noexcept {
        return zero_copy.Get(page);
    }

    void MarkHotEligible(u64 offset, u64 size) noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return;
        }
        hot_eligible.SetRangeAtomic(start_page, std::min(end_page, NUM_PAGES_PER_REGION));
    }

    // L16: called for fault-driven CPU publications only. Returns the number of
    // pages that became sticky by this call.
    u64 NoteCpuFaultDirty(u64 offset, u64 size) noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page = std::min(
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE),
            NUM_PAGES_PER_REGION);
        u64 promoted = 0;
        // L39b: promote after two faults instead of four (each fault costs
        // ~25-30 us of GpuComm plus a guest stall; a hash evaluation ~1 us).
        const u8 promote_threshold = HashPromote2Enabled() ? HotPromote2Threshold : HotStickyThreshold;
        // L42: a page that faults is under buffer-cache protection whether or
        // not its exact range was ever bound; with the marker every faulting
        // page heats up and can become sticky (45% of faulting pages were
        // never eligible and faulted on every write).
        const bool any_eligible = HashAnyEligibleEnabled();
        for (size_t page = start_page; page < end_page; ++page) {
            if (zero_copy.Get(page)) {
                continue;
            }
            if (!hot_eligible.Get(page)) {
                fault_pages_not_eligible.fetch_add(1, std::memory_order_relaxed);
                if (!any_eligible) {
                    continue;
                }
            }
            if (hot_sticky.Get(page)) {
                fault_pages_sticky.fetch_add(1, std::memory_order_relaxed);
                continue;
            }
            u8& heat = hot_fault_heat[page];
            const u8 bounce_level = heat >> HotBounceShift;
            u8 heat_value = heat & HotHeatMask;
            if (heat_value < HotStickyThreshold) {
                ++heat_value;
            }
            heat = static_cast<u8>(heat_value | (bounce_level << HotBounceShift));
            if (heat_value < promote_threshold) {
                fault_pages_heating.fetch_add(1, std::memory_order_relaxed);
            }
            if (heat_value >= promote_threshold && !hot_sticky.Get(page)) {
                if (hot_sticky_pages_total.load(std::memory_order_relaxed) >= HotStickyPageCapValue()) {
                    break;
                }
                hot_sticky.Set(page);
                hot_sticky_pages_total.fetch_add(1, std::memory_order_relaxed);
                fault_pages_promoted.fetch_add(1, std::memory_order_relaxed);
                ++promoted;
                if (hash_mode) {
                    page_hash[page] = 0;
                    page_hash_epoch[page].store(0, std::memory_order_relaxed);
                    hash_stale_streak[page] = 0;
                    // Promotion discards the old checksum even when no guest
                    // store has occurred since the last dirty-byte consume.
                    // Force the first checksum; zero is not a valid baseline.
                    MarkGuestDirtyRange(cpu_addr + page * TRACKER_BYTES_PER_PAGE,
                                        TRACKER_BYTES_PER_PAGE);
                    RegisterHashTracked();
                }
            }
        }
        return promoted;
    }
    // L18: every page of [offset, offset+size) is sticky.
    [[nodiscard]] bool IsHotStickyRange(u64 offset, u64 size) const noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page ||
            end_page > NUM_PAGES_PER_REGION) {
            return false;
        }
        for (size_t page = start_page; page < end_page; ++page) {
            if (!hot_sticky.Get(page)) {
                return false;
            }
        }
        return true;
    }
    void RestoreHotSticky(size_t start_page, size_t end_page) noexcept {
        if (hash_mode || hot_sticky.None()) {
            return;
        }
        RegionBits sticky(hot_sticky, start_page, end_page);
        cpu |= sticky;
    }
    // L27: demotion without touching page protection from the GPU thread. The
    // pages stop being sticky and are marked CPU-dirty, so the next upload of
    // the range re-uploads and re-protects them on the ordinary upload path
    // (the same place the fault protocol re-protects after an upload).
    void SoftDropHotSticky(size_t start_page, size_t end_page) noexcept {
        if (hot_sticky.None()) {
            return;
        }
        end_page = std::min(end_page, NUM_PAGES_PER_REGION);
        if (start_page >= end_page) {
            return;
        }
        RegionBits sticky(hot_sticky, start_page, end_page);
        if (sticky.None()) {
            return;
        }
        u64 dropped = 0;
        for (size_t page = start_page; page < end_page; ++page) {
            dropped += hot_sticky.Get(page) ? 1 : 0;
        }
        hot_sticky_dropped_total.fetch_add(dropped, std::memory_order_relaxed);
        const u64 previous_total = hot_sticky_pages_total.load(std::memory_order_relaxed);
        hot_sticky_pages_total.store(previous_total > dropped ? previous_total - dropped : 0,
                                     std::memory_order_relaxed);
        hot_sticky &= ~sticky;
        cpu |= sticky;
        if (HashBounceAwareEnabled()) {
            // L39: the page stays one fault away from promotion and its bounce
            // level rises, so the next residency lasts longer.
            for (size_t page = start_page; page < end_page; ++page) {
                if (!sticky.Get(page)) {
                    continue;
                }
                const u8 level = std::min<u8>(
                    static_cast<u8>((hot_fault_heat[page] >> HotBounceShift) + 1), HotBounceMax);
                hot_fault_heat[page] = static_cast<u8>((HotStickyThreshold - 1) |
                                                       (level << HotBounceShift));
            }
            return;
        }
        std::fill(hot_fault_heat.begin() + start_page, hot_fault_heat.begin() + end_page, 0);
    }
    void DropHotSticky(size_t start_page, size_t end_page) noexcept {
        if (hot_sticky.None()) {
            return;
        }
        end_page = std::min(end_page, NUM_PAGES_PER_REGION);
        if (start_page >= end_page) {
            return;
        }
        RegionBits sticky(hot_sticky, start_page, end_page);
        if (sticky.None()) {
            return;
        }
        u64 dropped = 0;
        for (size_t page = start_page; page < end_page; ++page) {
            dropped += hot_sticky.Get(page) ? 1 : 0;
        }
        hot_sticky_dropped_total.fetch_add(dropped, std::memory_order_relaxed);
        const u64 previous_total = hot_sticky_pages_total.load(std::memory_order_relaxed);
        hot_sticky_pages_total.store(previous_total > dropped ? previous_total - dropped : 0,
                                     std::memory_order_relaxed);
        hot_sticky &= ~sticky;
        if (hash_mode) {
            // L30: convert the hash-tracked state precisely. A page whose
            // content differs from its recorded hash was written by the CPU
            // after the last evaluation: it keeps a pending cpu bit and is
            // uploaded by the transaction that follows. An unchanged page is
            // clean. Either way it is write-protected again below, so the next
            // guest write is observed by the fault protocol.
            for (const auto& [run_start, run_end] : sticky) {
                for (size_t page = run_start; page < run_end; ++page) {
                    const u64 h = PageChecksum(reinterpret_cast<const void*>(
                        cpu_addr + page * TRACKER_BYTES_PER_PAGE));
                    if (h != page_hash[page]) {
                        page_hash[page] = h;
                        cpu.SetRangeAtomic(page, page + 1);
                    } else {
                        cpu.UnsetRange(page, page + 1);
                    }
                }
            }
        } else {
            // A sticky page was CPU-dirty only because it was hot; its content
            // was uploaded on the bind that precedes GPU ownership. It must now
            // be clean and write-protected again so the next guest write is
            // observed.
            cpu &= ~sticky;
        }
        std::fill(hot_fault_heat.begin() + start_page, hot_fault_heat.begin() + end_page, 0);
        UpdateProtection<true, false>();
    }

    // ---- L21: hash-tracked pages -------------------------------------------
    static void BumpHashEpoch() noexcept {
        hash_epoch.fetch_add(1, std::memory_order_relaxed);
    }
    static void SetHashSubmitEpoch(const u64 epoch) noexcept {
        hash_submit_epoch.store(epoch, std::memory_order_relaxed);
    }
    static u64 HashColdSkips() noexcept {
        return hash_cold_skips.load(std::memory_order_relaxed);
    }
    // L21c: change detector for one tracker page. Two independent hardware
    // CRC chains (Castagnoli + IEEE) over 8-byte words: 64 bits, ~1.5K
    // instructions per 4 KiB, no dependency between the chains.
    static u64 PageChecksum(const void* data) noexcept {
#if defined(__aarch64__)
        // L22: two independent CRC32C chains, one per page half (the chains
        // overlap in the pipeline; 512 crc instructions per page).
        // L35: four independent CRC32C chains, one per page quarter (the
        // crc32 unit has a 3-cycle latency and 1/cycle throughput, so four
        // chains keep it busy; 512 crc instructions per page as before).
        return Common::Crc32c::Page<TRACKER_BYTES_PER_PAGE>(data);
#else
        return XXH3_64bits(data, TRACKER_BYTES_PER_PAGE);
#endif
    }
    static bool HashMode() noexcept {
        return hash_mode;
    }
    static void SetHashMode(const bool enabled) noexcept {
        hash_mode = enabled;
    }
    static std::vector<RegionManager*> HashRegistrySnapshot() {
        std::scoped_lock lk{hash_registry_mutex};
        return hash_registry;
    }
    void RegisterHashTracked() {
        if (hash_registered) {
            return;
        }
        std::scoped_lock lk{hash_registry_mutex};
        if (!hash_registered) {
            hash_registry.push_back(this);
            hash_registered = true;
        }
    }
    // Re-hash every sticky page of [start_page, end_page) at most once per draw
    // epoch; a page whose content differs from the hash it was last uploaded
    // with becomes CPU-dirty (the normal upload path then re-uploads it and
    // clears the bit). Safe without the region lock: only word-atomic ORs on
    // the CPU mask, and every hash evaluation happens on the GPU thread.
    bool EvaluateHashTrackedPages(size_t start_page, size_t end_page) const noexcept {
        if (hot_sticky.None()) {
            return false;
        }
        end_page = std::min(end_page, NUM_PAGES_PER_REGION);
        if (start_page >= end_page) {
            return false;
        }
        const u32 epoch = hash_epoch.load(std::memory_order_relaxed);
        const u64 submit_epoch = hash_submit_epoch.load(std::memory_order_relaxed);
        u8* const dirty_table = GuestDirtyPageTable();
        const bool dirty_audit = dirty_table != nullptr && GuestDirtyPagesAuditEnabled();
        bool changed = false;
        RegionBits sticky(hot_sticky, start_page, end_page);
        for (const auto& [run_start, run_end] : sticky) {
            for (size_t page = run_start; page < run_end; ++page) {
                if (page_hash_epoch[page].load(std::memory_order_relaxed) == epoch) {
                    continue;
                }
                if ((hash_stale_streak[page] >= HashColdStreak || HashSubmitMemoAllEnabled()) &&
                    page_hash_submit_epoch[page] == submit_epoch) {
                    hash_cold_skips.fetch_add(1, std::memory_order_relaxed);
                    continue;
                }
                page_hash_submit_epoch[page] = submit_epoch;
                u64 h = page_hash[page];
                bool marked = true;
                if (ConsumeDirtyByte(dirty_table, dirty_audit, page, marked)) {
                    h = PageChecksum(
                        reinterpret_cast<const void*>(cpu_addr + page * TRACKER_BYTES_PER_PAGE));
                    hash_evaluations.fetch_add(1, std::memory_order_relaxed);
                    if (dirty_audit && !marked && h != page_hash[page]) {
                        if (DirtyByteSet(dirty_table, page)) {
                            hash_dirty_late.fetch_add(1, std::memory_order_relaxed);
                        } else {
                            NoteDirtyMiss(page);
                        }
                    }
                }
                if (h != page_hash[page]) {
                    page_hash[page] = h;
                    cpu.SetRangeAtomic(page, page + 1);
                    hash_changes.fetch_add(1, std::memory_order_relaxed);
                    changed = true;
                }
                page_hash_epoch[page].store(epoch, std::memory_order_relaxed);
            }
        }
        return changed;
    }
    bool EvaluateHashTracked(u64 offset, u64 size) const noexcept {
        if (hot_sticky.None() || size == 0) {
            return false;
        }
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return false;
        }
        return EvaluateHashTrackedPages(start_page, end_page);
    }
    // L29b: readback landing guard. Sticky pages fault on nothing, so a
    // deferred GPU->CPU download could overwrite a CPU write made after the
    // download was planned. The checksum of every sticky page of the
    // destination is captured when the download is planned; at landing a
    // sticky page whose content differs from the captured checksum was written
    // by the CPU in between: the CPU data is newer, the page is skipped and
    // marked dirty (re-upload). Pages not sticky at plan time land as before.
    template <typename Emit>
    void CaptureHashTrackedPages(u64 offset, u64 size, Emit&& emit) const noexcept {
        if (!hash_mode || hot_sticky.None() || size == 0) {
            return;
        }
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page = std::min(
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE),
            NUM_PAGES_PER_REGION);
        for (size_t page = start_page; page < end_page; ++page) {
            if (!hot_sticky.Get(page)) {
                continue;
            }
            const VAddr page_addr = cpu_addr + page * TRACKER_BYTES_PER_PAGE;
            emit(page_addr, PageChecksum(reinterpret_cast<const void*>(page_addr)));
        }
    }
    template <typename Captured, typename Func>
    void ForEachDownloadLandingRun(u64 offset, u64 size, const Captured& captured,
                                   Func&& func) noexcept {
        if (!hash_mode || captured.empty() || hot_sticky.None() || size == 0) {
            func(offset, size);
            return;
        }
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page = std::min(
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE),
            NUM_PAGES_PER_REGION);
        if (start_page >= end_page) {
            func(offset, size);
            return;
        }
        const u64 end = offset + size;
        u64 run_begin = offset;
        for (size_t page = start_page; page < end_page; ++page) {
            if (!hot_sticky.Get(page)) {
                continue;
            }
            const VAddr page_addr = cpu_addr + page * TRACKER_BYTES_PER_PAGE;
            const u64* planned = nullptr;
            for (const auto& entry : captured) {
                if (entry.first == page_addr) {
                    planned = &entry.second;
                    break;
                }
            }
            if (planned == nullptr) {
                continue;
            }
            const u64 h = PageChecksum(reinterpret_cast<const void*>(page_addr));
            if (h == *planned) {
                continue;
            }
            page_hash[page] = h;
            cpu.SetRangeAtomic(page, page + 1);
            hash_download_skips.fetch_add(1, std::memory_order_relaxed);
            const u64 page_begin = static_cast<u64>(page) * TRACKER_BYTES_PER_PAGE;
            const u64 page_end = page_begin + TRACKER_BYTES_PER_PAGE;
            if (page_begin > run_begin) {
                func(run_begin, std::min(page_begin, end) - run_begin);
            }
            run_begin = std::max(run_begin, std::min(page_end, end));
        }
        if (run_begin < end) {
            func(run_begin, end - run_begin);
        }
    }
    // After an upload copy: a sticky page whose content no longer matches the
    // hash it was evaluated with may have produced a torn copy. It is marked
    // dirty again (the retry re-uploads it) and the call reports "unclean",
    // exactly like an unclean descriptor-snapshot untrack.
    bool VerifyHashTracked(u64 offset, u64 size) const noexcept {
        if (hot_sticky.None() || size == 0) {
            return true;
        }
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page = std::min(
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE),
            NUM_PAGES_PER_REGION);
        if (start_page >= end_page) {
            return true;
        }
        bool clean = true;
        RegionBits sticky(hot_sticky, start_page, end_page);
        for (const auto& [run_start, run_end] : sticky) {
            for (size_t page = run_start; page < run_end; ++page) {
                if (hash_stale_streak[page] >= HashVerifySkipStreak) {
                    hash_verify_skipped.fetch_add(1, std::memory_order_relaxed);
                    continue;
                }
                const u64 h = PageChecksum(
                    reinterpret_cast<const void*>(cpu_addr + page * TRACKER_BYTES_PER_PAGE));
                hash_verify_evals.fetch_add(1, std::memory_order_relaxed);
                if (h != page_hash[page]) {
                    page_hash[page] = h;
                    cpu.SetRangeAtomic(page, page + 1);
                    hash_torn.fetch_add(1, std::memory_order_relaxed);
                    clean = false;
                }
            }
        }
        return clean;
    }
    // Sweep helper: evaluate every sticky page of this region and report the
    // changed ones as merged [addr, size) runs.
    void ScanHashTracked(auto&& func) noexcept {
        if (hot_sticky.None()) {
            return;
        }
        const u32 epoch = hash_epoch.load(std::memory_order_relaxed);
        const bool scan_backoff = HashScanBackoffEnabled();
        const bool fast_demote = HashFastDemoteEnabled();
        const bool fast_demote_8 = HashFastDemote8Enabled();
        const bool bounce_aware = HashBounceAwareEnabled();
        const u64 scan_submit_epoch = hash_submit_epoch.load(std::memory_order_relaxed);
        u8* const dirty_table = GuestDirtyPageTable();
        const bool dirty_audit = dirty_table != nullptr && GuestDirtyPagesAuditEnabled();
        size_t run_begin = NUM_PAGES_PER_REGION;
        size_t run_end = 0;
        boost::container::small_vector<std::pair<size_t, size_t>, 8> demote_runs;
        size_t demote_begin = NUM_PAGES_PER_REGION;
        size_t demote_end = 0;
        const auto note_demote = [&](const size_t page) {
            if (demote_begin < demote_end && demote_end == page) {
                demote_end = page + 1;
                return;
            }
            if (demote_begin < demote_end) {
                demote_runs.emplace_back(demote_begin, demote_end);
            }
            demote_begin = page;
            demote_end = page + 1;
        };
        const auto flush = [&] {
            if (run_begin < run_end) {
                func(cpu_addr + run_begin * TRACKER_BYTES_PER_PAGE,
                     (run_end - run_begin) * TRACKER_BYTES_PER_PAGE);
            }
            run_begin = NUM_PAGES_PER_REGION;
            run_end = 0;
        };
        for (const auto& [sticky_start, sticky_end] : hot_sticky) {
            for (size_t page = sticky_start; page < sticky_end; ++page) {
                bool dirty = cpu.Get(page);
                if (scan_backoff && !dirty) {
                    // L35: a page that has not changed for a long time is
                    // re-hashed by the sweep less often; a bind of the page
                    // still evaluates it on the bind path.
                    const u16 streak = hash_stale_streak[page];
                    const u64 mask = streak >= HashBackoffStreakFar ? 3u
                                     : streak >= HashBackoffStreakNear ? 1u
                                                                       : 0u;
                    if (mask != 0 && (scan_submit_epoch & mask) != 0) {
                        hash_backoff_skips.fetch_add(1, std::memory_order_relaxed);
                        continue;
                    }
                }
                if (page_hash_epoch[page].load(std::memory_order_relaxed) != epoch) {
                    u64 h = page_hash[page];
                    bool marked = true;
                    if (ConsumeDirtyByte(dirty_table, dirty_audit, page, marked)) {
                        h = PageChecksum(
                            reinterpret_cast<const void*>(cpu_addr +
                                                          page * TRACKER_BYTES_PER_PAGE));
                        hash_evaluations.fetch_add(1, std::memory_order_relaxed);
                        if (dirty_audit && !marked && h != page_hash[page]) {
                            if (DirtyByteSet(dirty_table, page)) {
                                hash_dirty_late.fetch_add(1, std::memory_order_relaxed);
                            } else {
                                NoteDirtyMiss(page);
                            }
                        }
                    }
                    page_hash_submit_epoch[page] = hash_submit_epoch.load(std::memory_order_relaxed);
                    if (h != page_hash[page]) {
                        page_hash[page] = h;
                        cpu.SetRangeAtomic(page, page + 1);
                        hash_changes.fetch_add(1, std::memory_order_relaxed);
                        dirty = true;
                        hash_stale_streak[page] = 0;
                    } else if (!dirty) {
                        if (hash_stale_streak[page] < HashStaticStreak) {
                            ++hash_stale_streak[page];
                        }
                        // L36: dormant pages leave the hash set quickly (the
                        // fault protocol is free until the page is written).
                        const u8 bounce_shift =
                            bounce_aware ? static_cast<u8>(hot_fault_heat[page] >> HotBounceShift)
                                         : 0;
                        const u16 static_streak = static_cast<u16>(
                            (fast_demote_8 ? HashFast8StaticStreak
                             : fast_demote ? HashFastStaticStreak
                                           : HashStaticStreak)
                            << bounce_shift);
                        const u16 demote_streak = static_cast<u16>(
                            (fast_demote_8 ? HashFast8DemoteStreak
                             : fast_demote ? HashFastDemoteStreak
                                           : HashDemoteStreak)
                            << bounce_shift);
                        if (hash_stale_streak[page] >= static_streak ||
                            (hash_stale_streak[page] >= demote_streak &&
                             hot_sticky_pages_total.load(std::memory_order_relaxed) >=
                                 HashDemotePressureValue())) {
                            note_demote(page);
                        }
                    }
                    page_hash_epoch[page].store(epoch, std::memory_order_relaxed);
                }
                if (dirty) {
                    if (run_begin < run_end && run_end == page) {
                        run_end = page + 1;
                    } else {
                        flush();
                        run_begin = page;
                        run_end = page + 1;
                    }
                }
            }
        }
        flush();
        if (demote_begin < demote_end) {
            demote_runs.emplace_back(demote_begin, demote_end);
        }
        if (!demote_runs.empty()) {
            std::scoped_lock lk{lock};
            u64 demoted = 0;
            for (const auto& [start, end] : demote_runs) {
                demoted += end - start;
                std::fill(hash_stale_streak.begin() + start, hash_stale_streak.begin() + end, 0);
                SoftDropHotSticky(start, end);
            }
            hash_demotions.fetch_add(demoted, std::memory_order_relaxed);
        }
    }
    static u64 HashDemotions() noexcept {
        return hash_demotions.load(std::memory_order_relaxed);
    }
    static u64 HashVerifyEvals() noexcept {
        return hash_verify_evals.load(std::memory_order_relaxed);
    }
    static u64 HashVerifySkipped() noexcept {
        return hash_verify_skipped.load(std::memory_order_relaxed);
    }
    // L23: maximal page runs of [offset, offset+size) with a constant sticky
    // state; func(run_offset, run_size, sticky). Runs are clipped to the query.
    void ForEachStickyPartition(u64 offset, u64 size, auto&& func) const noexcept {
        if (size == 0) {
            return;
        }
        const u64 begin = SanitizeAddress(offset);
        const u64 end = SanitizeAddress(offset + size);
        if (end <= begin) {
            return;
        }
        const size_t start_page = begin / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            std::min(Common::DivCeil(end, TRACKER_BYTES_PER_PAGE), NUM_PAGES_PER_REGION);
        if (start_page >= end_page) {
            return;
        }
        size_t run_start = start_page;
        bool run_sticky = hot_sticky.Get(start_page);
        for (size_t page = start_page + 1; page <= end_page; ++page) {
            const bool sticky = page < end_page ? hot_sticky.Get(page) : !run_sticky;
            if (sticky == run_sticky) {
                continue;
            }
            const u64 run_begin = std::max<u64>(run_start * TRACKER_BYTES_PER_PAGE, begin);
            const u64 run_end = std::min<u64>(page * TRACKER_BYTES_PER_PAGE, end);
            if (run_end > run_begin) {
                func(run_begin, run_end - run_begin, run_sticky);
            }
            run_start = page;
            run_sticky = sticky;
        }
    }
    void DropHotStickyRange(u64 offset, u64 size) noexcept {
        if (hot_sticky.None() || size == 0) {
            return;
        }
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return;
        }
        DropHotSticky(start_page, end_page);
    }
    static u64 HashEvaluations() noexcept {
        return hash_evaluations.load(std::memory_order_relaxed);
    }
    // L60 dirty-byte consumption: pages skipped because their byte was clean,
    // pages whose byte was set, and (audit only) pages whose checksum changed
    // while the byte was clean = writers the JIT/host marking does not cover.
    static u64 HashDirtyClean() noexcept {
        return hash_dirty_clean.load(std::memory_order_relaxed);
    }
    static u64 HashDirtyMarked() noexcept {
        return hash_dirty_marked.load(std::memory_order_relaxed);
    }
    static u64 HashDirtyMisses() noexcept {
        return hash_dirty_misses.load(std::memory_order_relaxed);
    }
    static u64 HashDirtyLate() noexcept {
        return hash_dirty_late.load(std::memory_order_relaxed);
    }
    static u64 HashDirtyMissAddress(const size_t index) noexcept {
        return hash_dirty_miss_ring[index & 15].load(std::memory_order_relaxed);
    }
    void NoteDirtyMiss(const size_t page) const noexcept {
        hash_dirty_misses.fetch_add(1, std::memory_order_relaxed);
        const u32 slot = hash_dirty_miss_ring_next.fetch_add(1, std::memory_order_relaxed);
        hash_dirty_miss_ring[slot & 15].store(cpu_addr + page * TRACKER_BYTES_PER_PAGE,
                                              std::memory_order_relaxed);
    }
    // Audit helper: the byte of `page` right now (no consume).
    bool DirtyByteSet(u8* const dirty_table, const size_t page) const noexcept {
        const u64 index = ((cpu_addr / TRACKER_BYTES_PER_PAGE + page) & GUEST_DIRTY_PAGE_INDEX_MASK)
                          << GuestDirtyPageStrideShift();
        for (unsigned slot = 0; slot < GuestDirtyPageTableCount(); ++slot) {
            if (__atomic_load_n(dirty_table + (u64{slot} << 28) + index, __ATOMIC_ACQUIRE)) return true;
        }
        return false;
    }
    // Consumes the dirty byte of `page`; returns true when a checksum is still
    // required (dirty byte, legacy CPU invalidation, no table, or audit mode).
    // `marked` reports either independent source of pending invalidation.
    bool ConsumeDirtyByte(u8* const dirty_table, const bool dirty_audit, const size_t page,
                          bool& marked) const noexcept {
        marked = true;
        if (dirty_table == nullptr) {
            return true;
        }
        u8* const dirty_byte =
            dirty_table + (((cpu_addr / TRACKER_BYTES_PER_PAGE + page) & GUEST_DIRTY_PAGE_INDEX_MASK)
                           << GuestDirtyPageStrideShift());
        static const bool read_first = Common::TitleScopedOptimizationMarkerEnabled(
            "run-enable-dirty-pages-read-first-ab");
        // An RMW of an already-clear byte still obtains exclusive ownership of
        // the cache line shared with guest writers. A clean acquire load has
        // the same observation point without writing that line. A concurrent
        // mark after this load stays set for the next evaluation; dirty bytes
        // retain the original acquire/release exchange before the checksum.
        marked = false;
        const unsigned table_count = GuestDirtyPageTableCount();
        // All slots are scanned, including currently unused ones: thread creation
        // cannot publish a new writer outside a sampled active-slot count.
        for (unsigned slot = 0; slot < table_count; ++slot) {
            auto* const flag = dirty_byte + (u64{slot} << 28);
            if ((!read_first && table_count == 1) || __atomic_load_n(flag, __ATOMIC_ACQUIRE) != 0) {
                const bool consumed = __atomic_exchange_n(flag, u8{0}, __ATOMIC_ACQ_REL) != 0;
                marked = marked || consumed;
            }
        }
        // Mapping changes, alias invalidations and the protected-page protocol
        // can invalidate a buffer without executing an instrumented guest store.
        // A clean JIT flag must never override that existing dirty state.
        marked = marked || cpu.Get(page);
        if (marked) {
            hash_dirty_marked.fetch_add(1, std::memory_order_relaxed);
            return true;
        }
        hash_dirty_clean.fetch_add(1, std::memory_order_relaxed);
        return dirty_audit;
    }
    static u64 HashChanges() noexcept {
        return hash_changes.load(std::memory_order_relaxed);
    }
    static u64 HashTorn() noexcept {
        return hash_torn.load(std::memory_order_relaxed);
    }
    static u64 HashBackoffSkips() noexcept {
        return hash_backoff_skips.load(std::memory_order_relaxed);
    }
    static bool HashSubmitMemoAllEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            ::access("/data/data/app.lsx4.android/files/lsx4-home/run-enable-hash-submit-memo-all-ab",
                     F_OK) == 0;
        return enabled;
#else
        return false;
#endif
    }
    static bool HashFastDemoteEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            Common::TitleScopedOptimizationMarkerEnabled("run-enable-hash-fast-demote-ab");
        return enabled;
#else
        return false;
#endif
    }
    static bool HashPromote2Enabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            ::access("/data/data/app.lsx4.android/files/lsx4-home/run-enable-hash-promote-2-ab",
                     F_OK) == 0;
        return enabled;
#else
        return false;
#endif
    }
    static bool HashAnyEligibleEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            ::access("/data/data/app.lsx4.android/files/lsx4-home/run-enable-hash-any-eligible-ab",
                     F_OK) == 0;
        return enabled;
#else
        return false;
#endif
    }
    static bool HashCap16kEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            ::access("/data/data/app.lsx4.android/files/lsx4-home/run-enable-hash-cap-16k-ab",
                     F_OK) == 0;
        return enabled;
#else
        return false;
#endif
    }
    static bool HashBounceAwareEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            Common::TitleScopedOptimizationMarkerEnabled("run-enable-hash-bounce-aware-ab");
        return enabled;
#else
        return false;
#endif
    }
    static bool HashFastDemote8Enabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            ::access("/data/data/app.lsx4.android/files/lsx4-home/run-enable-hash-fast-demote-8-ab",
                     F_OK) == 0;
        return enabled;
#else
        return false;
#endif
    }
    static bool HashScanBackoffEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            ::access("/data/data/app.lsx4.android/files/lsx4-home/run-enable-hash-scan-backoff-ab",
                     F_OK) == 0;
        return enabled;
#else
        return false;
#endif
    }
    static void NoteWrittenDrops(u64 pages) noexcept {
        hash_written_drops.fetch_add(pages, std::memory_order_relaxed);
    }
    static u64 HashWrittenDrops() noexcept {
        return hash_written_drops.load(std::memory_order_relaxed);
    }
    static u64 HashDownloadSkips() noexcept {
        return hash_download_skips.load(std::memory_order_relaxed);
    }
    [[nodiscard]] RegionBits CaptureCpuUploadMask(u64 offset, u64 size) const noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        return RegionBits(cpu, start_page, std::min(end_page, NUM_PAGES_PER_REGION));
    }

    void DemoteReadOnlyStreaming(u64 offset, u64 size) noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page = std::min(
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE),
            NUM_PAGES_PER_REGION);
        if (start_page >= end_page) {
            return;
        }
        read_only_streaming.UnsetRange(start_page, end_page);
        std::fill(read_only_stream_heat.begin() + start_page,
                  read_only_stream_heat.begin() + end_page, 0);
    }

    [[nodiscard]] u64 CommitReadOnlyStreamingUpload(
        u64 offset, u64 size, const RegionBits& uploaded_cpu_mask) {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page = std::min(
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE),
            NUM_PAGES_PER_REGION);
        if (start_page >= end_page) {
            return 0;
        }
        u64 promoted_pages = 0;
        bool writeability_changed = false;
        for (size_t page = start_page; page < end_page; ++page) {
            if (!uploaded_cpu_mask.Get(page)) {
                continue;
            }
            u8& heat = read_only_stream_heat[page];
            heat = std::min<u8>(3, static_cast<u8>(heat + 1));
            if (heat != 3 || read_only_streaming.Get(page)) {
                continue;
            }
            read_only_streaming.Set(page);
            cpu.Set(page);
            writeability_changed = true;
            ++promoted_pages;
        }
        if (writeability_changed) {
            UpdateProtection<false, false>();
        }
        return promoted_pages;
    }

    template <Type type>
    [[nodiscard]] bool IsRegionModified(u64 offset, u64 size) noexcept {
        RENDERER_TRACE;
        if constexpr (type == Type::CPU) {
            if (hash_mode) {
                EvaluateHashTracked(offset, size);
            }
        }
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return false;
        }

        const RegionBits& bits = GetRegionBits<type>();
        RegionBits test(bits, start_page, end_page);
        return test.Any();
    }

    template <Type type>
    [[nodiscard]] bool IsRegionModifiedDirect(u64 offset, u64 size) noexcept {
        RENDERER_TRACE;
        if constexpr (type == Type::CPU) {
            if (hash_mode) {
                EvaluateHashTracked(offset, size);
            }
        }
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return false;
        }

        // Exact equivalent of constructing a range-masked RegionBits and
        // calling Any(), without materializing and scanning the zero-filled
        // words outside the query. Dirty ownership and mutation stay under
        // the existing RegionManager lock held by MemoryTracker.
        return GetRegionBits<type>().AnyInRange(start_page, end_page);
    }

    [[nodiscard]] bool HasGpuDirtyUploadOverlap(u64 offset, u64 size) noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return false;
        }
        RegionBits upload_mask(cpu, start_page, end_page);
        const RegionBits stale_mask(snapshot_stale, start_page, end_page);
        upload_mask |= stale_mask;
        const RegionBits gpu_mask(gpu, start_page, end_page);
        upload_mask &= gpu_mask;
        return upload_mask.Any();
    }

    template <typename Func>
    [[nodiscard]] u64 ForEachSnapshotGpuConflictRange(
        u64 offset, u64 size, Func&& func) const noexcept {
        const size_t start_page = SanitizeAddress(offset) / TRACKER_BYTES_PER_PAGE;
        const size_t end_page =
            Common::DivCeil(SanitizeAddress(offset + size), TRACKER_BYTES_PER_PAGE);
        if (start_page >= NUM_PAGES_PER_REGION || end_page <= start_page) {
            return 0;
        }

        const size_t clamped_end = std::min(end_page, NUM_PAGES_PER_REGION);
        u64 classified_bytes = 0;
        size_t run_start = start_page;
        SnapshotGpuConflictDisposition run_disposition{};
        bool have_run = false;
        const auto flush_run = [&](const size_t run_end) {
            if (!have_run || run_start >= run_end) {
                return;
            }
            const VAddr begin = std::max<VAddr>(
                cpu_addr + run_start * TRACKER_BYTES_PER_PAGE,
                cpu_addr + offset);
            const VAddr end = std::min<VAddr>(
                cpu_addr + run_end * TRACKER_BYTES_PER_PAGE,
                cpu_addr + offset + size);
            if (begin < end) {
                func(begin, end - begin, run_disposition);
                classified_bytes += end - begin;
            }
        };

        for (size_t page = start_page; page < clamped_end; ++page) {
            if (!gpu.Get(page)) {
                flush_run(page);
                have_run = false;
                continue;
            }
            const SnapshotGpuConflictDisposition disposition = [&] {
                if (cpu.Get(page)) {
                    // CPU and GPU dirty bits can legitimately overlap until
                    // the next synchronization transaction.  The monotonic
                    // ownership stamp records which publication happened
                    // last, so resolve the overlap instead of discarding the
                    // whole draw.  A zero/unknown stamp remains fail-closed.
                    switch (SnapshotOwnershipFromStamp(ownership_stamps[page])) {
                    case SnapshotOwnership::Host:
                        return SnapshotGpuConflictDisposition::PreferHost;
                    case SnapshotOwnership::Gpu:
                        return SnapshotGpuConflictDisposition::ResolveGpu;
                    case SnapshotOwnership::Unknown:
                        return SnapshotGpuConflictDisposition::CpuConflict;
                    }
                    return SnapshotGpuConflictDisposition::CpuConflict;
                }
                if (!snapshot_stale.Get(page)) {
                    return SnapshotGpuConflictDisposition::ResolveGpu;
                }
                switch (SnapshotOwnershipFromStamp(ownership_stamps[page])) {
                case SnapshotOwnership::Host:
                    return SnapshotGpuConflictDisposition::PreferHost;
                case SnapshotOwnership::Gpu:
                    return SnapshotGpuConflictDisposition::ResolveGpu;
                case SnapshotOwnership::Unknown:
                    return SnapshotGpuConflictDisposition::Unknown;
                }
                return SnapshotGpuConflictDisposition::Unknown;
            }();
            if (!have_run || disposition != run_disposition) {
                flush_run(page);
                run_start = page;
                run_disposition = disposition;
                have_run = true;
            }
        }
        flush_run(clamped_end);
        return classified_bytes;
    }

    LockType lock;

private:
    template <bool track, bool is_read>
    void UpdateProtection() {
        RENDERER_TRACE;
        // L21: hash-tracked (sticky) pages are never write-protected; their
        // changes are found by content hash, not by faults.
        RegionBits write_target = cpu;
        if (hash_mode) {
            write_target |= hot_sticky;
        }
        // ZC3: zero-copy pages stay writable; the GPU sees every CPU write.
        write_target |= zero_copy;
        RegionBits mask = is_read ? (~gpu ^ readable) : (write_target ^ writeable);
        if (mask.None()) {
            return;
        }
        if constexpr (is_read) {
            readable = ~gpu;
        } else {
            writeable = write_target;
        }
        tracker->UpdatePageWatchersForRegion<track, is_read>(cpu_addr, mask);
    }

    PageManager* tracker;
    VAddr cpu_addr = 0;
    mutable RegionBits cpu;
    RegionBits gpu;
    RegionBits snapshot_stale;
    RegionBits read_only_streaming;
    std::array<u8, NUM_PAGES_PER_REGION> read_only_stream_heat{};
    // L16: pages the guest keeps writing every frame. Once hot they stay
    // writable and permanently CPU-dirty (uploaded on every bind) instead of
    // paying fault + cross-thread invalidation + mprotect flapping per frame.
    // GPU ownership of a page clears its sticky state.
    RegionBits hot_sticky;
    RegionBits hot_eligible;
    RegionBits zero_copy;
    std::array<u8, NUM_PAGES_PER_REGION> hot_fault_heat{};
    static constexpr u8 HotStickyThreshold = 4;
    // Global bound on sticky pages (all regions): 2048 pages = 8 MiB.
    static constexpr u64 HotStickyPageCap = 8192;
    static inline std::atomic<u64> hot_sticky_pages_total{0};
    static inline std::atomic<u64> hot_sticky_dropped_total{0};
    static inline std::atomic<u64> fault_pages_not_eligible{0};
    static inline std::atomic<u64> fault_pages_sticky{0};
    static inline std::atomic<u64> fault_pages_heating{0};
    static inline std::atomic<u64> fault_pages_promoted{0};

public:
    [[nodiscard]] static u64 FaultPagesNotEligible() noexcept {
        return fault_pages_not_eligible.load(std::memory_order_relaxed);
    }
    [[nodiscard]] static u64 FaultPagesSticky() noexcept {
        return fault_pages_sticky.load(std::memory_order_relaxed);
    }
    [[nodiscard]] static u64 FaultPagesHeating() noexcept {
        return fault_pages_heating.load(std::memory_order_relaxed);
    }
    [[nodiscard]] static u64 FaultPagesPromoted() noexcept {
        return fault_pages_promoted.load(std::memory_order_relaxed);
    }
    static inline std::atomic<u64> fault_pages_not_candidate{0};
    static void NoteFaultPagesNotCandidate(const u64 pages) noexcept {
        fault_pages_not_candidate.fetch_add(pages, std::memory_order_relaxed);
    }
    [[nodiscard]] static u64 FaultPagesNotCandidate() noexcept {
        return fault_pages_not_candidate.load(std::memory_order_relaxed);
    }

private:
    // L21: hash-tracked mode (marker run-enable-hash-tracked-pages-ab). Sticky
    // pages are clean in `cpu` but never write-protected; page_hash holds the
    // XXH3 of the content the page was last evaluated with, page_hash_epoch
    // the draw epoch of that evaluation.
    static inline bool hash_mode{false};
    static inline std::atomic<u32> hash_epoch{1};
    static inline std::atomic<u64> hash_evaluations{0};
    static inline std::atomic<u64> hash_dirty_clean{0};
    static inline std::atomic<u64> hash_dirty_marked{0};
    static inline std::atomic<u64> hash_dirty_misses{0};
    static inline std::atomic<u64> hash_dirty_late{0};
    static inline std::array<std::atomic<u64>, 16> hash_dirty_miss_ring{};
    static inline std::atomic<u32> hash_dirty_miss_ring_next{0};
    static inline std::atomic<u64> hash_changes{0};
    static inline std::atomic<u64> hash_torn{0};
    static inline std::atomic<u64> hash_backoff_skips{0};
    static inline std::atomic<u64> hash_written_drops{0};
    static inline std::atomic<u64> hash_download_skips{0};
    static inline std::mutex hash_registry_mutex;
    static inline std::vector<RegionManager*> hash_registry;
    bool hash_registered{false};
    mutable std::array<u64, NUM_PAGES_PER_REGION> page_hash{};
    mutable std::array<std::atomic<u32>, NUM_PAGES_PER_REGION> page_hash_epoch{};
    // L21b: consecutive sweep scans without a content change; reaching
    // HashDemoteStreak returns the page to the fault protocol.
    mutable std::array<u16, NUM_PAGES_PER_REGION> hash_stale_streak{};
    static constexpr u16 HashDemoteStreak = 256;
    // L21d: unchanged for this many scans -> static page, demoted regardless of
    // pressure (about 43 s at ~24 sweep scans per second).
    static constexpr u16 HashStaticStreak = 1024;
    // L21c: evict cold pages only when the sticky set is nearly full.
    static constexpr u64 HashDemotePressure = HotStickyPageCap - 512;
    // L39d: a larger sticky set behind run-enable-hash-cap-16k-ab. With L39 the
    // resident count sits at the cap and pressure demotion keeps the
    // promote/demote churn alive (~950 promotions/s); more room lets pages
    // settle at their bounce level instead of faulting again.
    static constexpr u64 HotStickyPageCap16k = 16384;
    [[nodiscard]] static u64 HotStickyPageCapValue() noexcept {
        return HashCap16kEnabled() ? HotStickyPageCap16k : HotStickyPageCap;
    }
    [[nodiscard]] static u64 HashDemotePressureValue() noexcept {
        return HotStickyPageCapValue() - 512;
    }
    static inline std::atomic<u64> hash_demotions{0};
    static inline std::atomic<u64> hash_verify_evals{0};
    static inline std::atomic<u64> hash_verify_skipped{0};
    // L24: cold pages (unchanged for HashColdStreak scans) are re-hashed by the
    // bind path once per submit epoch instead of once per draw epoch.
    static constexpr u16 HashColdStreak = 8;
    static constexpr u16 HashBackoffStreakNear = 32;
    static constexpr u16 HashBackoffStreakFar = 128;
    static constexpr u16 HashFastDemoteStreak = 16;
    static constexpr u16 HashFastStaticStreak = 64;
    static constexpr u16 HashFast8DemoteStreak = 8;
    static constexpr u16 HashFast8StaticStreak = 32;
    static constexpr u8 HotPromote2Threshold = 2;
    static constexpr u8 HotHeatMask = 0x0F;
    static constexpr u8 HotBounceShift = 4;
    static constexpr u8 HotBounceMax = 3;
    static inline std::atomic<u64> hash_submit_epoch{1};
    static inline std::atomic<u64> hash_cold_skips{0};
    mutable std::array<u64, NUM_PAGES_PER_REGION> page_hash_submit_epoch{};
    // L23b: pages unchanged for this many scans skip the post-copy check.
    static constexpr u16 HashVerifySkipStreak = 8;
    std::array<u64, NUM_PAGES_PER_REGION> ownership_stamps{};
    RegionBits writeable;
    RegionBits readable;
};

}

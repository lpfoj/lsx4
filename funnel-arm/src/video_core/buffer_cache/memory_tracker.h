// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include "common/title_scoped_optimization_marker.h"
#include <algorithm>
#include <atomic>
#include <deque>
#include <limits>
#include <mutex>
#include <span>
#include <thread>
#include <type_traits>
#include <vector>
#include <boost/container/small_vector.hpp>
#ifdef __ANDROID__
#include <unistd.h>
#include <android/log.h>
#endif

#include "common/debug.h"
#include "common/scope_exit.h"
#include "common/types.h"
#include "video_core/buffer_cache/region_manager.h"

namespace VideoCore {

[[nodiscard]] bool ExecutorDirectRegionModifiedRangeEnabled() noexcept;
[[nodiscard]] bool ExecutorSm8650CombinedCpuSnapshotQueryEnabled() noexcept;
void RecordDescriptorProtectionCohortTransaction(u64 write_ranges) noexcept;

enum class SnapshotTransactionResult : u8 {
    Complete,
    NoUpload,
    GpuDirty,
    Busy,
    Overlap,
    Unsupported,
    Invalid,
    CopyFailed,
};

enum class SnapshotTransactionAction : u8 {
    Complete,
    ResolveGpu,
    Retry,
    FailClosed,
};

[[nodiscard]] constexpr SnapshotTransactionAction DecideSnapshotTransactionAction(
    const SnapshotTransactionResult result) noexcept {
    switch (result) {
    case SnapshotTransactionResult::Complete:
    case SnapshotTransactionResult::NoUpload:
        return SnapshotTransactionAction::Complete;
    case SnapshotTransactionResult::GpuDirty:
        return SnapshotTransactionAction::ResolveGpu;
    case SnapshotTransactionResult::Busy:
    case SnapshotTransactionResult::Overlap:
        return SnapshotTransactionAction::Retry;
    case SnapshotTransactionResult::Unsupported:
    case SnapshotTransactionResult::Invalid:
    case SnapshotTransactionResult::CopyFailed:
        return SnapshotTransactionAction::FailClosed;
    }
    return SnapshotTransactionAction::FailClosed;
}

[[nodiscard]] constexpr SnapshotTransactionResult SnapshotTrackFailureResult(
    const DescriptorSnapshotTrackResult result) noexcept {
    switch (result) {
    case DescriptorSnapshotTrackResult::Tracked:
        return SnapshotTransactionResult::Complete;
    case DescriptorSnapshotTrackResult::Busy:
        return SnapshotTransactionResult::Busy;
    case DescriptorSnapshotTrackResult::Overlap:
        return SnapshotTransactionResult::Overlap;
    case DescriptorSnapshotTrackResult::Unsupported:
        return SnapshotTransactionResult::Unsupported;
    case DescriptorSnapshotTrackResult::Invalid:
        return SnapshotTransactionResult::Invalid;
    }
    return SnapshotTransactionResult::Invalid;
}

class MemoryTracker {
public:
    static constexpr size_t MAX_CPU_PAGE_BITS = 40;
    static constexpr size_t NUM_HIGH_PAGES = 1ULL << (MAX_CPU_PAGE_BITS - TRACKER_HIGHER_PAGE_BITS);
    static constexpr size_t MANAGER_POOL_SIZE = 32;

public:
    explicit MemoryTracker(PageManager& tracker_)
        : tracker{&tracker_},
          direct_region_modified_range{
              ExecutorDirectRegionModifiedRangeEnabled()},
          combined_cpu_snapshot_query{
              ExecutorSm8650CombinedCpuSnapshotQueryEnabled()} {
        for (auto& manager : published_top_tier) {
            manager.store(nullptr, std::memory_order_relaxed);
        }
        RegionManager::SetHashMode(HashTrackedEnabled());
    }
    ~MemoryTracker() = default;

    static bool LockFreeQueryEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            Common::TitleScopedOptimizationMarkerEnabled("run-enable-tracker-lockfree-query-ab");
        return enabled;
#else
        return false;
#endif
    }

    bool IsRegionCpuModified(VAddr query_cpu_addr, u64 query_size) noexcept {
        if (LockFreeQueryEnabled()) {
            return IteratePages<true>(
                query_cpu_addr, query_size,
                [](RegionManager* manager, u64 offset, size_t size) {
                    return manager->template IsRegionModifiedLockFree<Type::CPU>(offset, size);
                });
        }
        if (direct_region_modified_range) {
            return IteratePages<true>(
                query_cpu_addr, query_size,
                [](RegionManager* manager, u64 offset, size_t size) {
                    std::scoped_lock lk{manager->lock};
                    return manager->template IsRegionModifiedDirect<Type::CPU>(
                        offset, size);
                });
        }
        return IteratePages<true>(
            query_cpu_addr, query_size, [](RegionManager* manager, u64 offset, size_t size) {
                std::scoped_lock lk{manager->lock};
                return manager->template IsRegionModified<Type::CPU>(offset, size);
            });
    }

    bool IsRegionGpuModified(VAddr query_cpu_addr, u64 query_size) noexcept {
        if (LockFreeQueryEnabled()) {
            return IteratePages<false>(
                query_cpu_addr, query_size,
                [](RegionManager* manager, u64 offset, size_t size) {
                    return manager->template IsRegionModifiedLockFree<Type::GPU>(offset, size);
                });
        }
        if (direct_region_modified_range) {
            return IteratePages<false>(
                query_cpu_addr, query_size,
                [](RegionManager* manager, u64 offset, size_t size) {
                    std::scoped_lock lk{manager->lock};
                    return manager->template IsRegionModifiedDirect<Type::GPU>(
                        offset, size);
                });
        }
        return IteratePages<false>(
            query_cpu_addr, query_size, [](RegionManager* manager, u64 offset, size_t size) {
                std::scoped_lock lk{manager->lock};
                return manager->template IsRegionModified<Type::GPU>(offset, size);
            });
    }

    bool IsRegionSnapshotStale(VAddr query_cpu_addr, u64 query_size) noexcept {
        if (LockFreeQueryEnabled()) {
            return IteratePages<false>(
                query_cpu_addr, query_size,
                [](RegionManager* manager, u64 offset, size_t size) {
                    return manager->IsRegionSnapshotStaleLockFree(offset, size);
                });
        }
        return IteratePages<false>(
            query_cpu_addr, query_size,
            [](RegionManager* manager, u64 offset, size_t size) {
                std::scoped_lock lk{manager->lock};
                return manager->IsRegionSnapshotStale(offset, size);
            });
    }

    bool IsRegionCpuModifiedOrSnapshotStale(
        VAddr query_cpu_addr, u64 query_size) noexcept {
        if (LockFreeQueryEnabled()) {
            return IteratePages<true>(
                query_cpu_addr, query_size,
                [](RegionManager* manager, u64 offset, size_t size) {
                    return manager->template IsRegionModifiedLockFree<Type::CPU>(offset, size) ||
                           manager->IsRegionSnapshotStaleLockFree(offset, size);
                });
        }
        if (!combined_cpu_snapshot_query) {
            return IsRegionCpuModified(query_cpu_addr, query_size) ||
                   IsRegionSnapshotStale(query_cpu_addr, query_size);
        }
        return IteratePages<true>(
            query_cpu_addr, query_size,
            [this](RegionManager* manager, u64 offset, size_t size) {
                std::scoped_lock lk{manager->lock};
                const bool cpu_modified =
                    direct_region_modified_range
                        ? manager->template IsRegionModifiedDirect<Type::CPU>(
                              offset, size)
                        : manager->template IsRegionModified<Type::CPU>(
                              offset, size);
                return cpu_modified ||
                       manager->IsRegionSnapshotStale(offset, size);
            });
    }

    bool AreSnapshotRangesDirty(const auto& snapshot_write_ranges) noexcept {
        for (const auto& [range_addr, range_size] : snapshot_write_ranges) {
            if (IsRegionCpuModifiedOrSnapshotStale(range_addr, range_size)) {
                return true;
            }
        }
        return false;
    }

    bool AreSnapshotRangesGpuDirty(const auto& snapshot_write_ranges) noexcept {
        for (const auto& [range_addr, range_size] : snapshot_write_ranges) {
            if (IsRegionGpuModified(range_addr, range_size)) {
                return true;
            }
        }
        return false;
    }

    void MarkSnapshotRangesStale(const auto& snapshot_write_ranges) noexcept {
        const u64 ownership_stamp =
            NextSnapshotOwnershipStamp(SnapshotOwnership::Host);
        for (const auto& [range_addr, range_size] : snapshot_write_ranges) {
            IteratePages<false>(
                range_addr, range_size,
                [ownership_stamp](RegionManager* manager, u64 offset, size_t size) {
                    std::scoped_lock lk{manager->lock};
                    manager->MarkSnapshotStale(
                        manager->GetCpuAddr() + offset, size, ownership_stamp);
                });
        }
    }

    void ClearSnapshotRangesStale(const auto& snapshot_ranges) noexcept {
        for (const auto& [range_addr, range_size] : snapshot_ranges) {
            IteratePages<false>(
                range_addr, range_size,
                [](RegionManager* manager, u64 offset, size_t size) {
                    std::scoped_lock lk{manager->lock};
                    manager->ClearSnapshotStale(
                        manager->GetCpuAddr() + offset, size);
                });
        }
    }

    void MarkRegionAsCpuModified(VAddr dirty_cpu_addr, u64 query_size) {
        const u64 ownership_stamp =
            NextSnapshotOwnershipStamp(SnapshotOwnership::Host);
        IteratePages<false>(dirty_cpu_addr, query_size,
                            [ownership_stamp](RegionManager* manager, u64 offset,
                                              size_t size) {
                                std::scoped_lock lk{manager->lock};
                                manager->template ChangeRegionState<Type::CPU, true>(
                                    manager->GetCpuAddr() + offset, size,
                                    ownership_stamp);
                            });
    }

    void UnmarkRegionAsGpuModified(VAddr dirty_cpu_addr, u64 query_size) noexcept {
        IteratePages<false>(dirty_cpu_addr, query_size,
                            [](RegionManager* manager, u64 offset, size_t size) {
                                std::scoped_lock lk{manager->lock};
                                manager->template ChangeRegionState<Type::GPU, false>(
                                    manager->GetCpuAddr() + offset, size);
                            });
        tracker->UpdateGpuDirtyPages(dirty_cpu_addr, query_size, false);
    }

    void MarkRegionAsGpuModified(VAddr dirty_cpu_addr, u64 query_size) noexcept {
        const u64 ownership_stamp =
            NextSnapshotOwnershipStamp(SnapshotOwnership::Gpu);
        tracker->UpdateGpuDirtyPages(dirty_cpu_addr, query_size, true);
        IteratePages<false>(dirty_cpu_addr, query_size,
                            [ownership_stamp](RegionManager* manager, u64 offset,
                                              size_t size) {
                                std::scoped_lock lk{manager->lock};
                                manager->template ChangeRegionState<Type::GPU, true>(
                                    manager->GetCpuAddr() + offset, size,
                                    ownership_stamp);
                            });
    }

    [[nodiscard]] CpuOwnedWritePublishResult
    TryPublishCpuOwnedWriteIfGpuClean(VAddr dirty_cpu_addr, u64 query_size) {
        if (query_size == 0 ||
            dirty_cpu_addr > std::numeric_limits<VAddr>::max() - query_size) {
            return CpuOwnedWritePublishResult::MissingManager;
        }

        struct Slice {
            RegionManager* manager;
            u64 offset;
            size_t size;
        };
        boost::container::small_vector<Slice, 2> slices;
        boost::container::small_vector<RegionManager*, 2> managers;
        size_t remaining_size = query_size;
        size_t page_index = dirty_cpu_addr >> TRACKER_HIGHER_PAGE_BITS;
        u64 page_offset = dirty_cpu_addr & TRACKER_HIGHER_PAGE_MASK;
        while (remaining_size != 0) {
            if (page_index >= NUM_HIGH_PAGES) {
                return CpuOwnedWritePublishResult::MissingManager;
            }
            RegionManager* const manager = published_top_tier[page_index].load(
                std::memory_order_acquire);
            if (manager == nullptr) {
                return CpuOwnedWritePublishResult::MissingManager;
            }
            const size_t slice_size = std::min<size_t>(
                TRACKER_HIGHER_PAGE_SIZE - page_offset, remaining_size);
            slices.push_back({manager, page_offset, slice_size});
            managers.push_back(manager);
            ++page_index;
            page_offset = 0;
            remaining_size -= slice_size;
        }

        std::ranges::sort(managers, {}, &RegionManager::GetCpuAddr);
        managers.erase(std::ranges::unique(managers).begin(), managers.end());
        size_t locked_count = 0;
        SCOPE_EXIT {
            while (locked_count != 0) {
                managers[--locked_count]->lock.unlock();
            }
        };
        for (RegionManager* const manager : managers) {
            if (!manager->lock.try_lock()) {
                return CpuOwnedWritePublishResult::Busy;
            }
            ++locked_count;
        }

        for (const Slice& slice : slices) {
            if (slice.manager->template IsRegionModified<Type::GPU>(
                    slice.offset, slice.size)) {
                return CpuOwnedWritePublishResult::GpuDirty;
            }
        }

        const u64 ownership_stamp =
            NextSnapshotOwnershipStamp(SnapshotOwnership::Host);
        for (const Slice& slice : slices) {
            const VAddr address = slice.manager->GetCpuAddr() + slice.offset;
            slice.manager->MarkSnapshotStale(address, slice.size,
                                             ownership_stamp);
            slice.manager->template ChangeRegionState<Type::CPU, true>(
                address, slice.size, ownership_stamp);
        }
        return CpuOwnedWritePublishResult::Complete;
    }

    // L20d: like InvalidateRegion for the readbacks-disabled case, but it never
    // blocks on a manager lock: a guest thread may be an active bulk writer
    // that GpuComm is quiescing while holding these locks (deadlock otherwise).
    // Returns false when a lock was busy; managers already handled stay dirty
    // (idempotent), and the caller must fall back to the synchronous path.
    bool TryInvalidateRegionInline(VAddr cpu_addr, u64 size) noexcept {
        const u64 ownership_stamp =
            NextSnapshotOwnershipStamp(SnapshotOwnership::Host);
        bool ok = true;
        IteratePages<false>(
            cpu_addr, size,
            [&ok, ownership_stamp](RegionManager* manager, u64 offset, size_t range) {
                if (!ok) {
                    return;
                }
                if (!manager->lock.try_lock()) {
                    ok = false;
                    return;
                }
                manager->template ChangeRegionState<Type::CPU, true>(
                    manager->GetCpuAddr() + offset, range, ownership_stamp);
                manager->lock.unlock();
            });
        return ok;
    }

    void InvalidateRegion(VAddr cpu_addr, u64 size, auto&& on_flush) noexcept {
        const u64 ownership_stamp =
            NextSnapshotOwnershipStamp(SnapshotOwnership::Host);
        // L16c: only small publications (constant/vertex ring writes) may become
        // sticky; bulk streaming writes must keep the fault protocol.
        // L21: a page watched by the texture cache must keep faulting (images
        // are invalidated by the fault protocol, not by buffer hashes).
        const bool hot_candidate = HotPageStickyEnabled() && size <= HotStickyMaxFaultBytes &&
                                   !(HashTrackedEnabled() &&
                                     tracker->AnyTextureWatchedInRange(cpu_addr, size));
        IteratePages<false>(
            cpu_addr, size, [&on_flush, ownership_stamp, hot_candidate, this](
                                RegionManager* manager, u64 offset, size_t size) {
                const bool should_flush = [&] {
                    std::scoped_lock lk{manager->lock};
                    if (Config::getReadbacksMode() != Config::GpuReadbacksMode::Disabled &&
                        manager->template IsRegionModified<Type::GPU>(offset, size)) {
                        return true;
                    }
                    manager->template ChangeRegionState<Type::CPU, true>(
                        manager->GetCpuAddr() + offset, size,
                        ownership_stamp);
                    if (hot_candidate) {
                        const u64 promoted = manager->NoteCpuFaultDirty(offset, size);
                        hot_sticky_promotions += promoted;
                        if (promoted != 0) {
                            NoteHotStickyPromotion();
                        }
                    } else {
                        RegionManager::NoteFaultPagesNotCandidate(
                            Common::DivCeil<u64>(size, TRACKER_BYTES_PER_PAGE));
                    }
                    return false;
                }();
                if (should_flush) {
                    on_flush();
                }
            });
    }

    // L16d: hint from the bind path; regions without a manager are skipped
    // (they cannot be sticky anyway). No lock: word-atomic OR on a hint bit.
    void MarkHotEligible(VAddr addr, u64 size) noexcept {
        IteratePages<false>(addr, size, [](RegionManager* manager, u64 offset, size_t range) {
            manager->MarkHotEligible(offset, range);
        });
    }

    // L23: for a range with at least one sticky page, install the snapshot
    // write watch only on its non-sticky runs (appended to `out`). Returns
    // false (with the runs it added already untracked) when the range has no
    // sticky page or when any run could not be tracked; the caller then falls
    // back to the whole-range track.
    bool TrackNonStickyRuns(VAddr addr, u64 size, auto& out) noexcept {
        const size_t base = out.size();
        bool any_sticky = false;
        bool ok = true;
        IteratePages<false>(addr, size, [&](RegionManager* manager, u64 offset, size_t range) {
            if (!ok) {
                return;
            }
            manager->ForEachStickyPartition(
                offset, range, [&](const u64 run_offset, const u64 run_size, const bool sticky) {
                    if (!ok) {
                        return;
                    }
                    if (sticky) {
                        any_sticky = true;
                        return;
                    }
                    const VAddr run_addr = manager->GetCpuAddr() + run_offset;
                    if (tracker->TryTrackDescriptorSnapshotWrite(run_addr, run_size) !=
                        DescriptorSnapshotTrackResult::Tracked) {
                        ok = false;
                        return;
                    }
                    out.emplace_back(run_addr, run_size);
                });
        });
        if (ok && any_sticky) {
            return true;
        }
        while (out.size() > base) {
            const auto [run_addr, run_size] = out.back();
            out.pop_back();
            (void)tracker->UntrackDescriptorSnapshotWrite(run_addr, run_size);
        }
        return false;
    }
    bool UntrackSubranges(auto& subranges) noexcept {
        bool clean = true;
        for (const auto& [run_addr, run_size] : subranges) {
            clean = tracker->UntrackDescriptorSnapshotWrite(run_addr, run_size) && clean;
        }
        subranges.clear();
        return clean;
    }
    // L21 helpers -----------------------------------------------------------
    bool VerifyHashTrackedRange(VAddr addr, u64 size) noexcept {
        bool clean = true;
        IteratePages<false>(addr, size, [&clean](RegionManager* manager, u64 offset, size_t range) {
            clean = manager->VerifyHashTracked(offset, range) && clean;
        });
        return clean;
    }
    void ScanHashTrackedPages(auto&& on_changed) noexcept {
        for (RegionManager* manager : RegionManager::HashRegistrySnapshot()) {
            manager->ScanHashTracked(on_changed);
        }
    }
    bool AnyHotStickyInRange(VAddr addr, u64 size) noexcept {
        bool any = false;
        IteratePages<false>(addr, size, [&any](RegionManager* manager, u64 offset, size_t range) {
            if (!any && manager->AnyHotStickyInRange(offset, range)) {
                any = true;
            }
        });
        return any;
    }
    void SetZeroCopyRange(VAddr addr, u64 size, bool enable) noexcept {
        IteratePages<false>(addr, size, [enable](RegionManager* manager, u64 offset, size_t range) {
            std::scoped_lock lk{manager->lock};
            manager->SetZeroCopyRange(offset, range, enable);
        });
    }
    void DropHashTrackedRange(VAddr addr, u64 size) noexcept {
        IteratePages<false>(addr, size, [](RegionManager* manager, u64 offset, size_t range) {
            std::scoped_lock lk{manager->lock};
            manager->DropHotStickyRange(offset, range);
        });
    }
    static bool HotPageNoTrackEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            HashTrackedEnabled() ||
            (HotPageStickyEnabled() &&
             ::access("/data/data/app.lsx4.android/files/lsx4-home/"
                      "run-enable-hot-page-no-track-ab",
                      F_OK) == 0);
        return enabled;
#else
        return false;
#endif
    }

    // L18: a range whose pages are all sticky is permanently writable and
    // re-uploaded on every bind; the descriptor-snapshot write watch (two
    // mprotect calls per upload) buys nothing there.
    bool RangeFullyHotSticky(VAddr addr, u64 size) noexcept {
        if (NoDescriptorTrackAllEnabled()) {
            return true;
        }
        return HotPageNoTrackEnabled() && RangeHotSticky(addr, size);
    }

    // L19: the descriptor-snapshot write watch (mprotect RO before the copy,
    // RW after) only detects a guest write racing the upload copy, which is a
    // race on real hardware as well. Skipping it removes one mprotect pair
    // (and the TLB shootdowns) per upload.
    static bool NoDescriptorTrackAllEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            ::access("/data/data/app.lsx4.android/files/lsx4-home/"
                     "run-enable-no-descriptor-track-all-ab",
                     F_OK) == 0;
        return enabled;
#else
        return false;
#endif
    }

    // Every page of [addr, addr+size) is sticky (no marker gate beyond L16).
    bool RangeHotSticky(VAddr addr, u64 size) noexcept {
        if (!HotPageStickyEnabled() || size == 0) {
            return false;
        }
        u64 covered = 0;
        bool sticky = true;
        IteratePages<false>(addr, size, [&](RegionManager* manager, u64 offset, size_t range) {
            covered += range;
            sticky = sticky && manager->IsHotStickyRange(offset, range);
        });
        return sticky && covered == size;
    }

    // L29b: plan-time capture of the sticky pages of a readback destination and
    // the landing split (see RegionManager::ForEachDownloadLandingRun). A range
    // without full manager coverage is written whole, exactly as before.
    using LandingHashes = boost::container::small_vector<std::pair<VAddr, u64>, 8>;
    void CaptureLandingHashes(VAddr addr, u64 size, LandingHashes& out) noexcept {
        if (!HashTrackedEnabled() || size == 0) {
            return;
        }
        IteratePages<false>(addr, size, [&](RegionManager* manager, u64 offset, size_t range) {
            manager->CaptureHashTrackedPages(offset, range, [&](VAddr page_addr, u64 hash) {
                out.emplace_back(page_addr, hash);
            });
        });
    }
    template <typename Func>
    void ForEachDownloadLandingRun(VAddr addr, u64 size, const LandingHashes& captured,
                                   Func&& func) noexcept {
        if (!HashTrackedEnabled() || captured.empty() || size == 0) {
            func(addr, size);
            return;
        }
        boost::container::small_vector<std::pair<VAddr, u64>, 8> runs;
        u64 covered = 0;
        IteratePages<false>(addr, size, [&](RegionManager* manager, u64 offset, size_t range) {
            covered += range;
            manager->ForEachDownloadLandingRun(
                offset, range, captured, [&](u64 run_offset, u64 run_size) {
                    runs.emplace_back(manager->GetCpuAddr() + run_offset, run_size);
                });
        });
        if (covered != size) {
            func(addr, size);
            return;
        }
        for (const auto& [run_addr, run_size] : runs) {
            func(run_addr, run_size);
        }
    }

    // L21: hash-tracked hot pages (implies the sticky promotion machinery and
    // the descriptor-snapshot track skip for sticky ranges).
    static bool HashTrackedEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled = [] {
            const bool global_ab =
                ::access("/data/data/app.lsx4.android/files/lsx4-home/"
                         "run-enable-hash-tracked-pages-ab",
                         F_OK) == 0;
            // L25: production enablement is title-scoped (final enablement
            // per the regression contract), the global marker stays for A/B.
            const bool title_scoped = Common::TitleScopedOptimizationMarkerEnabled(
                "run-enable-hash-tracked-pages");
            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                "[EXECUTOR_HASH_TRACKED] enabled=%u global=%u titleScoped=%u",
                                (global_ab || title_scoped) ? 1u : 0u, global_ab ? 1u : 0u,
                                title_scoped ? 1u : 0u);
            return global_ab || title_scoped;
        }();
        return enabled;
#else
        return false;
#endif
    }
    static bool HotPageStickyEnabled() noexcept {
#ifdef __ANDROID__
        static const bool enabled =
            HashTrackedEnabled() ||
            ::access("/data/data/app.lsx4.android/files/lsx4-home/"
                     "run-enable-hot-page-sticky-ab",
                     F_OK) == 0;
        return enabled;
#else
        return false;
#endif
    }
    u64 hot_sticky_promotions{};
    static constexpr u64 HotStickyMaxFaultBytes = 4 * TRACKER_BYTES_PER_PAGE;
    void NoteHotStickyPromotion() noexcept {
#ifdef __ANDROID__
        static std::atomic<u64> logged{0};
        const u64 n = hot_sticky_promotions;
        if (n == 1 || n == 64 || n == 512 || (n % 4096) == 0) {
            if (logged.fetch_add(1, std::memory_order_relaxed) < 64) {
                __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                    "[EXECUTOR_HOT_STICKY] promotions=%llu resident=%llu dropped=%llu "
                                    "faultNotEligible=%llu faultSticky=%llu faultHeating=%llu "
                                    "faultPromoted=%llu faultNotCandidate=%llu",
                                    static_cast<unsigned long long>(n),
                                    static_cast<unsigned long long>(
                                        RegionManager::HotStickyResidentPages()),
                                    static_cast<unsigned long long>(
                                        RegionManager::HotStickyDroppedPages()),
                                    static_cast<unsigned long long>(
                                        RegionManager::FaultPagesNotEligible()),
                                    static_cast<unsigned long long>(
                                        RegionManager::FaultPagesSticky()),
                                    static_cast<unsigned long long>(
                                        RegionManager::FaultPagesHeating()),
                                    static_cast<unsigned long long>(
                                        RegionManager::FaultPagesPromoted()),
                                    static_cast<unsigned long long>(
                                        RegionManager::FaultPagesNotCandidate()));
            }
        }
#endif
    }

    SnapshotTransactionResult MeasureUploadRanges(
        VAddr query_cpu_range, u64 query_size,
        const auto& snapshot_alias_ranges, auto&& func) {
        struct Slice {
            RegionManager* manager;
            u64 offset;
            size_t size;
        };
        boost::container::small_vector<Slice, 4> slices;
        boost::container::small_vector<Slice, 8> snapshot_slices;
        boost::container::small_vector<RegionManager*, 8> locked_managers;
        IteratePages<true>(
            query_cpu_range, query_size,
            [&slices, &locked_managers](RegionManager* manager, u64 offset,
                                        size_t size) {
                slices.push_back({manager, offset, size});
                locked_managers.push_back(manager);
            });
        for (const auto& [range_addr, range_size] : snapshot_alias_ranges) {
            IteratePages<true>(
                range_addr, range_size,
                [&snapshot_slices, &locked_managers](RegionManager* manager,
                                                     u64 offset, size_t size) {
                    snapshot_slices.push_back({manager, offset, size});
                    locked_managers.push_back(manager);
                });
        }
        std::ranges::sort(locked_managers, {}, &RegionManager::GetCpuAddr);
        const auto unique_end = std::ranges::unique(locked_managers).begin();
        locked_managers.erase(unique_end, locked_managers.end());
        for (RegionManager* manager : locked_managers) {
            manager->lock.lock();
        }
        SCOPE_EXIT {
            for (auto it = locked_managers.rbegin(); it != locked_managers.rend(); ++it) {
                (*it)->lock.unlock();
            }
        };

        const auto gpu_dirty = [](const Slice& slice) {
            return slice.manager->template IsRegionModified<Type::GPU>(
                slice.offset, slice.size);
        };
        const auto upload_overlaps_gpu = [](const Slice& slice) {
            return slice.manager->HasGpuDirtyUploadOverlap(slice.offset,
                                                            slice.size);
        };
        const bool gpu_conflict =
            std::ranges::any_of(slices, upload_overlaps_gpu) ||
            std::ranges::any_of(snapshot_slices, gpu_dirty);
        if (gpu_conflict) {
            return SnapshotTransactionResult::GpuDirty;
        }

        const auto snapshot_dirty = [](const Slice& slice) {
            return slice.manager->template IsRegionModified<Type::CPU>(
                       slice.offset, slice.size) ||
                   slice.manager->IsRegionSnapshotStale(slice.offset, slice.size);
        };
        const bool alias_source_dirty =
            std::ranges::any_of(snapshot_slices, snapshot_dirty);
        if (alias_source_dirty && std::ranges::any_of(slices, gpu_dirty)) {
            return SnapshotTransactionResult::GpuDirty;
        }

        bool has_upload_range = false;
        for (const Slice& slice : slices) {
            // A dirty physical sibling makes the complete primary range stale
            // in ForEachUploadRange. Include that prospective state in this
            // read-only plan without publishing an ownership stamp or changing
            // page protection.
            slice.manager->ForEachUploadRangeReadOnly(
                slice.manager->GetCpuAddr() + slice.offset, slice.size,
                alias_source_dirty,
                [&](const u64 upload_addr, const u64 upload_size) {
                    has_upload_range = true;
                    func(upload_addr, upload_size);
                });
        }
        return has_upload_range ? SnapshotTransactionResult::Complete
                                : SnapshotTransactionResult::NoUpload;
    }

    SnapshotTransactionResult ForEachUploadRange(
        VAddr query_cpu_range, u64 query_size, bool is_written,
        bool stable_read_only_candidate, u64* stable_promotions,
        const auto& snapshot_write_ranges, const auto& snapshot_alias_ranges,
        auto&& func, auto&& on_upload, bool canonical_alias_free = false) {
        RecordDescriptorProtectionCohortTransaction(
            static_cast<u64>(snapshot_write_ranges.size()));
        // L30: a GPU-written bind never operates on sticky pages. They are
        // hard-dropped first (pending CPU changes become cpu bits, pages are
        // write-protected), so the transaction below runs the ordinary fault
        // protocol: descriptor-snapshot Track, upload, ownership transfer.
        if (is_written && RegionManager::HashMode()) {
            const u64 before = RegionManager::HotStickyDroppedPages();
            DropHashTrackedRange(query_cpu_range, query_size);
            for (const auto& [range_addr, range_size] : snapshot_write_ranges) {
                DropHashTrackedRange(range_addr, range_size);
            }
            const u64 dropped = RegionManager::HotStickyDroppedPages() - before;
            if (dropped != 0) {
                RegionManager::NoteWrittenDrops(dropped);
            }
        }
        struct Slice {
            RegionManager* manager;
            u64 offset;
            size_t size;
        };
        boost::container::small_vector<Slice, 4> slices;
        boost::container::small_vector<Slice, 8> snapshot_slices;
        boost::container::small_vector<RegionManager*, 8> locked_managers;
        IteratePages<true>(
            query_cpu_range, query_size,
            [&slices, &locked_managers](RegionManager* manager, u64 offset, size_t size) {
                slices.push_back({manager, offset, size});
                locked_managers.push_back(manager);
            });
        for (const auto& [range_addr, range_size] : snapshot_alias_ranges) {
            IteratePages<true>(
                range_addr, range_size,
                [&snapshot_slices, &locked_managers](RegionManager* manager,
                                                     u64 offset, size_t size) {
                    snapshot_slices.push_back({manager, offset, size});
                    locked_managers.push_back(manager);
                });
        }
        std::ranges::sort(locked_managers, {}, &RegionManager::GetCpuAddr);
        const auto unique_end = std::ranges::unique(locked_managers).begin();
        locked_managers.erase(unique_end, locked_managers.end());
        for (RegionManager* manager : locked_managers) {
            manager->lock.lock();
        }
        size_t tracked_range_count = 0;
        u64 skipped_track_mask = 0;
        boost::container::small_vector<std::pair<VAddr, u64>, 16> tracked_subranges;
        // Preserve the existing small/alias/hash/writable contracts. For a large
        // canonical read-only buffer, a racing CPU store must invalidate its
        // actual pages, not every clean page in a multi-gigabyte descriptor.
        const bool exact_snapshot_retry = canonical_alias_free && !is_written &&
            query_size >= 256ULL * 1024 * 1024 &&
            snapshot_alias_ranges.empty() && !RegionManager::HashMode();
        boost::container::small_vector<std::pair<VAddr, u64>, 16> sparse_write_ranges;
        std::span<const std::pair<VAddr, u64>> watched_ranges{
            snapshot_write_ranges.data(), snapshot_write_ranges.size()};
        bool sparse_snapshot = false;
        std::vector<std::pair<VAddr, u64>> snapshot_conflicts;
        const auto finish_descriptor_snapshot = [&] {
            bool clean = true;
            while (tracked_range_count != 0) {
                const size_t tracked_index = --tracked_range_count;
                const auto& [range_addr, range_size] =
                    watched_ranges[tracked_index];
                if (tracked_index < 64 && (skipped_track_mask & (u64{1} << tracked_index)) != 0) {
                    // L21: no RO window was installed for a hash-tracked range;
                    // a content change since the evaluation means the copy
                    // may be torn -> unclean (caller retries the upload).
                    if (RegionManager::HashMode()) {
                        clean = VerifyHashTrackedRange(range_addr, range_size) && clean;
                    }
                    continue;
                }
                clean = tracker->UntrackDescriptorSnapshotWrite(
                            range_addr, range_size,
                            exact_snapshot_retry ? &snapshot_conflicts : nullptr) &&
                        clean;
            }
            clean = UntrackSubranges(tracked_subranges) && clean;
            return clean;
        };
        SCOPE_EXIT {
            (void)finish_descriptor_snapshot();
            for (auto it = locked_managers.rbegin(); it != locked_managers.rend(); ++it) {
                (*it)->lock.unlock();
            }
        };

        const auto mark_exact_snapshot_retry = [&](const u64 host_stamp) {
            if (!exact_snapshot_retry || snapshot_conflicts.empty() ||
                query_size > std::numeric_limits<VAddr>::max() - query_cpu_range) {
                return false;
            }
            const VAddr query_end = query_cpu_range + query_size;
            // Validate all evidence before publishing any partial ownership.
            // An unexpected sibling/overflow uses the conservative old path.
            for (const auto& [address, bytes] : snapshot_conflicts) {
                if (bytes == 0 || bytes > std::numeric_limits<VAddr>::max() - address ||
                    address >= query_end || address + bytes <= query_cpu_range) {
                    return false;
                }
            }
            for (const auto& [address, bytes] : snapshot_conflicts) {
                for (const Slice& slice : slices) {
                    const VAddr slice_begin = slice.manager->GetCpuAddr() + slice.offset;
                    const VAddr lo = std::max(address, slice_begin);
                    const VAddr hi = std::min(address + bytes, slice_begin + slice.size);
                    if (lo >= hi) {
                        continue;
                    }
                    slice.manager->MarkSnapshotStale(lo, hi - lo, host_stamp);
                    slice.manager->template ChangeRegionState<Type::CPU, true>(
                        lo, hi - lo, host_stamp);
                }
            }
            // The original copied spans remain snapshot-stale until a successful
            // transaction; only newly conflicting pages are added here. No GPU
            // ownership or copy is published by this retry path.
            return true;
        };

        const u64 gpu_ownership_stamp =
            is_written
                ? NextSnapshotOwnershipStamp(SnapshotOwnership::Gpu)
                : 0;
        const auto publish_gpu_ownership = [&] {
            if (!is_written) {
                return;
            }
            tracker->UpdateGpuDirtyPages(query_cpu_range, query_size, true);
            for (const Slice& slice : slices) {
                slice.manager->template ChangeRegionState<Type::CPU, false>(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size);
                slice.manager->ClearSnapshotStale(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size);
                slice.manager->template ChangeRegionState<Type::GPU, true>(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size,
                    gpu_ownership_stamp);
            }
        };

        const auto gpu_dirty = [](const Slice& slice) {
            return slice.manager->template IsRegionModified<Type::GPU>(
                slice.offset, slice.size);
        };
        const auto upload_overlaps_gpu = [](const Slice& slice) {
            return slice.manager->HasGpuDirtyUploadOverlap(slice.offset,
                                                            slice.size);
        };
        const bool gpu_conflict =
            std::ranges::any_of(slices, upload_overlaps_gpu) ||
            std::ranges::any_of(snapshot_slices, gpu_dirty);
        const bool stable_read_only = stable_read_only_candidate && !is_written &&
                                      snapshot_alias_ranges.empty() && !gpu_conflict;
        if (!stable_read_only) {
            for (const Slice& slice : slices) {
                slice.manager->DemoteReadOnlyStreaming(slice.offset, slice.size);
            }
        }
        if (gpu_conflict) {
            return SnapshotTransactionResult::GpuDirty;
        }

#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)
        static const bool sparse_snapshot_requested =
            Common::TitleScopedOptimizationMarkerEnabled(
                "run-diagnostic-sparse-snapshot-watch");
        if (sparse_snapshot_requested && exact_snapshot_retry &&
            !stable_read_only_candidate && !snapshot_write_ranges.empty()) {
            // The mapping guard at the caller pins the alias-free topology;
            // all region locks above stay held through planning, tracking,
            // copying and commit. Only CPU-dirty/stale pages are read by this
            // transaction. Clean pages retain their ordinary CPU-write
            // invalidation/protection, and are neither copied nor cleared.
            // Never use the earlier, unlocked staging-reservation measurement
            // as a protection plan: a writer may have changed it meanwhile.
            bool covered = true;
            for (const Slice& slice : slices) {
                slice.manager->ForEachUploadRangeReadOnly(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size, false,
                    [&](const VAddr address, const u64 bytes) {
                        const bool contained = bytes != 0 &&
                            bytes <= std::numeric_limits<VAddr>::max() - address &&
                            std::ranges::any_of(snapshot_write_ranges,
                                [&](const auto& range) {
                                    return range.first <= address &&
                                        address - range.first <= range.second &&
                                        bytes <= range.second - (address - range.first);
                                });
                        covered = covered && contained;
                        sparse_write_ranges.emplace_back(address, bytes);
                    });
            }
            if (covered) {
                watched_ranges = {sparse_write_ranges.data(), sparse_write_ranges.size()};
                sparse_snapshot = true;
                u64 watched_bytes = 0;
                for (const auto& range : watched_ranges) {
                    watched_bytes += range.second;
                }
                static std::atomic<bool> first_sparse_hit{false};
                if (watched_bytes != 0 && watched_bytes < query_size &&
                    !first_sparse_hit.exchange(true, std::memory_order_relaxed)) {
                    __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                        "[EXECUTOR_SPARSE_SNAPSHOT_WATCH] query=%llu watched=%llu "
                        "ranges=%zu regionLocks=1 aliasFree=1 readOnly=1",
                        static_cast<unsigned long long>(query_size),
                        static_cast<unsigned long long>(watched_bytes), watched_ranges.size());
                }
            }
        }
#endif
        for (const auto& [range_addr, range_size] : watched_ranges) {
            if (!is_written && tracked_range_count < 64 &&
                RangeFullyHotSticky(range_addr, range_size)) {
                skipped_track_mask |= u64{1} << tracked_range_count;
                ++tracked_range_count;
                continue;
            }
            // L23: partially sticky range -> watch only its non-sticky runs;
            // the sticky pages are hash-verified like a fully sticky range.
            if (!is_written && RegionManager::HashMode() && tracked_range_count < 64 &&
                TrackNonStickyRuns(range_addr, range_size, tracked_subranges)) {
                skipped_track_mask |= u64{1} << tracked_range_count;
                ++tracked_range_count;
                continue;
            }
            const auto track_result = tracker->TryTrackDescriptorSnapshotWrite(
                range_addr, range_size);
            if (track_result == DescriptorSnapshotTrackResult::Tracked) {
                ++tracked_range_count;
                continue;
            }
            (void)UntrackSubranges(tracked_subranges);
            while (tracked_range_count != 0) {
                const size_t tracked_index = --tracked_range_count;
                if (tracked_index < 64 && (skipped_track_mask & (u64{1} << tracked_index)) != 0) {
                    continue;
                }
                const auto& [tracked_addr, tracked_size] =
                    watched_ranges[tracked_index];
                (void)tracker->UntrackDescriptorSnapshotWrite(
                    tracked_addr, tracked_size);
            }
            return SnapshotTrackFailureResult(track_result);
        }
        const auto snapshot_dirty = [](const Slice& slice) {
            return slice.manager->template IsRegionModified<Type::CPU>(
                       slice.offset, slice.size) ||
                   slice.manager->IsRegionSnapshotStale(slice.offset, slice.size);
        };
        const bool alias_source_dirty =
            std::ranges::any_of(snapshot_slices, snapshot_dirty);
        // A dirty sibling alias makes the primary Vulkan copy stale, but it
        // does not make every page of a large primary buffer host-owned.  If
        // the primary still contains GPU-newer pages, resolve/publish those
        // exact pages first.  Only after that is it safe to upload the shared
        // backing range without overwriting unrelated GPU results.
        if (alias_source_dirty && std::ranges::any_of(slices, gpu_dirty)) {
            return SnapshotTransactionResult::GpuDirty;
        }
        const u64 alias_source_stamp =
            alias_source_dirty
                ? NextSnapshotOwnershipStamp(SnapshotOwnership::Host)
                : 0;
        for (const Slice& slice : snapshot_slices) {
            slice.manager->template ForEachModifiedRange<Type::CPU, true>(
                slice.manager->GetCpuAddr() + slice.offset, slice.size,
                [manager = slice.manager,
                 alias_source_stamp](const VAddr dirty_addr,
                                     const u64 dirty_size) {
                    manager->MarkSnapshotStale(dirty_addr, dirty_size);
                    manager->SetSnapshotOwnershipStamp(
                        dirty_addr, dirty_size, alias_source_stamp);
                });
        }
        if (alias_source_dirty) {
            for (const Slice& slice : slices) {
                slice.manager->MarkSnapshotStale(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size,
                    alias_source_stamp);
            }
        }
        bool has_upload_range = false;
        boost::container::small_vector<RegionBits, 4> stable_upload_masks;
        stable_upload_masks.reserve(slices.size());
        for (const Slice& slice : slices) {
            stable_upload_masks.emplace_back(
                stable_read_only
                    ? slice.manager->CaptureCpuUploadMask(slice.offset, slice.size)
                    : RegionBits{});
            slice.manager->ForEachUploadRange(
                slice.manager->GetCpuAddr() + slice.offset, slice.size,
                [&](const u64 upload_addr, const u64 upload_size) {
                    has_upload_range = true;
                    func(upload_addr, upload_size);
                });
        }
        if (!has_upload_range) {
            if (!finish_descriptor_snapshot()) {
                const u64 interrupted_host_stamp =
                    NextSnapshotOwnershipStamp(SnapshotOwnership::Host);
                if (mark_exact_snapshot_retry(interrupted_host_stamp)) {
                    return SnapshotTransactionResult::Busy;
                }
                for (const Slice& slice : slices) {
                    slice.manager->MarkSnapshotStale(
                        slice.manager->GetCpuAddr() + slice.offset, slice.size,
                        interrupted_host_stamp);
                    slice.manager->template ChangeRegionState<Type::CPU, true>(
                        slice.manager->GetCpuAddr() + slice.offset, slice.size,
                        interrupted_host_stamp);
                }
                for (const Slice& slice : snapshot_slices) {
                    slice.manager->MarkSnapshotStale(
                        slice.manager->GetCpuAddr() + slice.offset, slice.size,
                        interrupted_host_stamp);
                }
                return SnapshotTransactionResult::Busy;
            }
            publish_gpu_ownership();
            return SnapshotTransactionResult::NoUpload;
        }
        const bool upload_succeeded = on_upload();
        // Direct-VA fallback reads must finish before GPU read protection is
        // installed; otherwise the same thread faults while holding the region
        // lock.  Still publish ownership before unlock on every normal path.
        if (!upload_succeeded) {
            return finish_descriptor_snapshot()
                       ? SnapshotTransactionResult::CopyFailed
                       : SnapshotTransactionResult::Busy;
        }
        if (!finish_descriptor_snapshot()) {
            const u64 interrupted_host_stamp =
                NextSnapshotOwnershipStamp(SnapshotOwnership::Host);
            if (mark_exact_snapshot_retry(interrupted_host_stamp)) {
                return SnapshotTransactionResult::Busy;
            }
            for (const Slice& slice : slices) {
                slice.manager->MarkSnapshotStale(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size,
                    interrupted_host_stamp);
                slice.manager->template ChangeRegionState<Type::CPU, true>(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size,
                    interrupted_host_stamp);
            }
            for (const Slice& slice : snapshot_slices) {
                slice.manager->MarkSnapshotStale(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size,
                    interrupted_host_stamp);
            }
            return SnapshotTransactionResult::Busy;
        }
        if (stable_read_only) {
            u64 promotions = 0;
            for (size_t index = 0; index < slices.size(); ++index) {
                const Slice& slice = slices[index];
                promotions += slice.manager->CommitReadOnlyStreamingUpload(
                    slice.offset, slice.size, stable_upload_masks[index]);
            }
            if (stable_promotions != nullptr) {
                *stable_promotions += promotions;
            }
        }
        if (upload_succeeded) {
            const auto clear_committed_range = [&](const VAddr address, const u64 bytes) {
                for (const Slice& slice : slices) {
                    const VAddr slice_begin = slice.manager->GetCpuAddr() + slice.offset;
                    const VAddr lo = std::max(address, slice_begin);
                    const VAddr hi = std::min(address + bytes, slice_begin + slice.size);
                    if (lo < hi) {
                        slice.manager->ClearSnapshotStale(lo, hi - lo);
                    }
                }
            };
            if (sparse_snapshot) {
                for (const auto& [address, bytes] : watched_ranges) {
                    clear_committed_range(address, bytes);
                }
            } else {
                clear_committed_range(query_cpu_range, query_size);
            }
        }
        publish_gpu_ownership();
        return SnapshotTransactionResult::Complete;
    }

    template <typename SnapshotFunc>
    SnapshotTransactionResult WithCpuSnapshot(
        VAddr query_cpu_range, u64 query_size,
        const auto& snapshot_write_ranges, const auto& snapshot_alias_ranges,
        SnapshotFunc&& snapshot) {
        RecordDescriptorProtectionCohortTransaction(
            static_cast<u64>(snapshot_write_ranges.size()));
        struct Slice {
            RegionManager* manager;
            u64 offset;
            size_t size;
        };
        boost::container::small_vector<Slice, 4> slices;
        boost::container::small_vector<Slice, 8> snapshot_slices;
        boost::container::small_vector<RegionManager*, 8> locked_managers;
        IteratePages<true>(
            query_cpu_range, query_size,
            [&slices, &locked_managers](RegionManager* manager, u64 offset, size_t size) {
                slices.push_back({manager, offset, size});
                locked_managers.push_back(manager);
            });
        for (const auto& [range_addr, range_size] : snapshot_alias_ranges) {
            IteratePages<true>(
                range_addr, range_size,
                [&snapshot_slices, &locked_managers](RegionManager* manager,
                                                     u64 offset, size_t size) {
                    snapshot_slices.push_back({manager, offset, size});
                    locked_managers.push_back(manager);
                });
        }
        std::ranges::sort(locked_managers, {}, &RegionManager::GetCpuAddr);
        const auto unique_end = std::ranges::unique(locked_managers).begin();
        locked_managers.erase(unique_end, locked_managers.end());
        for (RegionManager* manager : locked_managers) {
            manager->lock.lock();
        }
        size_t tracked_range_count = 0;
        u64 skipped_track_mask = 0;
        boost::container::small_vector<std::pair<VAddr, u64>, 16> tracked_subranges;
        const auto finish_descriptor_snapshot = [&] {
            bool clean = true;
            while (tracked_range_count != 0) {
                const size_t tracked_index = --tracked_range_count;
                const auto& [range_addr, range_size] =
                    snapshot_write_ranges[tracked_index];
                if (tracked_index < 64 && (skipped_track_mask & (u64{1} << tracked_index)) != 0) {
                    // L21: no RO window was installed for a hash-tracked range;
                    // a content change since the evaluation means the copy
                    // may be torn -> unclean (caller retries the upload).
                    if (RegionManager::HashMode()) {
                        clean = VerifyHashTrackedRange(range_addr, range_size) && clean;
                    }
                    continue;
                }
                clean = tracker->UntrackDescriptorSnapshotWrite(
                            range_addr, range_size) &&
                        clean;
            }
            clean = UntrackSubranges(tracked_subranges) && clean;
            return clean;
        };
        SCOPE_EXIT {
            (void)finish_descriptor_snapshot();
            for (auto it = locked_managers.rbegin(); it != locked_managers.rend(); ++it) {
                (*it)->lock.unlock();
            }
        };

        for (const Slice& slice : slices) {
            if (slice.manager->template IsRegionModified<Type::GPU>(
                    slice.offset, slice.size)) {
                return SnapshotTransactionResult::GpuDirty;
            }
        }
        for (const Slice& slice : snapshot_slices) {
            if (slice.manager->template IsRegionModified<Type::GPU>(
                    slice.offset, slice.size)) {
                return SnapshotTransactionResult::GpuDirty;
            }
        }
        for (const auto& [range_addr, range_size] : snapshot_write_ranges) {
            if (tracked_range_count < 64 && RangeFullyHotSticky(range_addr, range_size)) {
                skipped_track_mask |= u64{1} << tracked_range_count;
                ++tracked_range_count;
                continue;
            }
            // L23: partially sticky range -> watch only its non-sticky runs;
            // the sticky pages are hash-verified like a fully sticky range.
            if (RegionManager::HashMode() && tracked_range_count < 64 &&
                TrackNonStickyRuns(range_addr, range_size, tracked_subranges)) {
                skipped_track_mask |= u64{1} << tracked_range_count;
                ++tracked_range_count;
                continue;
            }
            const auto track_result = tracker->TryTrackDescriptorSnapshotWrite(
                range_addr, range_size);
            if (track_result != DescriptorSnapshotTrackResult::Tracked) {
                (void)UntrackSubranges(tracked_subranges);
                while (tracked_range_count != 0) {
                    const size_t tracked_index = --tracked_range_count;
                    if (tracked_index < 64 && (skipped_track_mask & (u64{1} << tracked_index)) != 0) {
                        continue;
                    }
                    const auto& [tracked_addr, tracked_size] =
                        snapshot_write_ranges[tracked_index];
                    (void)tracker->UntrackDescriptorSnapshotWrite(
                        tracked_addr, tracked_size);
                }
                return SnapshotTrackFailureResult(track_result);
            }
            ++tracked_range_count;
        }
        const auto snapshot_dirty = [](const Slice& slice) {
            return slice.manager->template IsRegionModified<Type::CPU>(
                       slice.offset, slice.size) ||
                   slice.manager->IsRegionSnapshotStale(slice.offset, slice.size);
        };
        const bool alias_source_dirty =
            std::ranges::any_of(snapshot_slices, snapshot_dirty);
        const u64 alias_source_stamp =
            alias_source_dirty
                ? NextSnapshotOwnershipStamp(SnapshotOwnership::Host)
                : 0;
        for (const Slice& slice : snapshot_slices) {
            slice.manager->template ForEachModifiedRange<Type::CPU, true>(
                slice.manager->GetCpuAddr() + slice.offset, slice.size,
                [manager = slice.manager,
                 alias_source_stamp](const VAddr dirty_addr,
                                     const u64 dirty_size) {
                    manager->MarkSnapshotStale(dirty_addr, dirty_size);
                    manager->SetSnapshotOwnershipStamp(
                        dirty_addr, dirty_size, alias_source_stamp);
                });
        }
        if (alias_source_dirty) {
            for (const Slice& slice : slices) {
                slice.manager->MarkSnapshotStale(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size,
                    alias_source_stamp);
            }
        }
        const bool copy_succeeded = snapshot();
        if (!finish_descriptor_snapshot()) {
            const u64 interrupted_host_stamp =
                NextSnapshotOwnershipStamp(SnapshotOwnership::Host);
            for (const Slice& slice : slices) {
                slice.manager->MarkSnapshotStale(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size,
                    interrupted_host_stamp);
            }
            for (const Slice& slice : snapshot_slices) {
                slice.manager->MarkSnapshotStale(
                    slice.manager->GetCpuAddr() + slice.offset, slice.size,
                    interrupted_host_stamp);
            }
            return SnapshotTransactionResult::Busy;
        }
        return copy_succeeded ? SnapshotTransactionResult::Complete
                              : SnapshotTransactionResult::CopyFailed;
    }

    template <typename Func>
    [[nodiscard]] u64 ForEachSnapshotGpuConflictRange(
        VAddr query_cpu_range, u64 query_size, Func&& func) noexcept {
        u64 classified_bytes = 0;
        IteratePages<false>(
            query_cpu_range, query_size,
            [&func, &classified_bytes](RegionManager* manager, u64 offset,
                                       size_t size) {
                std::scoped_lock lk{manager->lock};
                classified_bytes += manager->ForEachSnapshotGpuConflictRange(
                    offset, size, func);
            });
        return classified_bytes;
    }

    template <bool clear>
    void ForEachDownloadRange(VAddr query_cpu_range, u64 query_size, auto&& func) {
        IteratePages<false>(query_cpu_range, query_size,
                            [&func](RegionManager* manager, u64 offset, size_t size) {
                                std::scoped_lock lk{manager->lock};
                                manager->template ForEachModifiedRange<Type::GPU, clear>(
                                    manager->GetCpuAddr() + offset, size, func);
                            });
    }

private:
    [[nodiscard]] u64 NextSnapshotOwnershipStamp(
        const SnapshotOwnership ownership) noexcept {
        const u64 epoch =
            snapshot_ownership_epoch.fetch_add(1, std::memory_order_relaxed);
        ASSERT(epoch < (u64{1} << 62));
        return MakeSnapshotOwnershipStamp(epoch, ownership);
    }

    template <bool create_region_on_fail, typename Func>
    bool IteratePages(VAddr cpu_address, size_t size, Func&& func) {
        RENDERER_TRACE;
        using FuncReturn = typename std::invoke_result<Func, RegionManager*, u64, size_t>::type;
        static constexpr bool BOOL_BREAK = std::is_same_v<FuncReturn, bool>;
        std::size_t remaining_size{size};
        std::size_t page_index{cpu_address >> TRACKER_HIGHER_PAGE_BITS};
        u64 page_offset{cpu_address & TRACKER_HIGHER_PAGE_MASK};
        while (remaining_size > 0) {
            const std::size_t copy_amount{
                std::min<std::size_t>(TRACKER_HIGHER_PAGE_SIZE - page_offset, remaining_size)};
            auto* manager{top_tier[page_index]};
            if (manager) {
                if constexpr (BOOL_BREAK) {
                    if (func(manager, page_offset, copy_amount)) {
                        return true;
                    }
                } else {
                    func(manager, page_offset, copy_amount);
                }
            } else if constexpr (create_region_on_fail) {
                CreateRegion(page_index);
                manager = top_tier[page_index];
                if constexpr (BOOL_BREAK) {
                    if (func(manager, page_offset, copy_amount)) {
                        return true;
                    }
                } else {
                    func(manager, page_offset, copy_amount);
                }
            }
            page_index++;
            page_offset = 0;
            remaining_size -= copy_amount;
        }
        return false;
    }

    void CreateRegion(std::size_t page_index) {
        const VAddr base_cpu_addr = page_index << TRACKER_HIGHER_PAGE_BITS;
        if (free_managers.empty()) {
            manager_pool.emplace_back();
            auto& last_pool = manager_pool.back();
            for (size_t i = 0; i < MANAGER_POOL_SIZE; i++) {
                std::construct_at(&last_pool[i], tracker, 0);
                free_managers.push_back(&last_pool[i]);
            }
        }
        auto* new_manager = free_managers.back();
        new_manager->SetCpuAddress(base_cpu_addr);
        free_managers.pop_back();
        top_tier[page_index] = new_manager;
        published_top_tier[page_index].store(new_manager,
                                             std::memory_order_release);
    }

    PageManager* tracker;
    const bool direct_region_modified_range;
    const bool combined_cpu_snapshot_query;
    std::atomic<u64> snapshot_ownership_epoch{1};
    std::deque<std::array<RegionManager, MANAGER_POOL_SIZE>> manager_pool;
    std::vector<RegionManager*> free_managers;
    std::array<RegionManager*, NUM_HIGH_PAGES> top_tier{};
    // Fast HLE publication is allowed only for already-existing managers.
    // Keep a release-published mirror so the guest thread never races the
    // renderer-owned pool/free-list or creates a RegionManager itself.
    std::array<std::atomic<RegionManager*>, NUM_HIGH_PAGES>
        published_top_tier{};
};

}

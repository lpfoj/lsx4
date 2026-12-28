// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <array>
#include <atomic>
#include <bit>
#include <unordered_map>
#include <boost/container/small_vector.hpp>
#include <condition_variable>
#include <memory>
#include <mutex>
#include <optional>
#include <thread>
#include <vector>
#include <vector>
#include "common/lru_cache.h"
#include "common/slot_vector.h"
#include "common/types.h"
#include "core/memory.h"
#include "video_core/buffer_cache/buffer.h"
#include "video_core/buffer_cache/fault_manager.h"
#include "video_core/buffer_cache/range_set.h"
#include "video_core/buffer_cache/region_definitions.h"
#include "video_core/multi_level_page_table.h"

namespace AmdGpu {
struct Liverpool;
}

namespace Core {
class MemoryManager;
}

namespace Vulkan {
class GraphicsPipeline;
}

namespace VideoCore {

class RegionManager;

using BufferId = Common::SlotId;

static constexpr BufferId NULL_BUFFER_ID{0};

class TextureCache;
class MemoryTracker;
class PageManager;

class BufferCache {
public:
    struct ResidencyTelemetrySnapshot {
        u64 resident_bytes{};
        u64 utility_bytes{};
        u64 buffer_entries{};
    };

    struct UtilityRingTelemetrySnapshot {
        struct UploadReservation {
            u64 transaction_count{};
            u64 completed_transaction_count{};
            u64 failed_transaction_count{};
            u64 measurement_count{};
            u64 retry_count{};
            u64 full_span_candidate_bytes{};
            u64 dirty_bytes{};
            u64 avoided_bytes{};
            u64 max_full_span_candidate_bytes{};
            u64 max_dirty_bytes{};
        };

        StreamBuffer::UsageTelemetrySnapshot staging;
        StreamBuffer::UsageTelemetrySnapshot stream;
        StreamBuffer::UsageTelemetrySnapshot download;
        StreamBuffer::UsageTelemetrySnapshot device;
        UploadReservation upload_reservation;
    };

    enum class ReadOnlyBufferUsage : u8 {
        Vertex,
        Index,
        Uniform,
        Storage,
        Indirect,
        HleTransfer,
        Count,
    };

    static constexpr u32 CACHING_PAGEBITS = 14;
    static constexpr u64 CACHING_PAGESIZE = u64{1} << CACHING_PAGEBITS;
    static constexpr u64 DEVICE_PAGESIZE = 16_KB;
    static constexpr u64 CACHING_NUMPAGES = u64{1} << (40 - CACHING_PAGEBITS);
    static constexpr u64 BDA_PAGETABLE_SIZE = CACHING_NUMPAGES * sizeof(vk::DeviceAddress);
    static constexpr u64 FAULT_WORDS = CACHING_NUMPAGES / 32;
    static constexpr u64 FAULT_SUMMARY_WORDS = (FAULT_WORDS + 31) / 32;
    static constexpr u64 FAULT_SUMMARY_OFFSET = FAULT_WORDS;
    static constexpr u64 FAULT_BUFFER_WORDS = FAULT_WORDS + FAULT_SUMMARY_WORDS;

    static constexpr s64 DEFAULT_TRIGGER_GC_MEMORY = 1_GB;
    static constexpr s64 DEFAULT_CRITICAL_GC_MEMORY = 2_GB;
    static constexpr s64 TARGET_GC_THRESHOLD = 8_GB;

    struct PageData {
        BufferId buffer_id{};
    };

    struct Traits {
        using Entry = PageData;
        static constexpr size_t AddressSpaceBits = 40;
        static constexpr size_t FirstLevelBits = 16;
        static constexpr size_t PageBits = CACHING_PAGEBITS;
    };
    using PageTable = MultiLevelPageTable<Traits>;

    struct OverlapResult {
        boost::container::small_vector<BufferId, 16> ids;
        VAddr begin;
        VAddr end;
        bool has_stream_leap = false;
    };

    struct PreparedVertexBuffers {
        boost::container::small_vector<vk::VertexInputAttributeDescription2EXT, 32> attributes;
        boost::container::small_vector<vk::VertexInputBindingDescription2EXT, 32> bindings;
        boost::container::small_vector<vk::Buffer, 32> buffers;
        boost::container::small_vector<vk::DeviceSize, 32> offsets;
        boost::container::small_vector<vk::DeviceSize, 32> sizes;
        boost::container::small_vector<vk::DeviceSize, 32> strides;
        bool dynamic_vertex_input{};
        bool valid{true};
    };

    struct PreparedIndexBuffer {
        vk::Buffer buffer{};
        vk::DeviceSize offset{};
        vk::IndexType type{};
        bool valid{};
    };

public:
    explicit BufferCache(const Vulkan::Instance& instance, Vulkan::Scheduler& scheduler,
                         AmdGpu::Liverpool* liverpool, TextureCache& texture_cache,
                         PageManager& tracker);
    ~BufferCache();

    [[nodiscard]] const Buffer* GetGdsBuffer() const noexcept {
        return &gds_buffer;
    }

    [[nodiscard]] BdaPageTableBuffer* GetBdaPageTableBuffer() noexcept {
        return &bda_pagetable_buffer;
    }

    [[nodiscard]] Buffer* GetFaultBuffer() noexcept {
        return fault_manager.GetFaultBuffer();
    }

    [[nodiscard]] Buffer& GetBuffer(BufferId id) {
        return slot_buffers[id];
    }

    // Non-mutating late descriptor lookup. Resource preparation may have merged
    // and retired the buffer initially returned by ObtainBuffer.
    [[nodiscard]] Buffer& GetRegisteredBufferForBinding(VAddr address, u32 size);

    StreamBuffer& GetUtilityBuffer(MemoryUsage usage) noexcept {
        switch (usage) {
        case MemoryUsage::Stream:
            return stream_buffer;
        case MemoryUsage::Download:
            return download_buffer;
        case MemoryUsage::DeviceLocal:
            return device_buffer;
        case MemoryUsage::Upload:
            return staging_buffer;
        }
        return staging_buffer;
    }

#ifdef __ANDROID__
    [[nodiscard]] bool IsReadOnlySnapshotBuffer(const Buffer* buffer) const noexcept {
        return buffer == &stream_buffer ||
               (descriptor_snapshot_buffer && buffer == descriptor_snapshot_buffer.get());
    }

    void BeginReadOnlyDescriptorSnapshotBatch() noexcept;

    void RetireReadOnlyDescriptorSnapshotBatch(u64 consuming_tick) noexcept;

    void CancelReadOnlyDescriptorSnapshotBatch() noexcept;

    // Host-generated shader constants belong to the consuming draw, not to
    // whichever scheduler tick happened to be current while preparing it.
    [[nodiscard]] std::pair<Buffer*, u64>
    CopyDrawOwnedShaderData(std::span<const u32> data, u64 alignment);
#endif

    void InvalidateMemory(VAddr device_addr, u64 size);
    // L20: guest-thread helpers. HasPendingReadbackOverlap only inspects the
    // pending list under its own mutex; InvalidateMemoryInline publishes the
    // CPU write to the tracker without the pending-transfer/readback waits
    // (the caller has already excluded both).
    [[nodiscard]] bool HasPendingReadbackOverlap(VAddr device_addr, u64 size);
    [[nodiscard]] bool InvalidateMemoryInline(VAddr device_addr, u64 size);
    // L20g: bookkeeping half of an inline invalidation, run on GpuComm in
    // command-queue order (dirty list, clean-epoch serial, executor publication).
    void PublishInlineInvalidationFromGpuThread(VAddr device_addr, u64 size);

    // Guest-thread-safe ownership publication used only by the default-off
    // HLE memset transaction.  It never touches Scheduler, Vulkan resources,
    // pending transfers, TextureCache, or slot_buffers.
    [[nodiscard]] CpuOwnedWritePublishResult
    TryPublishCpuOwnedWriteIfGpuClean(VAddr device_addr, u64 size);

    void ReadMemory(VAddr device_addr, u64 size, bool is_write = false);

    // Resolve a GPU-authoritative exact-ledger range for a synchronous CPU
    // consumer.  Deferred GNM DMA publishes gpu_modified_ranges before the
    // coarse MemoryTracker can occasionally be observed; this reconciles the
    // two ledgers before the ordinary readback planner selects copy ranges.
    [[nodiscard]] bool ResolveGpuDirtyMemoryForCpuRead(VAddr device_addr,
                                                       u64 size);

#ifdef __ANDROID__
    void ResolvePendingReadback(VAddr device_addr, u64 size);
#endif

    [[nodiscard]] PreparedVertexBuffers PrepareVertexBuffers(
        const Vulkan::GraphicsPipeline& pipeline,
        boost::container::small_vector<vk::BufferMemoryBarrier2, 16>& barriers,
        bool executor_probe_bound = false, u64 executor_probe_sequence = 0);

    void BindPreparedVertexBuffers(const PreparedVertexBuffers& prepared);

    [[nodiscard]] PreparedIndexBuffer PrepareIndexBuffer(
        u32 index_offset, boost::container::small_vector<vk::BufferMemoryBarrier2, 16>& barriers,
        bool executor_probe_bound = false, u64 executor_probe_sequence = 0,
        bool indirect_binding = false);

    void BindPreparedIndexBuffer(const PreparedIndexBuffer& prepared);

    void FillBuffer(VAddr address, u32 num_bytes, u32 value, bool is_gds,
                    bool order_previous_gds_writes = false);

    void CopyBuffer(VAddr dst, VAddr src, u32 num_bytes, bool dst_gds, bool src_gds,
                    bool defer_gnm_dma);

    [[nodiscard]] std::pair<Buffer*, u32> ObtainBuffer(VAddr gpu_addr, u32 size, bool is_written,
                                                       bool is_texel_buffer = false,
                                                       BufferId buffer_id = {},
                                                       bool transfer_range_checked = false,
                                                       bool stable_read_only_candidate = false,
                                                       bool fex_texture_cache_lock_held = false,
                                                       Core::MemoryManager::SnapshotReadGuard*
                                                           external_snapshot_guard = nullptr);

    [[nodiscard]] std::pair<Buffer*, u32> ObtainReadOnlyBuffer(
        VAddr gpu_addr, u32 size, ReadOnlyBufferUsage usage, BufferId fallback_buffer_id = {},
        bool transfer_range_checked = false);

    [[nodiscard]] std::pair<Buffer*, u32> ObtainBufferForImage(
        VAddr gpu_addr, u32 size,
        Core::MemoryManager::SnapshotReadGuard* external_snapshot_guard = nullptr);

    // Call after recording the image's final read, not after CPU preparation.
    void RetainImageUploadSource(const Buffer* source);

    [[nodiscard]] bool IsRegionRegistered(VAddr addr, size_t size);

    [[nodiscard]] bool IsRegionCpuModified(VAddr addr, size_t size);

#ifdef __ANDROID__
    // Re-stamps writable bindings with the tick of the batch that actually recorded them.
    void CommitGpuWriteTicks() noexcept;
#endif
    [[nodiscard]] bool IsRegionGpuModified(VAddr addr, size_t size);

    [[nodiscard]] bool IsRegionGpuModifiedExact(VAddr addr, size_t size) const {
        return gpu_modified_ranges.Intersects(addr, size);
    }

#ifdef __ANDROID__
    // Guest memory already holds the newest bytes of the range: the exact
    // ledger records no GPU write there and no readback into it is in flight.
    [[nodiscard]] bool IsGuestCopyCurrentExact(VAddr addr, u64 size) {
        return !gpu_modified_ranges.Intersects(addr, size) &&
               !HasPendingReadbackOverlap(addr, size);
    }
#endif

    void EnableGuestReadbackGenerationTracking() noexcept {
        guest_readback_generation_tracking.store(true, std::memory_order_release);
    }

    [[nodiscard]] u64 GetGuestReadbackGeneration() const noexcept {
        return guest_readback_generation.load(std::memory_order_acquire);
    }

#ifdef __ANDROID__
    void PrefetchReadbackWindows();

    void ExecutorProbeGpuBuffer(VAddr device_addr, u32 size, const char* role, u64 sequence);

    void ExecutorProbeBoundGpuBuffer(VAddr guest_addr, u32 size, vk::Buffer bound_buffer,
                                     u64 bound_offset, const char* role, u64 sequence, u32 slot,
                                     std::span<const u8> expected_cpu = {});
#endif

    BufferId FindBuffer(VAddr device_addr, u32 size,
                        bool transfer_range_checked = false);

    void ProcessFaultBuffer();

    [[nodiscard]] bool SynchronizeBuffersInRange(
        VAddr device_addr, u64 size,
        Core::MemoryManager::SnapshotReadGuard* external_snapshot_guard = nullptr,
        u32 compute_diagnostic_id = 0,
        u32 compute_diagnostic_range = 0);

#ifdef __ANDROID__
    struct DmaCleanEpochDiagnosticSerials {
        u64 cpu_publication{};
        u64 topology{};
    };

    // Diagnostic-only conservative monotonic witnesses. Publication attempts
    // are recorded before ownership changes so an overlapping DMA sweep can
    // never observe a false clean epoch. Enabling them does not alter dirty
    // ownership, synchronization, transfer flushing, or buffer topology.
    void EnableDmaCleanEpochDiagnostic() noexcept;
    void RecordDmaCleanEpochCpuPublication() noexcept;
    // L11: CPU publications since the last DMA sweep. A uses_dma draw whose
    // mapping/topology are unchanged only needs to synchronise these ranges.
    void NoteDmaDirtyRange(VAddr addr, u64 size) noexcept;
    // L21: hash-tracked pages are found by content, not by faults; the DMA
    // sweep asks for the changed ones and unmaps drop them.
    void ScanHashTrackedPagesForSweep() noexcept;
    // L50a: the sweep runs on worker threads in parallel with GpuComm's own
    // slice (run-enable-hash-sweep-workers-ab; -3-ab for three workers).
    static bool HashSweepWorkersEnabled() noexcept;
    static u32 HashSweepWorkerCount() noexcept;
    void EnsureHashSweepWorkers();
    void StopHashSweepWorkers() noexcept;
    void DropHashTrackedPages(VAddr addr, u64 size) noexcept;
    void BumpHashEpoch() noexcept;
    template <typename Memory, typename Captured>
    bool WriteDownloadToGuest(Memory* memory, VAddr guest_addr, const u8* data, u64 size,
                              const Captured& landing_hashes) noexcept;
    // Moves the accumulated ranges out; returns false when the list overflowed
    // (caller must fall back to the full mapped-range sweep).
    bool TakeDmaDirtyRanges(std::vector<std::pair<VAddr, u64>>& out) noexcept;
    [[nodiscard]] DmaCleanEpochDiagnosticSerials
    GetDmaCleanEpochDiagnosticSerials() const noexcept;
#endif

    void SynchronizeDmaBuffers();

    void RunGarbageCollector(std::optional<size_t> sampled_device_memory = std::nullopt,
                             bool force_pressure_scan = false);

    [[nodiscard]] ResidencyTelemetrySnapshot
    GetResidencyTelemetrySnapshot() const noexcept {
        const u64 descriptor_bytes =
#ifdef __ANDROID__
            descriptor_snapshot_buffer
                ? static_cast<u64>(descriptor_snapshot_buffer->SizeBytes())
                : 0;
#else
            0;
#endif
        return {
            .resident_bytes = resident_buffer_bytes,
            .utility_bytes = static_cast<u64>(staging_buffer.SizeBytes()) +
                             static_cast<u64>(stream_buffer.SizeBytes()) +
                             static_cast<u64>(download_buffer.SizeBytes()) +
                             static_cast<u64>(device_buffer.SizeBytes()) +
                             static_cast<u64>(gds_buffer.SizeBytes()) +
                             bda_pagetable_buffer.ResidentBytes() +
                             descriptor_bytes,
            .buffer_entries = static_cast<u64>(slot_buffers.size()),
        };
    }

    [[nodiscard]] UtilityRingTelemetrySnapshot
    GetUtilityRingTelemetrySnapshot() const noexcept {
        return {
            .staging = staging_buffer.GetUsageTelemetrySnapshot(),
            .stream = stream_buffer.GetUsageTelemetrySnapshot(),
            .download = download_buffer.GetUsageTelemetrySnapshot(),
            .device = device_buffer.GetUsageTelemetrySnapshot(),
            .upload_reservation = {
                .transaction_count = upload_reservation_transaction_count,
                .completed_transaction_count =
                    upload_reservation_completed_transaction_count,
                .failed_transaction_count =
                    upload_reservation_failed_transaction_count,
                .measurement_count = upload_reservation_measurement_count,
                .retry_count = upload_reservation_retry_count,
                .full_span_candidate_bytes =
                    upload_reservation_full_span_candidate_bytes,
                .dirty_bytes = upload_reservation_dirty_bytes,
                .avoided_bytes = upload_reservation_avoided_bytes,
                .max_full_span_candidate_bytes =
                    upload_reservation_max_full_span_candidate_bytes,
                .max_dirty_bytes = upload_reservation_max_dirty_bytes,
            },
        };
    }

private:
#ifdef __ANDROID__
    void ExecutorMaybeLogBindDedup();

    [[nodiscard]] StreamBuffer* EnsureDescriptorSnapshotBuffer() noexcept;

    void RecordDmaCleanEpochTopologyChange() noexcept;
#endif

    enum class ReadOnlyRenameFallback : u8 {
        GpuModified,
        ImageAlias,
        NotCpuDirty,
        Unregistered,
        NotReadable,
        TooLarge,
        StreamNotCoherent,
        TickBudget,
        RingBusy,
        CopyFailed,
        Count,
    };

    template <typename Func>
    void ForEachBufferInRange(VAddr device_addr, u64 size, Func&& func) {
        buffer_ranges.ForEachInRange(device_addr, size,
                                     [&](u64 page_start, u64 page_end, BufferId id) {
                                         Buffer& buffer = slot_buffers[id];
                                         func(id, buffer);
                                     });
    }

    inline bool IsBufferInvalid(BufferId buffer_id) const {
        return !buffer_id || slot_buffers[buffer_id].is_deleted;
    }

    template <bool async>
    void DownloadBufferMemory(Buffer& buffer, VAddr device_addr, u64 size, bool is_write,
                              Core::MemoryManager::SnapshotReadGuard* snapshot_guard = nullptr);

    void NotifyGuestReadback() noexcept {
        if (guest_readback_generation_tracking.load(std::memory_order_relaxed)) {
            guest_readback_generation.fetch_add(1, std::memory_order_release);
        }
    }

#ifdef __ANDROID__
    struct RecentReadbackWindow {
        VAddr begin = 0;
        u64 size = 0;
    };

    struct PendingReadbackRange {
        VAddr begin = 0;
        u64 size = 0;
        u64 tick = 0;
    };

    void DownloadBufferMemoryWave(Buffer& primary_buffer, VAddr window_addr, u64 window_size,
                                  VAddr access_addr, u64 access_size, bool is_write);
    [[nodiscard]] bool HasPendingReadback(VAddr device_addr, u64 size);
    [[nodiscard]] bool WaitForPendingReadback(VAddr device_addr, u64 size);

    std::array<RecentReadbackWindow, 64> recent_readback_windows{};
    u32 recent_readback_window_count = 0;
    u64 last_submit_readback_snapshot_tick = 0;
    std::mutex pending_readback_mutex;
    std::vector<PendingReadbackRange> pending_readback_ranges;
#endif

    [[nodiscard]] OverlapResult ResolveOverlaps(VAddr device_addr, u32 wanted_size);

    void JoinOverlap(BufferId new_buffer_id, BufferId overlap_id, bool accumulate_stream_score);

    BufferId CreateBuffer(VAddr device_addr, u32 wanted_size);
    // Zero-copy: import (once) the dma-buf segment behind a guest range.
    vk::DeviceMemory ImportDmaSegment(int fd, u64 segment_size);
    static bool ZeroCopyBuffersEnabled() noexcept;
    static bool ZeroCopyUntrackedEnabled() noexcept;
    static bool ZeroCopyConvertEnabled() noexcept;
    // Zero-copy: recreate a hot ordinary buffer as a zero-copy buffer when safe.
    [[nodiscard]] bool TryConvertHotBufferToZeroCopy(BufferId buffer_id);

    void Register(BufferId buffer_id);

    void Unregister(BufferId buffer_id);

    template <bool insert>
    void ChangeRegister(BufferId buffer_id);

    enum class BufferSyncResult : u8 {
        Ready,
        Failed,
    };

    [[nodiscard]] bool ResolveSnapshotDependencies(
        VAddr device_addr, u64 size,
        Core::MemoryManager::SnapshotReadGuard* external_snapshot_guard = nullptr);

    [[nodiscard]] bool ResolveSnapshotGpuRange(
        VAddr device_addr, u64 size,
        Core::MemoryManager::SnapshotReadGuard* snapshot_guard = nullptr);

    BufferSyncResult SynchronizeBuffer(Buffer& buffer, VAddr device_addr, u32 size,
                                       bool is_written, bool is_texel_buffer,
                                       bool stable_read_only_candidate = false,
                                       bool fex_texture_cache_lock_held = false,
                                       Core::MemoryManager::SnapshotReadGuard*
                                           external_snapshot_guard = nullptr,
                                       u32 compute_diagnostic_id = 0,
                                       u32 compute_diagnostic_range = 0,
                                       u32 compute_diagnostic_buffer = 0);

    vk::Buffer UploadCopies(Buffer& buffer, std::span<vk::BufferCopy> copies,
                            size_t total_size_bytes,
                            std::unique_ptr<Buffer>& transient_buffer);

    bool SynchronizeBufferFromImage(Buffer& buffer, VAddr device_addr, u32 size);

    void WriteDataBuffer(BdaPageTableBuffer& buffer, VAddr address,
                         const void* value, u32 num_bytes);

    void TouchBuffer(const Buffer& buffer);

    void DeleteBuffer(BufferId buffer_id);

    const Vulkan::Instance& instance;
    Vulkan::Scheduler& scheduler;
    AmdGpu::Liverpool* liverpool;
    PageManager* page_manager;
    Core::MemoryManager* memory;
    TextureCache& texture_cache;
    struct ImportedDmaSegment {
        vk::DeviceMemory memory{};
        u64 size{};
    };
    std::unordered_map<int, ImportedDmaSegment> imported_dma_segments;
    u64 zero_copy_buffers_created{};
    u64 zero_copy_buffer_bytes{};
    u64 zero_copy_sync_skips{};
    u64 zero_copy_download_skips{};
    u64 zero_copy_image_snapshots{};
    u64 zero_copy_image_alias_skips{};
    FaultManager fault_manager;
    std::unique_ptr<MemoryTracker> memory_tracker;
    struct HashSweepPool {
        std::vector<std::thread> threads;
        std::mutex mutex;
        std::condition_variable cv;
        std::condition_variable done_cv;
        u64 generation{0};
        u32 pending{0};
        bool stop{false};
        std::vector<std::vector<RegionManager*>> slices;
        std::vector<std::vector<std::pair<VAddr, u64>>> results;
    };
    std::unique_ptr<HashSweepPool> hash_sweep_pool;
    StreamBuffer staging_buffer;
    StreamBuffer stream_buffer;
#ifdef __ANDROID__
    std::unique_ptr<StreamBuffer> descriptor_snapshot_buffer;
#endif
    StreamBuffer download_buffer;
    StreamBuffer device_buffer;
    Buffer gds_buffer;
    BdaPageTableBuffer bda_pagetable_buffer;
    Common::SlotVector<Buffer> slot_buffers;
    // Cache-owned device-local bytes only. Whole-device residency includes
    // textures, staging rings and driver allocations and must not be charged
    // independently to every cache.
    u64 resident_buffer_bytes = 0;
    // Bytes from cache-buffer generations which have been unregistered but
    // whose Vulkan allocations must remain alive until their recorded uses and
    // overlap copies complete.  This is separate from resident_buffer_bytes:
    // both generations are charged by KGSL during a merge burst even though
    // only the replacement is visible through the cache page table.
    std::atomic<u64> retiring_buffer_bytes{0};
    u64 trigger_gc_memory = 0;
    u64 critical_gc_memory = 0;
    u64 gc_tick = 0;
    // Render-thread-owned O(1) counters. They remain zero unless a typed
    // ExactDirtyRanges policy reaches an upload transaction.
    u64 upload_reservation_transaction_count{};
    u64 upload_reservation_completed_transaction_count{};
    u64 upload_reservation_failed_transaction_count{};
    u64 upload_reservation_measurement_count{};
    u64 upload_reservation_retry_count{};
    u64 upload_reservation_full_span_candidate_bytes{};
    u64 upload_reservation_dirty_bytes{};
    u64 upload_reservation_avoided_bytes{};
    u64 upload_reservation_max_full_span_candidate_bytes{};
    u64 upload_reservation_max_dirty_bytes{};
    std::atomic<bool> guest_readback_generation_tracking{false};
    std::atomic<u64> guest_readback_generation{0};
#ifdef __ANDROID__
    std::atomic<bool> dma_clean_epoch_diagnostic_enabled{false};
    std::mutex dma_dirty_mutex;
    std::vector<std::pair<VAddr, u64>> dma_dirty_ranges;
    std::atomic<bool> dma_dirty_overflow{false};
    static constexpr size_t DmaDirtyRangesCap = 4096;
    std::atomic<u64> dma_clean_epoch_cpu_publication_serial{1};
    std::atomic<u64> dma_clean_epoch_topology_serial{1};
    // L8: cross-draw ObtainBuffer memo. An identical (address, size, written,
    // texel) request re-yields its buffer without SynchronizeBuffer while no
    // CPU publication, topology change or GPU write has happened since.
    struct ObtainMemoEntry {
        VAddr addr{};
        u32 size{};
        u32 flags{};
        BufferId id{};
        u32 offset{};
        u64 cpu_serial{};
        u64 topology_serial{};
        u64 gpu_serial{};
        // L16e: XXH3 of the bound bytes at the time of the last upload; only
        // kept for ranges that are hot-sticky (permanently CPU-dirty).
        u64 content_hash{};
        bool has_hash{};
    };
    static constexpr size_t ObtainMemoEntries = 1024;
    std::array<ObtainMemoEntry, ObtainMemoEntries> obtain_memo{};
    std::atomic<u64> obtain_memo_gpu_write_serial{1};
    u64 obtain_memo_hits{};
    u64 obtain_memo_misses{};
    u64 obtain_memo_hash_hits{};
    u64 obtain_memo_hash_misses{};
    bool obtain_memo_hash_sticky{};
    bool obtain_memo_enabled{};
    bool obtain_memo_probed{};
    // L8b: validate the hit against the buffer range's own CPU-dirty state
    // instead of the global publication serial.
    bool obtain_memo_range_check{};
    vk::CommandBuffer executor_vertex_bind_cmdbuf{};
    u64 executor_vertex_bind_recording_tick{};
    u64 executor_vertex_bind_rendering_epoch{};
    u64 executor_vertex_bind_graphics_pipeline_epoch{};
    u64 executor_vertex_input_bind_epoch{};
    u64 executor_vertex_buffer_bind_epoch{};
    PreparedVertexBuffers executor_bound_vertex_state{};
    bool executor_vertex_input_bind_valid{};
    bool executor_vertex_buffer_bind_valid{};
    vk::CommandBuffer executor_index_bind_cmdbuf{};
    u64 executor_index_bind_recording_tick{};
    u64 executor_index_bind_rendering_epoch{};
    u64 executor_index_bind_graphics_pipeline_epoch{};
    u64 executor_index_buffer_bind_epoch{};
    PreparedIndexBuffer executor_bound_index_state{};
    bool executor_index_buffer_bind_valid{};
    u64 executor_vertex_input_bind_attempts{};
    u64 executor_vertex_input_bind_hits{};
    u64 executor_vertex_buffer_bind_attempts{};
    u64 executor_vertex_buffer_bind_hits{};
    u64 executor_index_buffer_bind_attempts{};
    u64 executor_index_buffer_bind_hits{};
    u64 executor_bind_dedup_next_log{16384};
    std::array<u64, static_cast<std::size_t>(ReadOnlyBufferUsage::Count)>
        read_only_rename_usage_counts{};
    std::array<u64, static_cast<std::size_t>(ReadOnlyBufferUsage::Count)>
        read_only_rename_success_usage_counts{};
    std::array<u64, static_cast<std::size_t>(ReadOnlyRenameFallback::Count)>
        read_only_rename_fallback_counts{};
    u64 read_only_rename_attempts{};
    u64 read_only_rename_ranges{};
    u64 read_only_rename_bytes{};
    u64 read_only_rename_tick{};
    u64 read_only_rename_tick_bytes{};
    StreamBuffer::Lease descriptor_snapshot_batch_lease{};
    bool descriptor_snapshot_batch_active{};
    bool descriptor_snapshot_buffer_attempted{};
    u64 descriptor_snapshot_selected_bytes{};
    u64 descriptor_snapshot_batches_started{};
    u64 descriptor_snapshot_batches_retired{};
    u64 descriptor_snapshot_batches_canceled{};
    u64 descriptor_snapshot_allocation_failures{};
    u64 descriptor_snapshot_exhaustions{};
    u64 descriptor_snapshot_fallback_attempts{};
    u64 descriptor_snapshot_fallback_successes{};
    u64 descriptor_snapshot_high_water_bytes{};
    u64 descriptor_snapshot_max_batch_bytes{};
    u64 descriptor_snapshot_batch_initial_tick{};
    u64 descriptor_snapshot_max_tick_lag{};
    std::vector<std::unique_ptr<Buffer>> draw_owned_shader_fallbacks;
    u64 stable_canonical_requests{};
    u64 stable_canonical_uploads{};
    u64 stable_canonical_bytes{};
    u64 stable_canonical_promotions{};
    // Latest scheduler tick that recorded a GPU write per guest range (max-combined).
    boost::icl::interval_map<VAddr, u64, boost::icl::partial_absorber, std::less,
                             boost::icl::inplace_max>
        gpu_write_ticks;
    u64 mapped_retired_readbacks{};
    u64 mapped_retired_rejections{};
    void RecordGpuWriteTick(VAddr addr, u64 size, u64 tick) noexcept;
    boost::container::small_vector<std::pair<VAddr, u64>, 16> uncommitted_gpu_writes;
    u64 mapped_writer_waits{};
    [[nodiscard]] bool GpuWritesRetiredBefore(VAddr addr, u64 size, u64 known_tick) const;
    [[nodiscard]] std::optional<u64> CommittedGpuWriteTick(VAddr addr, u64 size) const;
#endif
    Common::LeastRecentlyUsedCache<BufferId, u64> lru_cache;
    RangeSet gpu_modified_ranges;
    SplitRangeMap<BufferId> buffer_ranges;
    PageTable page_table;
};

}

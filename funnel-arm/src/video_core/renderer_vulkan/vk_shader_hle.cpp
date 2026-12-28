// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "common/title_scoped_optimization_marker.h"
#include "core/memory.h"
#include "shader_recompiler/info.h"
#include "video_core/page_manager.h"
#include "video_core/renderer_vulkan/vk_rasterizer.h"
#include "video_core/renderer_vulkan/vk_scheduler.h"
#include "video_core/renderer_vulkan/vk_shader_hle.h"
#include "video_core/renderer_vulkan/vk_bounded_copy_plan.h"
#include "video_core/vulkan_driver_optimization.h"

#include <cstring>
#ifdef __ANDROID__
#include <unistd.h>
#endif

extern std::unique_ptr<AmdGpu::Liverpool> liverpool;

namespace Vulkan {

static constexpr u64 COPY_SHADER_HASH = 0xfefebf9f;

// This separate kernel is NOT equivalent to COPY_SHADER_HASH: only 64 lanes
// execute and user_data[10] also limits destination writes. Keep it opt-in
// until the current-build device evidence establishes acceptance.
static bool ExecuteBoundedCopyShaderHLE(const Shader::Info& info,
                                        const AmdGpu::ComputeProgram& cs,
                                        Rasterizer& rasterizer) {
    static const bool enabled =
        Common::TitleScopedOptimizationMarkerEnabled("run-enable-bounded64-copy-hle");
#ifdef __ANDROID__
    static u32 gate_logs = 0;
    if (enabled && ++gate_logs <= 8) {
        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
            "[BOUNDED64_GATE] dims=%u,%u,%u threads=%u/%u,%u/%u,%u/%u ud=%u buffers=%zu",
            cs.dim_x, cs.dim_y, cs.dim_z, cs.num_thread_x.full, cs.num_thread_x.partial,
            cs.num_thread_y.full, cs.num_thread_y.partial, cs.num_thread_z.full,
            cs.num_thread_z.partial, unsigned(cs.settings.num_user_regs), info.buffers.size());
    }
#endif
    if (!enabled || info.buffers.size() != 3 || !info.images.empty() ||
        !info.samplers.empty() || cs.num_thread_x.full != 64 ||
        cs.num_thread_y.full != 1 || cs.num_thread_z.full != 1 ||
        cs.num_thread_x.partial || cs.num_thread_y.partial || cs.num_thread_z.partial ||
        cs.start_x || cs.start_y || cs.start_z || cs.dim_y != 1 || cs.dim_z != 1 ||
        cs.dim_x > 65536 || cs.settings.num_user_regs <= 10) {
        return false;
    }
    for (u32 i = 0; i < 3; ++i) {
        if (info.buffers[i].IsSpecial() || !info.buffers[i].is_formatted ||
            info.buffers[i].is_written != (i == 2)) return false;
    }
    const auto ctl = info.buffers[0].GetSharp(info);
    const auto src = info.buffers[1].GetSharp(info);
    const auto dst = info.buffers[2].GetSharp(info);
#ifdef __ANDROID__
    static u32 shape_logs = 0;
    if (++shape_logs <= 8) {
        for (const auto& b : {ctl, src, dst}) {
            std::array<u32, 4> raw{};
            std::memcpy(raw.data(), &b, sizeof(b));
            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                "[BOUNDED64_SHAPE] n=%u groups=%u limit=%u raw=%08x,%08x,%08x,%08x",
                shape_logs, cs.dim_x, cs.user_data[10], raw[0], raw[1], raw[2], raw[3]);
        }
    }
#endif
    const auto ordinary = [](const AmdGpu::Buffer& b) {
        return b.base_address > 1 && !(b.base_address & 3) && !b.swizzle_enable &&
               !b.add_tid_enable && !b.cache_swizzle && b.type == 0 &&
               b.GetNumberFmt() == AmdGpu::NumberFormat::Uint;
    };
    if (!ordinary(ctl) || !ordinary(src) || !ordinary(dst) ||
        ctl.GetStride() != 12 || src.GetStride() != 4 || dst.GetStride() != 4 ||
        ctl.num_records > UINT32_MAX / 12 || src.num_records > UINT32_MAX / 4 ||
        dst.num_records > UINT32_MAX / 4 ||
        ctl.GetDataFmt() != AmdGpu::DataFormat::Format32_32_32 ||
        src.GetDataFmt() != AmdGpu::DataFormat::Format32 ||
        dst.GetDataFmt() != AmdGpu::DataFormat::Format32 ||
        ctl.dst_sel_x != 4 || ctl.dst_sel_y != 5 || ctl.dst_sel_z != 6 ||
        src.dst_sel_x != 4 || dst.dst_sel_x != 4) {
        return false;
    }
    auto& scheduler = rasterizer.GetScheduler();
    auto& cache = rasterizer.GetBufferCache();
    auto* memory = Core::Memory::Instance();
    const u64 control_bytes = u64{cs.dim_x} * sizeof(BoundedCopy::Control);
    if (control_bytes > u64{ctl.num_records} * 12 ||
        rasterizer.IsMemoryGpuModified(ctl.base_address, control_bytes)) return false;
    // Compare the entire admitted 80-byte program, not the short hash alone.
    static constexpr std::array<u32, 20> Program{
        0xbeeb03ff, 0x0000000d, 0x7e02020c, 0xe0082000, 0x80010101,
        0xbf8c0f70, 0x7dac0103, 0xbf88000b, 0xd2ba0002, 0x04010102,
        0xe0002000, 0x80000202, 0xd2ba0000, 0x04010101, 0xd1a80000,
        0x0002000a, 0xbf8c0f70, 0xe0102000, 0x80020200, 0xbf810000};
    std::vector<BoundedCopy::Control> controls(cs.dim_x);
    std::optional<std::vector<BoundedCopy::Region>> plan;
    {
        auto guard = memory->AcquireSnapshotReadGuard();
        std::array<u32, 20> current{};
        if (!memory->TryCopyReadableMemory(guard, info.pgm_base, current.data(), sizeof(current)) ||
            current != Program ||
            (control_bytes && !memory->TryCopyReadableMemory(
                guard, ctl.base_address, controls.data(), control_bytes))) return false;
        plan = BoundedCopy::Plan(controls, src.base_address, u64{src.num_records} * 4,
                                 dst.base_address, u64{dst.num_records} * 4, cs.user_data[10]);
        if (!plan) return false;
        // A virtual-address disjointness proof alone is insufficient when two
        // VMAs alias physical bytes. Keep those mappings on the original route.
        for (const auto& region : *plan) {
            Core::MemoryManager::SnapshotWritePlan alias_plan;
            if (!memory->BuildSnapshotWritePlan(guard, dst.base_address + region.destination,
                                                 region.size, alias_plan) ||
                !alias_plan.SiblingAliasRanges().empty()) return false;
        }
        for (const auto& c : controls) {
            const u64 lanes = std::min<u64>(64, u64{c.end_inclusive} + 1);
            if (!memory->ValidateSnapshotAccess(guard, src.base_address + u64{c.source} * 4,
                                                 lanes * 4, true, false)) return false;
        }
        for (const auto& region : *plan) {
            const VAddr source = src.base_address + region.source;
            const VAddr destination = dst.base_address + region.destination;
            // Control reads must not alias any output; GPU execution is unordered.
            if ((destination < ctl.base_address + control_bytes &&
                 ctl.base_address < destination + region.size) ||
                !memory->ValidateSnapshotAccess(guard, source, region.size, true, false) ||
                !memory->ValidateSnapshotAccess(guard, destination, region.size, true, true)) {
                return false;
            }
        }
    } // Never hold the guest unmap guard while issuing Vulkan/cache operations.
    auto batch = scheduler.BeginBufferUploadBatch();
    u64 copied = 0;
    for (const auto& region : *plan) {
        const VAddr source = src.base_address + region.source;
        const VAddr destination = dst.base_address + region.destination;
        // Sources/destinations are disjoint and each region is bounded by the
        // 65536*64-lane planning budget. Original cache admission, uploads,
        // image alias synchronization and GPU-write tracking remain in force.
        const auto [source_buffer, source_offset] =
            cache.ObtainBuffer(source, static_cast<u32>(region.size), false);
        const auto [destination_buffer, destination_offset] =
            cache.ObtainBuffer(destination, static_cast<u32>(region.size), true);
        if (source_buffer == &cache.GetBuffer(VideoCore::NULL_BUFFER_ID) ||
            destination_buffer == &cache.GetBuffer(VideoCore::NULL_BUFFER_ID)) {
            batch.Flush();
            return false; // Disjoint completed copies are idempotent on shader fallback.
        }
        // Destination preparation may merge the source's cache allocation.
        // Resolve BOTH current handles only after all allocation/sync work.
        auto& live_source = cache.GetRegisteredBufferForBinding(source, region.size);
        auto& live_destination = cache.GetRegisteredBufferForBinding(destination, region.size);
        const vk::BufferCopy copy{live_source.Offset(source), live_destination.Offset(destination),
                                  region.size};
        scheduler.QueueBufferCopies(live_source.Handle(), live_destination.Handle(),
                                    std::span{&copy, 1}, source, region.size, destination,
                                    region.size, Scheduler::BufferTransferOrigin::Hle);
        copied += region.size;
    }
    batch.Flush();
    static u64 accepted = 0;
    if (++accepted <= 16 || (accepted & (accepted - 1)) == 0) {
        LOG_INFO(Render_Vulkan, "Bounded64 copy HLE: batches={} groups={} regions={} bytes={} pool={}",
                 accepted, cs.dim_x, plan->size(), copied, u64{dst.num_records} * 4);
    }
    return true;
}

static bool ExecuteCopyShaderHLE(const Shader::Info& info, const AmdGpu::ComputeProgram& cs_program,
                                 Rasterizer& rasterizer) {
    auto& scheduler = rasterizer.GetScheduler();
    auto& buffer_cache = rasterizer.GetBufferCache();

    const auto ctl_buf_sharp = info.buffers[0].GetSharp(info);
    const auto src_buf_sharp = info.buffers[1].GetSharp(info);
    const auto dst_buf_sharp = info.buffers[2].GetSharp(info);
    const auto buf_stride = src_buf_sharp.GetStride();
    ASSERT(buf_stride == dst_buf_sharp.GetStride());

    struct CopyShaderControl {
        u32 dst_idx;
        u32 src_idx;
        u32 end;
    };
    static_assert(sizeof(CopyShaderControl) == 12);
    ASSERT(ctl_buf_sharp.GetStride() == sizeof(CopyShaderControl));
#ifdef __ANDROID__
    const u64 control_size =
        static_cast<u64>(cs_program.dim_x) * sizeof(CopyShaderControl);
    if (control_size != 0 &&
        rasterizer.IsMemoryGpuModified(ctl_buf_sharp.base_address, control_size)) {
        static u64 gpu_resident_fallbacks = 0;
        const u64 ordinal = ++gpu_resident_fallbacks;
        if ((ordinal & (ordinal - 1)) == 0) {
            LOG_INFO(Render_Vulkan,
                     "Copy shader kept on GPU to avoid synchronous control readback "
                     "(occurrence={}, controls={}, bytes={})",
                     ordinal, cs_program.dim_x, control_size);
        }
        return false;
    }
#endif
    const auto ctl_buf = reinterpret_cast<const CopyShaderControl*>(ctl_buf_sharp.base_address);

    static std::vector<vk::BufferCopy> copies;
    copies.clear();
    copies.reserve(cs_program.dim_x);

    static constexpr vk::DeviceSize MaxDistanceForMerge = 64_MB;
    for (u32 i = 0; i < cs_program.dim_x; i++) {
        const auto& [dst_idx, src_idx, end] = ctl_buf[i];
        const u32 local_dst_offset = dst_idx * buf_stride;
        const u32 local_src_offset = src_idx * buf_stride;
        const u32 local_size = (end + 1) * buf_stride;

        if (!copies.empty()) {
            auto& previous = copies.back();
            const vk::DeviceSize previous_src_end = previous.srcOffset + previous.size;
            const vk::DeviceSize previous_dst_end = previous.dstOffset + previous.size;
            const bool merge_fits_batch =
                previous.size <= MaxDistanceForMerge &&
                local_size <= MaxDistanceForMerge - previous.size;
            if (merge_fits_batch && previous_src_end == local_src_offset &&
                previous_dst_end == local_dst_offset) {
                previous.size += local_size;
                continue;
            }
        }
        copies.emplace_back(local_src_offset, local_dst_offset, local_size);
    }

    if (copies.empty()) {
        return true;
    }

    const bool managed_batching =
        VideoCore::IsManagedVulkanTransferCoalescing();
    const bool defer_managed_source_transfer_range =
        VideoCore::IsManagedVulkanHleTransferDeferral();
#ifdef __ANDROID__
    // The stock copy shader is frequently used to assemble small read-only
    // draw buffers. If both sides still have authoritative CPU backing, doing
    // the same ordered copies there avoids a transfer command, two barriers,
    // and an end/reopen of the active dynamic-rendering scope. Once either
    // side has an outstanding GPU write, retain the exact GPU path below.
    // Only an unregistered, non-image destination is proven to have no
    // device-local copy that could remain authoritative behind the tracker.
    // Ambiguous destinations retain the Vulkan copy path.
    // L12: the CPU copy batch stays fail-closed on every ambiguity below; the
    // title marker only lifts the compile-time disable for a same-binary A/B.
    static const bool EnableCpuCopyBatch =
        Common::TitleScopedOptimizationMarkerEnabled("run-enable-hle-copy-cpu-batch-ab");
    bool cpu_copy_batch = managed_batching && EnableCpuCopyBatch;
    u64 cpu_copy_bytes = 0;
    if (cpu_copy_batch) {
        auto& texture_cache = rasterizer.GetTextureCache();
        for (const auto& copy : copies) {
            const VAddr source =
                src_buf_sharp.base_address + copy.srcOffset;
            const VAddr destination =
                dst_buf_sharp.base_address + copy.dstOffset;
            if (!rasterizer.IsMapped(source, copy.size) ||
                !rasterizer.IsMapped(destination, copy.size) ||
                rasterizer.IsMemoryGpuModified(source, copy.size) ||
                rasterizer.IsMemoryGpuModified(destination, copy.size) ||
                buffer_cache.IsRegionRegistered(destination, copy.size) ||
                texture_cache.FindImageFromRange(source, copy.size) ||
                texture_cache.FindImageFromRange(destination, copy.size)) {
                cpu_copy_batch = false;
                break;
            }
            cpu_copy_bytes += copy.size;
        }
    }
    if (cpu_copy_batch) {
        for (const auto& copy : copies) {
            const VAddr source =
                src_buf_sharp.base_address + copy.srcOffset;
            const VAddr destination =
                dst_buf_sharp.base_address + copy.dstOffset;
            VideoCore::PageManager::PrepareBulkGuestWrite(destination, copy.size);
            VideoCore::PageManager::EnterBulkGuestWrite(destination, copy.size);
            VideoCore::BeginBulkGuestWrite(destination, copy.size);
            std::memmove(reinterpret_cast<void*>(destination),
                         reinterpret_cast<const void*>(source), copy.size);
            VideoCore::PageManager::LeaveBulkGuestWrite(destination, copy.size);
            VideoCore::EndBulkGuestWrite();
        }
        static u64 cpu_batches = 0;
        static u64 cpu_regions = 0;
        static u64 cpu_bytes = 0;
        ++cpu_batches;
        cpu_regions += copies.size();
        cpu_bytes += cpu_copy_bytes;
        if ((cpu_batches & (cpu_batches - 1)) == 0) {
            __android_log_print(
                ANDROID_LOG_INFO, "LSX4Native",
                "[EXECUTOR_SHADER_HLE_CPU_COPY] batches=%llu regions=%llu bytes=%llu",
                static_cast<unsigned long long>(cpu_batches),
                static_cast<unsigned long long>(cpu_regions),
                static_cast<unsigned long long>(cpu_bytes));
        }
        return true;
    }
#endif
    auto buffer_upload_batch =
        managed_batching ? scheduler.BeginBufferUploadBatch()
                         : Scheduler::ScopedBufferUploadBatch{};
    static constexpr vk::MemoryBarrier ReadBarrier{
        .srcAccessMask = vk::AccessFlagBits::eMemoryWrite,
        .dstAccessMask =
            vk::AccessFlagBits::eTransferRead |
            vk::AccessFlagBits::eTransferWrite,
    };
    static constexpr vk::MemoryBarrier WriteBarrier{
        .srcAccessMask = vk::AccessFlagBits::eTransferWrite,
        .dstAccessMask =
            vk::AccessFlagBits::eMemoryRead |
            vk::AccessFlagBits::eMemoryWrite,
    };
    if (!managed_batching) {
        // True A/B baseline: preserve the original immediate HLE copy stream.
        scheduler.EndRendering(Scheduler::EndRenderingReason::ShaderHleCopy);
        scheduler.CommandBuffer().pipelineBarrier(
            vk::PipelineStageFlagBits::eAllCommands,
            vk::PipelineStageFlagBits::eTransfer,
            vk::DependencyFlagBits::eByRegion, ReadBarrier, {}, {});
    }

    u32 batch_start = 0;
    u32 batch_end = 0;

    while (batch_end < copies.size()) {
        const auto& copy = copies[batch_start];
        auto src_offset_min = copy.srcOffset;
        auto src_offset_max = copy.srcOffset + copy.size;
        auto dst_offset_min = copy.dstOffset;
        auto dst_offset_max = copy.dstOffset + copy.size;

        for (++batch_end; batch_end < copies.size(); batch_end++) {
            const auto& [src_offset, dst_offset, size] = copies[batch_end];
            auto new_src_offset_min = std::min(src_offset_min, src_offset);
            auto new_src_offset_max = std::max(src_offset_max, src_offset + size);
            if (new_src_offset_max - new_src_offset_min > MaxDistanceForMerge) {
                break;
            }

            auto new_dst_offset_min = std::min(dst_offset_min, dst_offset);
            auto new_dst_offset_max = std::max(dst_offset_max, dst_offset + size);
            if (new_dst_offset_max - new_dst_offset_min > MaxDistanceForMerge) {
                break;
            }

            src_offset_min = new_src_offset_min;
            src_offset_max = new_src_offset_max;
            dst_offset_min = new_dst_offset_min;
            dst_offset_max = new_dst_offset_max;
        }

        const auto [src_buf, src_buf_offset] =
            managed_batching
                ? buffer_cache.ObtainReadOnlyBuffer(
                      src_buf_sharp.base_address + src_offset_min,
                      src_offset_max - src_offset_min,
                      VideoCore::BufferCache::ReadOnlyBufferUsage::HleTransfer, {},
                      defer_managed_source_transfer_range)
                : buffer_cache.ObtainBuffer(
                      src_buf_sharp.base_address + src_offset_min,
                      src_offset_max - src_offset_min, false);
        const auto [dst_buf, dst_buf_offset] = buffer_cache.ObtainBuffer(
            dst_buf_sharp.base_address + dst_offset_min, dst_offset_max - dst_offset_min, true);

        const auto vk_copies = std::span{copies}.subspan(batch_start, batch_end - batch_start);
        for (auto& copy : vk_copies) {
            copy.srcOffset = copy.srcOffset - src_offset_min + src_buf_offset;
            copy.dstOffset = copy.dstOffset - dst_offset_min + dst_buf_offset;
        }

        LOG_TRACE(Render_Vulkan, "HLE buffer copy: src_size = {}, dst_size = {}",
                  src_offset_max - src_offset_min, dst_offset_max - dst_offset_min);
        if (managed_batching) {
            scheduler.QueueBufferCopies(
                src_buf->Handle(), dst_buf->Handle(), vk_copies,
                src_buf_sharp.base_address + src_offset_min,
                src_offset_max - src_offset_min,
                dst_buf_sharp.base_address + dst_offset_min,
                dst_offset_max - dst_offset_min,
                Scheduler::BufferTransferOrigin::Hle);
        } else {
            scheduler.CommandBuffer().copyBuffer(
                src_buf->Handle(), dst_buf->Handle(), vk_copies);
        }
        batch_start = batch_end;
    }

    if (managed_batching) {
        buffer_upload_batch.Flush();
    } else {
        scheduler.CommandBuffer().pipelineBarrier(
            vk::PipelineStageFlagBits::eTransfer,
            vk::PipelineStageFlagBits::eAllCommands,
            vk::DependencyFlagBits::eByRegion, WriteBarrier, {}, {});
    }

    return true;
}

bool ExecuteShaderHLE(const Shader::Info& info, const AmdGpu::Regs& regs,
                      const AmdGpu::ComputeProgram& cs_program, Rasterizer& rasterizer) {
    switch (info.pgm_hash) {
    case 0xa3dcd95b:
        return ExecuteBoundedCopyShaderHLE(info, cs_program, rasterizer);
    case COPY_SHADER_HASH:
        return ExecuteCopyShaderHLE(info, cs_program, rasterizer);
    default:
        return false;
    }
}

}

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "gen5_upload_initialization.h"
#include <algorithm>
#include <new>
#include <optional>
#include <vector>

namespace Lsx4::Ps5Desktop {

enum class Gen5StagingSpanState {
    Pending,
    CpuComplete,


    GpuComplete,
    UnusedNoConsumers,
};

enum class Gen5StagingConsumerKind {
    CpuRead,
    TransferRead,

    StorageDescriptorRead,
};

struct Gen5StagingConsumer {
    Gen5CompleteUploadRange range;
    Gen5StagingConsumerKind kind{Gen5StagingConsumerKind::CpuRead};
};





struct Gen5UnusedSampledStagingProof {
    bool selected{};
    bool native_image{};
    bool retained_hit{};
    bool retained_image_owned{};
    bool same_device{};
    bool full_fresh_source_compared{};
    bool guest_read{};
    bool guest_written{};
    bool guest_atomic{};
    bool color_only{};
    bool render_capture{};
    bool graphics_instrumentation{};
    bool image_input_observer{};
    bool depth_observer{};
    std::size_t guest_bytes{}, fresh_source_bytes{}, linear_bytes{};

    bool Admits(std::size_t bytes) const noexcept {
        return selected && native_image && retained_hit && retained_image_owned &&
            same_device && full_fresh_source_compared && guest_read &&
            !guest_written && !guest_atomic && color_only && !render_capture &&
            !graphics_instrumentation && !image_input_observer && !depth_observer &&
            bytes && guest_bytes && fresh_source_bytes == guest_bytes && linear_bytes == bytes;
    }
};












class Gen5ConsumedStagingPlan {
    struct Producer {
        Gen5CompleteUploadRange range;
        Gen5StagingSpanState state{Gen5StagingSpanState::Pending};
        unsigned consumers{};
    };
    static constexpr unsigned Cpu = 1u, Transfer = 2u, Storage = 4u;
    std::vector<Producer> producers_;
    std::size_t mapped_bytes_{}, consumer_count_{};
    bool initialized_{}, optimize_{};

    static bool Valid(Gen5CompleteUploadRange r, std::size_t bound) noexcept {
        return r.bytes && r.offset <= bound && r.bytes <= bound - r.offset;
    }

    static bool Overlaps(Gen5CompleteUploadRange a, Gen5CompleteUploadRange b) noexcept {
        return a.offset < b.offset + b.bytes && b.offset < a.offset + a.bytes;
    }
    static unsigned ConsumerBit(Gen5StagingConsumerKind kind) noexcept {
        switch (kind) {
        case Gen5StagingConsumerKind::CpuRead: return Cpu;
        case Gen5StagingConsumerKind::TransferRead: return Transfer;
        case Gen5StagingConsumerKind::StorageDescriptorRead: return Storage;
        }
        return 0;
    }
    Producer* Find(Gen5CompleteUploadRange range) noexcept {
        for (auto& p : producers_)
            if (p.range.offset == range.offset && p.range.bytes == range.bytes) return &p;
        return nullptr;
    }
public:
    static constexpr std::size_t MaxProducers = 256u, MaxConsumers = 1024u;
    Gen5ConsumedStagingPlan() = default;
    Gen5ConsumedStagingPlan(const Gen5ConsumedStagingPlan&) = delete;
    Gen5ConsumedStagingPlan& operator=(const Gen5ConsumedStagingPlan&) = delete;





    bool Initialize(std::span<std::uint8_t> destination, std::size_t payload_bytes,
            std::span<const Gen5CompleteUploadRange> producer_ranges,
            std::span<const Gen5StagingConsumer> consumers, bool optimize) noexcept {
        if (initialized_ || payload_bytes > destination.size() ||
                producer_ranges.size() > MaxProducers || consumers.size() > MaxConsumers)
            return false;
        std::size_t end{};
        for (auto r : producer_ranges) {
            if (!Valid(r, payload_bytes) || r.offset < end) return false;
            end = r.offset + r.bytes;
        }
        for (auto c : consumers)
            if (!ConsumerBit(c.kind) || !Valid(c.range, destination.size())) return false;
        std::vector<Producer> pending;
        try {
            pending.reserve(producer_ranges.size());
            for (auto r : producer_ranges) pending.push_back({r});
        } catch (const std::bad_alloc&) {
            return false;
        }
        for (auto c : consumers) for (auto& p : pending)
            if (Overlaps(c.range, p.range)) p.consumers |= ConsumerBit(c.kind);


        if (!optimize) {
            if (!destination.empty()) std::memset(destination.data(), 0, destination.size());
        } else {
            end = 0;
            for (auto r : producer_ranges) {
                if (r.offset > end) std::memset(destination.data() + end, 0, r.offset - end);
                end = r.offset + r.bytes;
            }
            if (destination.size() > end)
                std::memset(destination.data() + end, 0, destination.size() - end);
        }
        producers_.swap(pending);
        mapped_bytes_ = destination.size();
        consumer_count_ = consumers.size();
        optimize_ = optimize;
        initialized_ = true;
        return true;
    }







    bool RequireConsumer(Gen5CompleteUploadRange range, Gen5StagingConsumerKind kind) noexcept {
        const auto bit = ConsumerBit(kind);
        if (!initialized_ || !bit || !Valid(range, mapped_bytes_) ||
                consumer_count_ == MaxConsumers) return false;
        for (const auto& p : producers_) {
            if (!Overlaps(range, p.range)) continue;
            if (p.state == Gen5StagingSpanState::UnusedNoConsumers ||
                    ((bit & (Cpu | Storage)) &&
                     p.state == Gen5StagingSpanState::GpuComplete)) return false;
        }
        for (auto& p : producers_)
            if (Overlaps(range, p.range)) p.consumers |= bit;
        ++consumer_count_;
        return true;
    }



    bool CompleteCpu(Gen5CompleteUploadRange range) noexcept {
        auto* p = initialized_ ? Find(range) : nullptr;
        if (!p || p->state != Gen5StagingSpanState::Pending) return false;
        p->state = Gen5StagingSpanState::CpuComplete;
        return true;
    }







    bool RecordGpu(Gen5CompleteUploadRange range, std::uint32_t words,
            bool transfer_barrier_recorded) noexcept {
        auto* p = initialized_ ? Find(range) : nullptr;
        if (!p || p->state != Gen5StagingSpanState::Pending || (p->consumers & (Cpu | Storage)) ||
                !transfer_barrier_recorded || range.offset % 4u || range.bytes % 4u ||
                std::uint64_t(words) * 4u != range.bytes) return false;
        p->state = Gen5StagingSpanState::GpuComplete;
        return true;
    }

    bool DeclareUnused(Gen5CompleteUploadRange range,
            const Gen5UnusedSampledStagingProof& proof) noexcept {
        auto* p = initialized_ ? Find(range) : nullptr;
        if (!p || !optimize_ || p->state != Gen5StagingSpanState::Pending ||
                p->consumers || !proof.Admits(range.bytes)) return false;
        p->state = Gen5StagingSpanState::UnusedNoConsumers;
        return true;
    }




    bool CpuInitializationComplete(Gen5CompleteUploadRange range) const noexcept {
        if (!initialized_ || !Valid(range, mapped_bytes_)) return false;
        for (const auto& p : producers_)
            if (Overlaps(range, p.range) && p.state != Gen5StagingSpanState::CpuComplete)
                return false;
        return true;
    }

    bool ReadyForTransfer() const noexcept {
        return initialized_ && std::all_of(producers_.begin(), producers_.end(),
            [](const auto& p) { return p.state != Gen5StagingSpanState::Pending; });
    }

    std::optional<Gen5StagingSpanState> State(Gen5CompleteUploadRange range) const noexcept {
        if (initialized_) for (const auto& p : producers_)
            if (p.range.offset == range.offset && p.range.bytes == range.bytes) return p.state;
        return std::nullopt;
    }
};
}

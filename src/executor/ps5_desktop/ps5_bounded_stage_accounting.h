// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#if defined(LSX4_PS5_DESKTOP_PATH)

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <type_traits>
#include <utility>

namespace Lsx4::Ps5Desktop {





enum class Ps5StageKey : std::uint32_t {
    Dcb, Acb, Graphics, ShaderResolve, ComputeImages, ComputeBuffers, Flip,
    QueueSubmit, TimelineRetire, QueueIdleRetire, DeviceIdleRetire,
    SubmitRetire, DeferredDrain, FenceRetire, PendingPublication,
    Draw, DrawSnapshotState, DrawPipeline, DrawRecord, DrawSubmitRetire,
    DrawPublish, DrawCleanup,
    PrepValidate, PrepMetadata, PrepGuestBuffers, PrepImagesAttachments, PrepVulkanState,
    BackendImagesSamplers, BackendProgramBuffers, BackendLayoutsModules,
    BackendVertexFetch, BackendRasterState,
    PublicationPrepare, PublicationSubmitRetire, PublicationFreshRead,
    PublicationMergeRetile, PublicationCanonicalWrite,
    GuestReadAll, GuestWriteAll,
    RuntimeMetadataAdmission, GpuCopyAdmission,
    Count,
};





struct Ps5StageStamp {
    std::uint64_t wall_ns{}, thread_cpu_ns{}, thread_identity{};
    bool valid{};
};

struct Ps5StageTotals {



    std::uint64_t admitted{}, closed{}, completed{}, open{}, late{};
    std::uint64_t invalid_clock{}, wrong_thread{}, abandoned{};
    std::uint64_t wall_ns{}, thread_cpu_ns{}, max_wall_ns{}, max_thread_cpu_ns{};
};

class Ps5BoundedStageAccounting {
public:
    static constexpr std::uint64_t WindowNs = UINT64_C(8000000000);
    static constexpr std::uint64_t MaxAdmissions = UINT64_C(1048576);


    static constexpr std::uint64_t MaxSpanNs = UINT64_MAX / MaxAdmissions;
    static constexpr std::size_t KeyCount = static_cast<std::size_t>(Ps5StageKey::Count);
    enum class Phase : std::uint32_t { Idle, Initializing, Armed, Closed };
    enum class CloseReason : std::uint32_t { None, Deadline, Explicit, Capacity };

    struct Snapshot {
        Phase phase{};
        CloseReason reason{};
        std::uint64_t start_ns{}, deadline_ns{}, admission_closed_ns{};
        std::uint64_t admissions{}, open_or_reserving{};
        std::uint64_t invalid_starts{}, invalid_parents{}, capacity_refusals{};


        bool settled{};
        std::array<Ps5StageTotals, KeyCount> keys{};
    };

    class Token {
        friend class Ps5BoundedStageAccounting;
        Ps5BoundedStageAccounting* owner_{};
        Ps5StageKey key_{};
        Ps5StageStamp start_{};
        bool active_{};
        Token(Ps5BoundedStageAccounting& owner, Ps5StageKey key, Ps5StageStamp start) noexcept
            : owner_(&owner), key_(key), start_(start), active_(true) {}
        void Take(Token& other) noexcept {
            owner_ = other.owner_; key_ = other.key_; start_ = other.start_;
            active_ = std::exchange(other.active_, false);
        }
    public:
        Token() noexcept = default;
        Token(const Token&) = delete;
        Token& operator=(const Token&) = delete;
        Token(Token&& other) noexcept { Take(other); }
        Token& operator=(Token&& other) noexcept {
            if (this != &other) {
                if (active_) owner_->Abandon(*this);
                Take(other);
            }
            return *this;
        }
        ~Token() { if (active_) owner_->Abandon(*this); }
        explicit operator bool() const noexcept { return active_; }
        Ps5StageKey Key() const noexcept { return key_; }
    };









    template<class Clock> class Scope {
        static_assert(noexcept(Clock::Read()));
        Ps5BoundedStageAccounting* owner_{};
        Token token_;
    public:
        Scope(Ps5BoundedStageAccounting& owner, Ps5StageKey key,
                const Token* parent = nullptr) noexcept : owner_(&owner) {
            if (owner.MayBegin()) token_ = owner.Begin(key, Clock::Read(), parent);
        }
        Scope(const Scope&) = delete;
        Scope& operator=(const Scope&) = delete;
        Scope(Scope&& other) noexcept : owner_(other.owner_), token_(std::move(other.token_)) {}
        Scope& operator=(Scope&&) = delete;
        ~Scope() { (void)Finish(); }
        const Token& Receipt() const noexcept { return token_; }
        bool Finish() noexcept {
            return token_ ? owner_->End(token_, Clock::Read()) : false;
        }
    };

private:
    struct Slot {
        std::atomic<std::uint64_t> admitted{}, closed{}, completed{}, open{}, late{};
        std::atomic<std::uint64_t> invalid_clock{}, wrong_thread{}, abandoned{};
        std::atomic<std::uint64_t> wall_ns{}, thread_cpu_ns{}, max_wall_ns{}, max_thread_cpu_ns{};
    };
    static_assert(std::atomic<std::uint64_t>::is_always_lock_free);
    static_assert(std::is_standard_layout_v<Slot> && std::is_trivially_destructible_v<Slot>);
    static constexpr std::uint64_t ClosedBit = UINT64_C(1) << 63u;
    std::atomic<Phase> phase_{Phase::Idle};
    std::atomic<CloseReason> reason_{CloseReason::None};
    std::uint64_t start_ns_{}, deadline_ns_{};
    std::atomic<std::uint64_t> admission_closed_ns_{};


    std::atomic<std::uint64_t> gate_{ClosedBit};
    std::atomic<std::uint64_t> admissions_{};
    std::atomic<std::uint64_t> invalid_starts_{}, invalid_parents_{}, capacity_refusals_{};
    std::array<Slot, KeyCount> keys_{};

    static bool ValidKey(Ps5StageKey key) noexcept {
        return static_cast<std::size_t>(key) < KeyCount;
    }
    bool Reserve() noexcept {
        auto gate = gate_.load(std::memory_order_acquire);
        while (!(gate & ClosedBit)) {
            if (gate >= MaxAdmissions + 1u) return false;
            if (gate_.compare_exchange_weak(gate, gate + 1u,
                    std::memory_order_acq_rel, std::memory_order_acquire)) return true;
        }
        return false;
    }
    void ReleaseReservation() noexcept { gate_.fetch_sub(1u, std::memory_order_release); }
    static void Maximum(std::atomic<std::uint64_t>& target, std::uint64_t value) noexcept {
        auto old = target.load(std::memory_order_relaxed);
        while (old < value && !target.compare_exchange_weak(old, value, std::memory_order_relaxed)) {}
    }
    void Close(std::uint64_t now, CloseReason reason) noexcept {

        auto expected = CloseReason::None;
        if (reason_.compare_exchange_strong(expected, reason, std::memory_order_acq_rel)) {
            admission_closed_ns_.store(now < deadline_ns_ ? now : deadline_ns_, std::memory_order_release);
            gate_.fetch_or(ClosedBit, std::memory_order_acq_rel);
            phase_.store(Phase::Closed, std::memory_order_release);
        } else {


        }
    }
    void Closed(Token& token) noexcept {
        auto& slot = keys_[static_cast<std::size_t>(token.key_)];
        slot.closed.fetch_add(1u, std::memory_order_relaxed);
        slot.open.fetch_sub(1u, std::memory_order_relaxed);
        token.active_ = false;
        ReleaseReservation();
    }
    void Abandon(Token& token) noexcept {
        keys_[static_cast<std::size_t>(token.key_)].abandoned.fetch_add(1u, std::memory_order_relaxed);
        Closed(token);
    }

public:
    Ps5BoundedStageAccounting() noexcept = default;
    Ps5BoundedStageAccounting(const Ps5BoundedStageAccounting&) = delete;
    Ps5BoundedStageAccounting& operator=(const Ps5BoundedStageAccounting&) = delete;




    bool Arm(bool selected, std::uint64_t monotonic_now) noexcept {
        if (!selected || monotonic_now > UINT64_MAX - WindowNs) return false;
        auto expected = Phase::Idle;
        if (!phase_.compare_exchange_strong(expected, Phase::Initializing, std::memory_order_acq_rel)) return false;
        start_ns_ = monotonic_now; deadline_ns_ = monotonic_now + WindowNs;
        admission_closed_ns_.store(deadline_ns_, std::memory_order_relaxed);
        gate_.store(0u, std::memory_order_release);
        phase_.store(Phase::Armed, std::memory_order_release);
        return true;
    }
    bool MayBegin() const noexcept { return phase_.load(std::memory_order_acquire) == Phase::Armed; }
    bool Stop(std::uint64_t monotonic_now) noexcept {
        if (!MayBegin() || monotonic_now < start_ns_) return false;
        Close(monotonic_now, monotonic_now >= deadline_ns_ ? CloseReason::Deadline : CloseReason::Explicit);
        return true;
    }

    Token Begin(Ps5StageKey key, Ps5StageStamp start, const Token* parent = nullptr) noexcept {
        if (!MayBegin() || !Reserve()) return {};
        if (!ValidKey(key) || !start.valid || !start.thread_identity || start.wall_ns < start_ns_) {
            invalid_starts_.fetch_add(1u, std::memory_order_relaxed); ReleaseReservation(); return {};
        }
        if (start.wall_ns >= deadline_ns_) {
            Close(start.wall_ns, CloseReason::Deadline); ReleaseReservation(); return {};
        }
        if (parent && (!parent->active_ || parent->owner_ != this ||
                parent->start_.thread_identity != start.thread_identity || parent->start_.wall_ns > start.wall_ns ||
                parent->start_.thread_cpu_ns > start.thread_cpu_ns)) {
            invalid_parents_.fetch_add(1u, std::memory_order_relaxed); ReleaseReservation(); return {};
        }
        auto admitted = admissions_.load(std::memory_order_relaxed);
        while (admitted < MaxAdmissions && !admissions_.compare_exchange_weak(admitted, admitted + 1u,
                std::memory_order_relaxed)) {}
        if (admitted >= MaxAdmissions) {
            capacity_refusals_.fetch_add(1u, std::memory_order_relaxed);
            Close(start.wall_ns, CloseReason::Capacity); ReleaseReservation(); return {};
        }
        auto& slot = keys_[static_cast<std::size_t>(key)];
        slot.admitted.fetch_add(1u, std::memory_order_relaxed);
        slot.open.fetch_add(1u, std::memory_order_relaxed);
        return Token(*this, key, start);
    }

    bool End(Token& token, Ps5StageStamp end) noexcept {
        if (!token.active_ || token.owner_ != this) return false;
        auto& slot = keys_[static_cast<std::size_t>(token.key_)];
        const auto& start = token.start_;
        bool valid = end.valid && end.wall_ns >= start.wall_ns && end.thread_cpu_ns >= start.thread_cpu_ns;
        if (end.thread_identity != start.thread_identity) {
            slot.wrong_thread.fetch_add(1u, std::memory_order_relaxed); valid = false;
        }
        if (valid) valid = end.wall_ns - start.wall_ns <= MaxSpanNs &&
            end.thread_cpu_ns - start.thread_cpu_ns <= MaxSpanNs;
        if (valid) {
            const auto wall = end.wall_ns - start.wall_ns, cpu = end.thread_cpu_ns - start.thread_cpu_ns;
            slot.wall_ns.fetch_add(wall, std::memory_order_relaxed);
            slot.thread_cpu_ns.fetch_add(cpu, std::memory_order_relaxed);
            Maximum(slot.max_wall_ns, wall); Maximum(slot.max_thread_cpu_ns, cpu);
            slot.completed.fetch_add(1u, std::memory_order_relaxed);
            if (end.wall_ns > admission_closed_ns_.load(std::memory_order_acquire))
                slot.late.fetch_add(1u, std::memory_order_relaxed);
        } else slot.invalid_clock.fetch_add(1u, std::memory_order_relaxed);
        Closed(token);
        return valid;
    }

    Snapshot Read() const noexcept {
        Snapshot result;
        result.phase = phase_.load(std::memory_order_acquire);
        if (result.phase == Phase::Idle || result.phase == Phase::Initializing) return result;
        const auto gate = gate_.load(std::memory_order_acquire);
        result.reason = reason_.load(std::memory_order_acquire);
        result.start_ns = start_ns_; result.deadline_ns = deadline_ns_;
        result.admission_closed_ns = admission_closed_ns_.load(std::memory_order_acquire);
        result.admissions = admissions_.load(std::memory_order_relaxed);
        result.open_or_reserving = gate & ~ClosedBit;
        result.settled = result.phase == Phase::Closed &&
            (gate & ClosedBit) && result.open_or_reserving == 0u;
        result.invalid_starts = invalid_starts_.load(std::memory_order_relaxed);
        result.invalid_parents = invalid_parents_.load(std::memory_order_relaxed);
        result.capacity_refusals = capacity_refusals_.load(std::memory_order_relaxed);
        for (std::size_t i = 0; i < KeyCount; ++i) {
            const auto& slot = keys_[i]; auto& out = result.keys[i];
#define LSX4_PS5_STAGE_LOAD(name) out.name = slot.name.load(std::memory_order_relaxed)
            LSX4_PS5_STAGE_LOAD(admitted); LSX4_PS5_STAGE_LOAD(closed); LSX4_PS5_STAGE_LOAD(completed);
            LSX4_PS5_STAGE_LOAD(open); LSX4_PS5_STAGE_LOAD(late); LSX4_PS5_STAGE_LOAD(invalid_clock);
            LSX4_PS5_STAGE_LOAD(wrong_thread); LSX4_PS5_STAGE_LOAD(abandoned); LSX4_PS5_STAGE_LOAD(wall_ns);
            LSX4_PS5_STAGE_LOAD(thread_cpu_ns); LSX4_PS5_STAGE_LOAD(max_wall_ns); LSX4_PS5_STAGE_LOAD(max_thread_cpu_ns);
#undef LSX4_PS5_STAGE_LOAD
        }


        return result;
    }
};

static_assert(std::is_trivially_copyable_v<Ps5StageTotals> &&
              std::is_trivially_copyable_v<Ps5BoundedStageAccounting::Snapshot>);
static_assert(sizeof(Ps5BoundedStageAccounting) <= 4096u &&
              sizeof(Ps5BoundedStageAccounting::Snapshot) <= 4096u);

}
#endif                         

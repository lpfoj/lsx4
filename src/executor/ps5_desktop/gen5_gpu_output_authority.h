// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <algorithm>
#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <span>

namespace Lsx4::Ps5Desktop {










class Gen5GpuOutputAuthority {
public:
    static constexpr std::size_t MaxAliases = 64;
    static constexpr std::uint32_t Read = 1, Write = 2, Execute = 4;
    enum class Phase : std::uint32_t {
        Empty, Arming, ArmingCancelled, Prepared, CancelRequested,
        GpuOwned, PublishRequested, Publishing, Released, Failed, Revoked,
        Replacing, ReplacementRequested,
        CpuReadable, CpuWriteRequested
    };




    struct View {
        std::uint64_t address{}, bytes{}, physical{}, physical_owner{};
        std::uint32_t protection{};
        bool host_exposed{};
    };
    struct Range {
        std::uint64_t address{}, bytes{}, physical{}, physical_owner{};
        bool operator==(const Range&) const = default;
    };
    struct Alias {
        std::uint64_t address{}, bytes{}; std::uint32_t protection{};
        bool operator==(const Alias&) const = default;
    };
    struct Backend {
        void* context{};

        bool (*protect)(void*, std::uint64_t, std::size_t, std::uint32_t) noexcept{};



        bool (*notify)(void*) noexcept{};
        bool (*wait)(void*, const std::atomic<Phase>*, Phase) noexcept{};
        void (*wake_waiters)(void*, const std::atomic<Phase>*) noexcept{};
    };
    enum class ArmResult { Ready, Refused, RestoreFailed };
    struct Publication {
        bool gpu_retired{};
        bool canonical_complete{};
    };
    Gen5GpuOutputAuthority() = default;
    Gen5GpuOutputAuthority(const Gen5GpuOutputAuthority&) = delete;


    Phase State() const noexcept { return phase_.load(std::memory_order_seq_cst); }
    bool CanonicalReleased() const noexcept {
        const auto state = State();
        return (state == Phase::Empty || state == Phase::Released) && readers_.load() == 0;
    }
    std::span<const Alias> Aliases() const noexcept { return {aliases_.data(), count_}; }
    const Range& PhysicalRange() const noexcept { return range_; }



    static bool CanArmTopology(Range range, std::span<const View> inventory,
                               std::size_t page) noexcept {
        std::array<Alias, MaxAliases> aliases{};
        std::size_t count{};
        return InspectTopology(range, inventory, page, aliases, count);
    }





    ArmResult Arm(Range range, std::span<const View> complete_inventory,
                  std::size_t page_size, Backend backend, bool retain_after_cpu_read = false) noexcept {
        const auto previous = State();
        if ((previous != Phase::Empty && previous != Phase::Released) || !backend.protect || !backend.notify ||
                !backend.wait || !backend.wake_waiters)
            return ArmResult::Refused;
        std::array<Alias, MaxAliases> next{};
        std::size_t count = 0;
        if (!InspectTopology(range, complete_inventory, page_size, next, count)) return ArmResult::Refused;
        if (previous == Phase::Released) {




            if (range != range_ || count != count_ || backend.context != backend_.context ||
                    backend.protect != backend_.protect || backend.notify != backend_.notify ||
                    backend.wait != backend_.wait || backend.wake_waiters != backend_.wake_waiters)
                return ArmResult::Refused;
            for (std::size_t i = 0; i < count; ++i) if (next[i] != aliases_[i]) return ArmResult::Refused;
        } else {
            range_ = range; aliases_ = next; count_ = count; backend_ = backend;
        }
        retain_after_cpu_read_ = retain_after_cpu_read;
        phase_.store(Phase::Arming, std::memory_order_seq_cst);
        bool protected_all = true;
        for (const auto& alias : Aliases())
            if (alias.protection && !backend_.protect(backend_.context, alias.address, alias.bytes, 0)) {
                protected_all = false; break;
            }
        auto expected = Phase::Arming;
        if (protected_all && phase_.compare_exchange_strong(expected, Phase::Prepared))
            return ArmResult::Ready;


        return Restore() ? ArmResult::Refused : ArmResult::RestoreFailed;
    }




    bool Commit() noexcept {
        auto expected = Phase::Prepared;
        return phase_.compare_exchange_strong(expected, Phase::GpuOwned);
    }



    bool BeginReplacement() noexcept {
        auto expected = Phase::GpuOwned;
        return phase_.compare_exchange_strong(expected, Phase::Replacing);
    }






    bool BeginQueuedReplacement() noexcept {
        auto expected = Phase::GpuOwned;
        return phase_.compare_exchange_strong(expected, Phase::Replacing);
    }





    bool BeginCpuReadableQueuedReplacement() noexcept {
        if (!retain_after_cpu_read_) return false;
        auto expected = Phase::CpuReadable;
        if (!phase_.compare_exchange_strong(expected, Phase::Replacing)) return false;
        for (const auto& alias : Aliases())
            if (alias.protection && !backend_.protect(backend_.context, alias.address, alias.bytes, 0)) {
                phase_.store(Phase::Failed);
                backend_.wake_waiters(backend_.context, &phase_);
                return false;
            }
        return true;
    }
    bool MatchesReplacementTopology(Range range, std::span<const View> inventory,
                                    std::size_t page) const noexcept {
        if (range != range_ || (page != 4096 && page != 16384) ||
                (range.address | range.bytes | range.physical) % page) return false;
        std::size_t count{}; bool covered{};
        for (std::size_t i = 0; i < inventory.size(); ++i) {
            const auto& v = inventory[i];
            if (!Span(v.address, v.bytes) || !Span(v.physical, v.bytes) || !v.physical_owner ||
                    (v.address | v.bytes | v.physical) % page || (v.protection & ~7u)) return false;
            for (std::size_t j = 0; j < i; ++j)
                if (Overlap(v.address, v.bytes, inventory[j].address, inventory[j].bytes)) return false;
            if (v.physical_owner != range.physical_owner ||
                    !Overlap(v.physical, v.bytes, range.physical, range.bytes)) continue;
            if (v.host_exposed || (v.protection & Execute)) return false;
            const auto begin = v.physical > range.physical ? v.physical : range.physical;
            const auto end = v.physical + v.bytes < range.physical + range.bytes
                ? v.physical + v.bytes : range.physical + range.bytes;
            if (count == count_ || aliases_[count++] !=
                    Alias{v.address + begin - v.physical, end - begin, v.protection}) return false;
            covered |= range.address >= v.address && range.bytes <= v.bytes &&
                range.address - v.address <= v.bytes - range.bytes &&
                v.physical + range.address - v.address == range.physical;
        }
        return covered && count == count_;
    }
    bool CommitReplacement() noexcept {
        auto expected = Phase::Replacing;
        if (phase_.compare_exchange_strong(expected, Phase::GpuOwned)) {
            backend_.wake_waiters(backend_.context, &phase_);
            return true;
        }
        if (expected != Phase::ReplacementRequested ||
                !phase_.compare_exchange_strong(expected, Phase::PublishRequested)) return false;
        const bool notified = backend_.notify(backend_.context);
        if (!notified) phase_.store(Phase::Failed);
        backend_.wake_waiters(backend_.context, &phase_);
        return notified;
    }
    bool CancelUnsubmitted() noexcept {
        const auto state = State();
        if (state != Phase::Prepared && state != Phase::CancelRequested) return false;
        return Restore();
    }



    bool HandleCpuFault(std::uint64_t address, bool write) noexcept {
        readers_.fetch_add(1, std::memory_order_seq_cst);
        const auto leave = [&](bool result) {
            readers_.fetch_sub(1, std::memory_order_seq_cst); return result;
        };
        auto state = State();
        if (state == Phase::Empty) return leave(false);
        bool admitted = false;
        for (const auto& alias : Aliases())
            if (address >= alias.address && address - alias.address < alias.bytes &&
                    (alias.protection & (write ? Write : Read))) { admitted = true; break; }
        if (!admitted) return leave(false);
        for (;;) {
            if (state == Phase::Released) return leave(true);
            if (state == Phase::CpuReadable && !write) return leave(true);
            if (state == Phase::Failed || state == Phase::Empty || state == Phase::Revoked) return leave(false);
            const auto request = state == Phase::Arming ? Phase::ArmingCancelled
                : state == Phase::Prepared ? Phase::CancelRequested
                : state == Phase::Replacing ? Phase::ReplacementRequested
                : state == Phase::GpuOwned ? Phase::PublishRequested
                : state == Phase::CpuReadable ? Phase::CpuWriteRequested : state;
            if (request != state) {
                if (!phase_.compare_exchange_weak(state, request)) continue;
                state = request;


                if (state != Phase::ArmingCancelled && state != Phase::ReplacementRequested &&
                        !backend_.notify(backend_.context))
                    return leave(false);
            }
            if (!backend_.wait(backend_.context, &phase_, state)) return leave(false);
            state = State();
        }
    }




    bool RequestPublication() noexcept {
        auto expected = Phase::GpuOwned;
        if (!phase_.compare_exchange_strong(expected, Phase::PublishRequested)) return true;
        return backend_.notify(backend_.context);
    }






    bool AwaitRetainedReadPublication() const noexcept {
        if (!retain_after_cpu_read_) return false;
        for (auto state = State();;) {
            if (state == Phase::GpuOwned || state == Phase::CpuReadable) return true;
            if (state != Phase::PublishRequested && state != Phase::Publishing) return false;
            if (!backend_.wait(backend_.context, &phase_, state)) return false;
            state = State();
        }
    }




    bool RequestPublicationAndWait() noexcept {
        for (auto state = State();;) {
            if (state == Phase::Empty || state == Phase::Released || state == Phase::Revoked) return true;
            if (state == Phase::Failed) return false;
            const auto request = state == Phase::Arming ? Phase::ArmingCancelled
                : state == Phase::Prepared ? Phase::CancelRequested
                : state == Phase::Replacing ? Phase::ReplacementRequested
                : state == Phase::GpuOwned ? Phase::PublishRequested
                : state == Phase::CpuReadable ? Phase::CpuWriteRequested : state;
            if (request != state) {
                if (!phase_.compare_exchange_weak(state, request)) continue;
                state = request;
                if (state != Phase::ArmingCancelled && state != Phase::ReplacementRequested &&
                        !backend_.notify(backend_.context)) return false;
            }
            if (!backend_.wait(backend_.context, &phase_, state)) return false;
            state = State();
        }
    }



    bool ReleaseCpuReadable() noexcept {
        return State() == Phase::CpuWriteRequested && Restore();
    }





    bool ReleaseCanonicalReadVersionAndWait() noexcept {
        for (auto state = State();;) {
            if (state == Phase::Released || state == Phase::Revoked) return true;
            if (state == Phase::CpuReadable) {
                if (!phase_.compare_exchange_weak(state, Phase::CpuWriteRequested)) continue;
                state = Phase::CpuWriteRequested;
                if (!backend_.notify(backend_.context)) return false;
            }
            if (state != Phase::CpuWriteRequested) return false;
            if (!backend_.wait(backend_.context, &phase_, state)) return false;
            state = State();
        }
    }





    bool RevokeReleasedTopology() noexcept {
        auto expected = Phase::Released;
        return phase_.compare_exchange_strong(expected, Phase::Revoked) || expected == Phase::Revoked;
    }




    bool FailUnpublished() noexcept {
        auto state = State();
        if (state != Phase::GpuOwned && state != Phase::PublishRequested &&
                state != Phase::CpuReadable && state != Phase::CpuWriteRequested) return false;
        while (!phase_.compare_exchange_weak(state, Phase::Failed)) {
            if (state != Phase::GpuOwned && state != Phase::PublishRequested &&
                    state != Phase::CpuReadable && state != Phase::CpuWriteRequested) return false;
        }
        backend_.wake_waiters(backend_.context, &phase_);
        return true;
    }




    template<class Publish>
    bool Materialize(Publish&& publish) noexcept {
        auto state = State();
        if (state == Phase::Released) return true;
        if (state == Phase::Prepared || state == Phase::CancelRequested) return CancelUnsubmitted();
        if (state != Phase::GpuOwned && state != Phase::PublishRequested) return false;
        if (!phase_.compare_exchange_strong(state, Phase::Publishing)) {


            if (state != Phase::PublishRequested ||
                    !phase_.compare_exchange_strong(state, Phase::Publishing)) return false;
        }
        const Publication result = publish();
        if (!result.gpu_retired || !result.canonical_complete) {
            phase_.store(Phase::Failed);
            backend_.wake_waiters(backend_.context, &phase_);
            return false;
        }
        if (!retain_after_cpu_read_) return Restore();
        bool ok = true;
        for (const auto& alias : Aliases())
            ok = backend_.protect(backend_.context, alias.address, alias.bytes,
                alias.protection & ~Write) && ok;
        phase_.store(ok ? Phase::CpuReadable : Phase::Failed, std::memory_order_seq_cst);
        backend_.wake_waiters(backend_.context, &phase_);
        return ok;
    }




    bool ResetAfterGuestQuiescence() noexcept {
        if (State() != Phase::Released && State() != Phase::Revoked) return State() == Phase::Empty;
        if (readers_.load(std::memory_order_seq_cst)) return false;
        phase_.store(Phase::Empty, std::memory_order_seq_cst);
        count_ = 0; range_ = {}; backend_ = {};
        return true;
    }




    bool AbandonRetiredAfterGuestQuiescence() noexcept {
        if (readers_.load(std::memory_order_seq_cst)) return false;
        const auto state = State();
        if (state == Phase::Empty) return true;
        if (state == Phase::Arming || state == Phase::ArmingCancelled || state == Phase::Publishing ||
                state == Phase::Replacing || state == Phase::ReplacementRequested) return false;
        if (state != Phase::Released && state != Phase::Revoked && !Restore()) return false;
        return ResetAfterGuestQuiescence();
    }
private:
    static bool InspectTopology(Range range, std::span<const View> inventory, std::size_t page,
                                std::array<Alias, MaxAliases>& next, std::size_t& count) noexcept {
        if ((page != 4096 && page != 16384) || !Span(range.address,range.bytes) ||
                !Span(range.physical,range.bytes) || !range.physical_owner ||
                (range.address | range.bytes | range.physical) % page) return false;
        count=0; bool covered=false;
        for (std::size_t i=0;i<inventory.size();++i) {
            const auto& v=inventory[i];
            if (!Span(v.address,v.bytes) || !Span(v.physical,v.bytes) || !v.physical_owner ||
                    (v.address | v.bytes | v.physical) % page || (v.protection & ~7u)) return false;
            for (std::size_t j=0;j<i;++j)
                if (Overlap(v.address,v.bytes,inventory[j].address,inventory[j].bytes)) return false;
            if (v.physical_owner != range.physical_owner ||
                    !Overlap(v.physical,v.bytes,range.physical,range.bytes)) continue;
            if (v.host_exposed || (v.protection & Execute)) return false;
            const auto begin=std::max(v.physical,range.physical);
            const auto end=std::min(v.physical+v.bytes,range.physical+range.bytes);
            if (count==next.size()) return false;
            next[count++]={v.address+begin-v.physical,end-begin,v.protection};
            covered |= range.address>=v.address && range.bytes<=v.bytes &&
                range.address-v.address<=v.bytes-range.bytes &&
                v.physical+range.address-v.address==range.physical;
        }
        return covered && count;
    }
    static_assert(std::atomic<Phase>::is_always_lock_free);
    static_assert(std::atomic<std::uint32_t>::is_always_lock_free);
    static bool Span(std::uint64_t a, std::uint64_t n) noexcept { return n && a <= UINT64_MAX - n; }
    static bool Overlap(std::uint64_t a, std::uint64_t n, std::uint64_t b, std::uint64_t m) noexcept {
        return a < b + m && b < a + n;
    }
    bool Restore() noexcept {
        bool ok = true;
        for (const auto& alias : Aliases())
            ok = backend_.protect(backend_.context, alias.address, alias.bytes, alias.protection) && ok;
        phase_.store(ok ? Phase::Released : Phase::Failed, std::memory_order_seq_cst);
        backend_.wake_waiters(backend_.context, &phase_);
        return ok;
    }
    std::atomic<Phase> phase_{Phase::Empty};
    std::atomic<std::uint32_t> readers_{};
    Range range_{};
    std::array<Alias, MaxAliases> aliases_{};
    std::size_t count_{};
    Backend backend_{};
    bool retain_after_cpu_read_{};
};
}
#endif

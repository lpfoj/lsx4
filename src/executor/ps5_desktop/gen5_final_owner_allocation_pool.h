// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_frame_resource_budget.h"
#include <array>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <memory>
#include <mutex>
#include <type_traits>
#include <utility>

namespace Lsx4::Ps5Desktop {





template<class Key, class Resource, class Direct, std::size_t Capacity = 32,
         std::size_t ByteLimit = 64u * 1024u * 1024u, std::size_t StorageCapacity = Capacity>
class Gen5FinalOwnerAllocationPool {
    static_assert(Capacity > 0 && ByteLimit > 0 && StorageCapacity >= Capacity);
    static_assert(std::is_nothrow_invocable_v<Direct&, Resource&>);
    static_assert(std::is_nothrow_default_constructible_v<Resource>);
    static_assert(std::is_nothrow_move_constructible_v<Resource>);
    static_assert(std::is_nothrow_copy_constructible_v<Direct>);
    static_assert(std::is_nothrow_move_assignable_v<Resource>);
    static_assert(std::is_nothrow_copy_assignable_v<Key>);
public:
    struct Domain {
        std::uintptr_t device{};
        std::uint64_t generation{};
        bool operator==(const Domain&) const = default;
        bool Valid() const noexcept { return device && generation; }
    };
    struct Receipt {
        Domain domain;
        Key creation_key{};
        std::size_t allocation_bytes{};
        bool creation_admitted{};
    };
    struct Statistics {
        std::uint64_t requests{}, hits{}, returns{}, refusals{}, destroys{};
        std::size_t bytes{}, entries{};
        std::size_t byte_limit{}, entry_limit{};
        bool open{};
    };
private:
    struct State {
        struct Slot { Resource resource{}; Receipt receipt{}; Direct direct{}; bool occupied{}; };
        Domain domain;
        std::mutex mutex;
        std::array<Slot, StorageCapacity> slots{};
        std::size_t cursor{};
        Statistics stats{};
        State(Domain d, std::size_t entries, std::size_t bytes) noexcept : domain(d) {
            stats.open = true; stats.entry_limit = entries; stats.byte_limit = bytes;
        }
        bool Return(Resource& resource, const Receipt& receipt, Direct direct) noexcept {




            for (std::size_t attempt = 0; attempt <= stats.entry_limit; ++attempt) {
                Resource victim{}; Direct destroy{}; bool evicted{};
                try {
                    const std::lock_guard lock(mutex);
                    if (!stats.open || !(domain == receipt.domain) || !receipt.creation_admitted ||
                        !receipt.allocation_bytes || receipt.allocation_bytes > stats.byte_limit) {
                        ++stats.refusals; return false;
                    }
                    if (stats.entries < stats.entry_limit && stats.bytes <= stats.byte_limit - receipt.allocation_bytes) {
                        for (std::size_t i = 0; i < stats.entry_limit; ++i) {
                            const auto at = (cursor + i) % stats.entry_limit;
                            auto& slot = slots[at]; if (slot.occupied) continue;
                            slot.resource = std::exchange(resource, Resource{});
                            slot.receipt = receipt; slot.direct = direct; slot.occupied = true;
                            cursor = (at + 1u) % stats.entry_limit;
                            ++stats.entries; ++stats.returns; stats.bytes += receipt.allocation_bytes;
                            return true;
                        }
                    }
                    for (std::size_t i = 0; i < stats.entry_limit; ++i) {
                        const auto at = (cursor + i) % stats.entry_limit;
                        auto& slot = slots[at]; if (!slot.occupied) continue;
                        victim = std::exchange(slot.resource, Resource{}); destroy = slot.direct;
                        stats.bytes -= slot.receipt.allocation_bytes; --stats.entries; ++stats.destroys;
                        slot.receipt = {}; slot.occupied = false; cursor = (at + 1u) % stats.entry_limit;
                        evicted = true; break;
                    }
                } catch (...) { return false; }
                if (!evicted) return false;
                destroy(victim);


            }
            return false;
        }
        void Destroyed() noexcept {
            try { const std::lock_guard lock(mutex); ++stats.destroys; } catch (...) {}
        }
        void Close() noexcept {


            for (;;) {
                Resource resource{}; Direct direct{}; bool found{};
                try {
                    const std::lock_guard lock(mutex); stats.open = false;
                    for (auto& slot : slots) if (slot.occupied) {
                        resource = std::exchange(slot.resource, Resource{}); direct = slot.direct;
                        stats.bytes -= slot.receipt.allocation_bytes; --stats.entries; ++stats.destroys;
                        slot.receipt = {}; slot.occupied = false; found = true; break;
                    }
                } catch (...) { std::terminate(); }
                if (!found) return;
                direct(resource);
            }
        }
        ~State() noexcept { Close(); }
    };
    std::shared_ptr<State> state_;
    bool OpenWithLimits(Domain domain, std::size_t entries, std::size_t bytes) noexcept {
        if (!domain.Valid() || !entries || entries > StorageCapacity || !bytes) return false;
        if (state_) {
            const auto snapshot = Snapshot();
            if (snapshot.open) return domain == state_->domain &&
                snapshot.entry_limit == entries && snapshot.byte_limit == bytes;
        }
        try { state_ = std::make_shared<State>(domain, entries, bytes); return true; }
        catch (...) { return false; }
    }
public:


    class CacheDeleter {
        friend class Gen5FinalOwnerAllocationPool;
        std::shared_ptr<State> state_;
        Receipt receipt_{};
        Direct direct_{};
        CacheDeleter(std::shared_ptr<State> state, Receipt receipt, Direct direct) noexcept
            : state_(std::move(state)), receipt_(receipt), direct_(direct) {}
    public:
        CacheDeleter() noexcept = default;
        explicit CacheDeleter(Direct direct) noexcept : direct_(direct) {}
        void operator()(Resource& resource) const noexcept {
            if (state_ && state_->Return(resource, receipt_, direct_)) return;
            if (state_) state_->Destroyed();
            auto direct = direct_; direct(resource);
        }
    };
    Gen5FinalOwnerAllocationPool() noexcept = default;
    Gen5FinalOwnerAllocationPool(const Gen5FinalOwnerAllocationPool&) = delete;
    Gen5FinalOwnerAllocationPool& operator=(const Gen5FinalOwnerAllocationPool&) = delete;
    Gen5FinalOwnerAllocationPool(Gen5FinalOwnerAllocationPool&&) noexcept = default;
    Gen5FinalOwnerAllocationPool& operator=(Gen5FinalOwnerAllocationPool&& other) noexcept {
        if (this != &other) { Close(); state_ = std::move(other.state_); } return *this;
    }
    ~Gen5FinalOwnerAllocationPool() noexcept { Close(); }


    bool Open(Domain domain) noexcept {
        return OpenWithLimits(domain, Capacity, ByteLimit);
    }


    bool OpenWithIdleEntries(Domain domain, std::size_t entries) noexcept {
        return OpenWithLimits(domain, entries, ByteLimit);
    }


    bool Open(Domain domain, const Gen5FrameResourceBudget& policy) noexcept {
        if (!policy.Qualified() || StorageCapacity < Gen5FrameResourceBudget::QualifiedAllocationEntries)
            return Open(domain);
        return OpenWithLimits(domain, policy.AllocationEntries(), policy.AllocationBytes());
    }
    CacheDeleter MakeDeleter(Receipt receipt, Direct direct) const noexcept {
        return CacheDeleter(state_, receipt, direct);
    }
    bool Take(Domain domain, const Key& key, std::size_t maximum_bytes, Resource& output) noexcept {
        if (!state_) return false;
        try {
            const std::lock_guard lock(state_->mutex); ++state_->stats.requests;
            if (!state_->stats.open || !(state_->domain == domain)) return false;
            for (std::size_t i=0;i<state_->stats.entry_limit;++i) {
                auto& slot=state_->slots[i];
                if (slot.occupied && slot.receipt.creation_key == key &&
                    slot.receipt.allocation_bytes <= maximum_bytes) {
                output = std::exchange(slot.resource, Resource{});
                state_->stats.bytes -= slot.receipt.allocation_bytes; --state_->stats.entries;
                slot.receipt = {}; slot.occupied = false; ++state_->stats.hits; return true;
            }
            }
        } catch (...) {}
        return false;
    }
    Statistics Snapshot() const noexcept {
        if (!state_) return {};
        try { const std::lock_guard lock(state_->mutex); return state_->stats; } catch (...) { return {}; }
    }
    void Close() noexcept { if (state_) state_->Close(); }
};
}
#endif

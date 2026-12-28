// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <memory>
#include <mutex>
#include <type_traits>
#include <utility>

namespace Lsx4::Ps5Desktop {

struct Gen5CpuLinearAllocationDomainKey {
    std::uintptr_t device{};
    std::uint64_t generation{}, usage{};
    bool operator==(const Gen5CpuLinearAllocationDomainKey&) const = default;
    bool Valid() const noexcept { return device && generation && usage; }
};




struct Gen5CpuLinearAllocationReceipt {
    Gen5CpuLinearAllocationDomainKey owner;
    std::size_t buffer_bytes{}, allocation_bytes{};
    bool exclusive_plain_ci{}, host_visible_coherent{}, transfer_src_only{}, mapped_and_bound{};
    bool Valid() const noexcept {
        return owner.Valid() && buffer_bytes && allocation_bytes >= buffer_bytes &&
            exclusive_plain_ci && host_visible_coherent && transfer_src_only && mapped_and_bound;
    }
};













template<class Resource, class DirectDeleter>
class Gen5CpuLinearAllocationPool {
    static_assert(std::is_nothrow_default_constructible_v<Resource> &&
        std::is_nothrow_move_constructible_v<Resource> &&
        std::is_nothrow_move_assignable_v<Resource> && std::is_nothrow_destructible_v<Resource>);
    static_assert(std::is_nothrow_default_constructible_v<DirectDeleter> &&
        std::is_nothrow_copy_constructible_v<DirectDeleter> &&
        std::is_nothrow_move_constructible_v<DirectDeleter> &&
        std::is_nothrow_move_assignable_v<DirectDeleter> &&
        std::is_nothrow_destructible_v<DirectDeleter> &&
        std::is_nothrow_invocable_v<DirectDeleter&, Resource&>);
public:
    using DomainKey = Gen5CpuLinearAllocationDomainKey;
    using Receipt = Gen5CpuLinearAllocationReceipt;
    static constexpr std::size_t MaxEntries = 32u;
    static constexpr std::size_t MaxPooledBytes = 32u * 1024u * 1024u;
    struct Statistics {
        std::uint64_t requests{}, hits{}, returns{}, refusals{}, direct_destroys{};
        std::size_t pooled_bytes{}, entries{};
        bool open{};
    };

private:
    struct State {
        struct Slot { Resource resource{}; Receipt receipt{}; DirectDeleter direct{}; bool occupied{}; };
        const DomainKey key;
        const DirectDeleter direct;
        std::mutex mutex;
        std::array<Slot, MaxEntries> slots{};
        Statistics stats{};
        State(DomainKey key_, DirectDeleter direct_) noexcept : key(key_), direct(std::move(direct_)) {
            stats.open = true;
        }


        bool Return(Resource& resource, const Receipt& receipt, DirectDeleter actual_direct) noexcept {
            try {
                const std::lock_guard lock(mutex);
                if (!stats.open || !(receipt.owner == key) || !receipt.Valid() ||
                        receipt.allocation_bytes > MaxPooledBytes || stats.entries == MaxEntries ||
                        stats.pooled_bytes > MaxPooledBytes - receipt.allocation_bytes) {
                    ++stats.refusals;
                    return false;
                }
                for (auto& slot : slots) if (!slot.occupied) {
                    slot.resource = std::move(resource);
                    resource = Resource{};
                    slot.receipt = receipt;
                    slot.direct = std::move(actual_direct);
                    slot.occupied = true;
                    ++stats.entries;
                    stats.pooled_bytes += receipt.allocation_bytes;
                    ++stats.returns;
                    return true;
                }
            } catch (...) {                                                         }
            return false;
        }
        void NoteDirectDestroy() noexcept {
            try { const std::lock_guard lock(mutex); ++stats.direct_destroys; } catch (...) {}
        }
        void CloseAndDrain() noexcept {

            for (;;) {
                Resource resource{};
                DirectDeleter destroy{};
                bool found{};
                try {
                    const std::lock_guard lock(mutex);
                    stats.open = false;
                    for (auto& slot : slots) if (slot.occupied) {
                        resource = std::move(slot.resource);
                        destroy = std::move(slot.direct);
                        slot.resource = Resource{};
                        slot.occupied = false;
                        --stats.entries;
                        stats.pooled_bytes -= slot.receipt.allocation_bytes;
                        slot.receipt = {};
                        ++stats.direct_destroys;
                        found = true;
                        break;
                    }
                } catch (...) { std::terminate(); }
                if (!found) break;
                destroy(resource);
            }
        }
        ~State() noexcept { CloseAndDrain(); }
    };
    std::shared_ptr<State> state_;

public:
    class CacheDeleter {
        friend class Gen5CpuLinearAllocationPool;
        std::shared_ptr<State> state_;
        Receipt receipt_{};
        DirectDeleter direct_{};
        CacheDeleter(std::shared_ptr<State> state, Receipt receipt, DirectDeleter direct) noexcept
            : state_(std::move(state)), receipt_(receipt), direct_(std::move(direct)) {}
    public:
        CacheDeleter() noexcept = default;


        explicit CacheDeleter(DirectDeleter direct) noexcept : direct_(std::move(direct)) {}
        void operator()(Resource& resource) const noexcept {
            if (state_ && state_->Return(resource, receipt_, direct_)) return;
            if (state_) state_->NoteDirectDestroy();
            auto destroy = direct_;
            destroy(resource);
        }
    };

    class Checkout {
        friend class Gen5CpuLinearAllocationPool;
        Resource resource_{};
        Receipt receipt_{};
        DirectDeleter direct_{};
        bool owned_{};
        Checkout(Resource resource, Receipt receipt, DirectDeleter direct) noexcept
            : resource_(std::move(resource)), receipt_(receipt), direct_(std::move(direct)), owned_(true) {}
        void Destroy() noexcept {
            if (owned_) { owned_ = false; direct_(resource_); resource_ = {}; }
        }
    public:
        Checkout() noexcept = default;
        Checkout(const Checkout&) = delete;
        Checkout& operator=(const Checkout&) = delete;
        Checkout(Checkout&& other) noexcept { *this = std::move(other); }
        Checkout& operator=(Checkout&& other) noexcept {
            if (this == &other) return *this;
            Destroy();
            resource_ = std::move(other.resource_); other.resource_ = {};
            receipt_ = other.receipt_; direct_ = std::move(other.direct_);
            owned_ = std::exchange(other.owned_, false);
            return *this;
        }
        ~Checkout() noexcept { Destroy(); }
        explicit operator bool() const noexcept { return owned_; }
        const Resource& ResourceValue() const noexcept { return resource_; }
        const Receipt& ReceiptValue() const noexcept { return receipt_; }
        Resource ReleaseResource() noexcept {
            if (!owned_) return {};
            owned_ = false;
            return std::exchange(resource_, Resource{});
        }
    };

    Gen5CpuLinearAllocationPool() noexcept = default;
    Gen5CpuLinearAllocationPool(const Gen5CpuLinearAllocationPool&) = delete;
    Gen5CpuLinearAllocationPool& operator=(const Gen5CpuLinearAllocationPool&) = delete;
    Gen5CpuLinearAllocationPool(Gen5CpuLinearAllocationPool&& other) noexcept
        : state_(std::move(other.state_)) {}
    Gen5CpuLinearAllocationPool& operator=(Gen5CpuLinearAllocationPool&& other) noexcept {
        if (this != &other) { CloseAndDrain(); state_ = std::move(other.state_); }
        return *this;
    }
    ~Gen5CpuLinearAllocationPool() noexcept { CloseAndDrain(); }



    bool Open(DomainKey key, DirectDeleter direct) noexcept {
        if (!key.Valid()) return false;
        if (state_) {
            const auto snapshot = Snapshot();
            if (snapshot.open) return state_->key == key;
        }
        try {
            auto next = std::make_shared<State>(key, std::move(direct));
            state_ = std::move(next);
            return true;
        } catch (...) { return false; }
    }
    CacheDeleter MakeCacheDeleter(Receipt receipt, DirectDeleter actual_direct) const noexcept {
        return CacheDeleter(state_, receipt, std::move(actual_direct));
    }



    Checkout Take(DomainKey owner, std::size_t requested_buffer_bytes,
                  std::size_t maximum_actual_allocation) noexcept {
        if (!state_) return {};
        try {
            const std::lock_guard lock(state_->mutex);
            ++state_->stats.requests;
            if (!state_->stats.open || !(owner == state_->key) || !requested_buffer_bytes ||
                    !maximum_actual_allocation) { ++state_->stats.refusals; return {}; }
            for (auto& slot : state_->slots) if (slot.occupied &&
                    slot.receipt.buffer_bytes == requested_buffer_bytes &&
                    slot.receipt.allocation_bytes <= maximum_actual_allocation) {
                auto resource = std::move(slot.resource); slot.resource = {};
                auto receipt = slot.receipt; auto direct = std::move(slot.direct);
                slot.receipt = {}; slot.occupied = false;
                --state_->stats.entries;
                state_->stats.pooled_bytes -= receipt.allocation_bytes;
                ++state_->stats.hits;
                return Checkout(std::move(resource), receipt, std::move(direct));
            }
        } catch (...) {}
        return {};
    }
    Statistics Snapshot() const noexcept {
        if (!state_) return {};
        try { const std::lock_guard lock(state_->mutex); return state_->stats; }
        catch (...) { return {}; }
    }
    void CloseAndDrain() noexcept { if (state_) state_->CloseAndDrain(); }
};
}
#endif                         

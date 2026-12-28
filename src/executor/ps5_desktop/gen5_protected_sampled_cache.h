// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_protected_output_ticket.h"
#include "gen5_frame_resource_budget.h"
#include <array>
#include <algorithm>
#include <atomic>
#include <memory>
#include <utility>
namespace Lsx4::Ps5Desktop {



template<class Key, class Resource, class Deleter, std::size_t Capacity = 64>
class Gen5ProtectedSampledCache {
    struct Credits { std::atomic<std::size_t> bytes{}, owners{}; };
public:
    static constexpr std::size_t MaxBytes = 64u * 1024u * 1024u;
    static constexpr std::size_t MaxConfigurableBytes = 128u * 1024u * 1024u;
    class Owner {
        friend class Gen5ProtectedSampledCache;
        Key key_;
        Resource resource_{};
        Deleter deleter_;
        Gen5ProtectedOutputTicket ticket_;
        std::uint64_t generation_{};
        std::size_t bytes_{};
        std::shared_ptr<Credits> credits_;
        bool adopted_{};
    public:
        Owner(Key key, Deleter deleter, std::uint64_t generation, std::size_t bytes,
              std::shared_ptr<Credits> credits)
            : key_(std::move(key)), deleter_(std::move(deleter)), generation_(generation),
              bytes_(bytes), credits_(std::move(credits)) {}
        ~Owner() {
            if (adopted_) deleter_(resource_);
            credits_->bytes.fetch_sub(bytes_); credits_->owners.fetch_sub(1);
        }
        const Resource& ResourceValue() const noexcept { return resource_; }
        const Gen5ProtectedOutputTicket& Ticket() const noexcept { return ticket_; }
        std::size_t AllocationBytes() const noexcept { return bytes_; }
    };
    using Reservation = std::shared_ptr<Owner>;
    using Pin = std::shared_ptr<const Owner>;
    std::size_t LiveBytes() const noexcept { return credits_ ? credits_->bytes.load() : 0; }
    std::size_t LiveOwners() const noexcept { return credits_ ? credits_->owners.load() : 0; }
    std::size_t BudgetLimit() const noexcept { return byte_limit_; }
    bool HasReservationCredits(std::size_t bytes) const noexcept {
        return bytes && bytes <= byte_limit_ && LiveOwners() < Capacity &&
            LiveBytes() <= byte_limit_ - bytes;
    }



    bool DropOneUnpinnedRetiredLookup() noexcept {
        for (std::size_t i=0;i<Capacity;++i) {
            auto& p=lookup_[(cursor_+i)%Capacity];
            if (p && p.use_count()==1) { p.reset(); return true; }
        }
        return false;
    }
    bool SetEmptyBudgetLimit(std::size_t bytes) noexcept {
        if (!bytes || bytes > MaxConfigurableBytes || LiveOwners() || LiveBytes()) return false;
        byte_limit_ = bytes;
        return true;
    }


    bool SetEmptyFrameBudget(const Gen5FrameResourceBudget& policy) noexcept {
        if(!policy.Qualified()||LiveOwners()||LiveBytes())return false;
        byte_limit_=policy.ImageBytes();
        return true;
    }



    std::shared_ptr<const void> ReserveExternal(std::uint64_t generation,
            std::size_t bytes, Deleter deleter) noexcept {
        return Reserve(Key{}, generation, bytes, std::move(deleter));
    }

    Reservation Reserve(const Key& key, std::uint64_t generation, std::size_t bytes, Deleter deleter) noexcept {
        if (!bytes || bytes > byte_limit_ || !generation) return {};
        try {
            if (!credits_) credits_ = std::make_shared<Credits>();
            if (credits_->owners.load() >= Capacity || credits_->bytes.load() > byte_limit_ - bytes) return {};

            credits_->bytes.fetch_add(bytes); credits_->owners.fetch_add(1);
            try { return std::make_shared<Owner>(key, deleter, generation, bytes, credits_); }
            catch (...) { credits_->bytes.fetch_sub(bytes); credits_->owners.fetch_sub(1); return {}; }
        } catch (...) { return {}; }
    }


    void Adopt(Reservation&& reserved, Resource& resource, Gen5ProtectedOutputTicket ticket) noexcept {
        reserved->resource_ = std::exchange(resource, {});
        reserved->ticket_ = ticket; reserved->adopted_ = true;

        lookup_[cursor_++ % Capacity] = std::move(reserved);
    }
    template<class Validate>
    Pin Find(const Key& key, std::uint64_t generation, Validate&& validate) {
        for (auto& p : lookup_) if (p && p->key_ == key && p->generation_ == generation) {
            if (validate(p->ticket_)) return p;
            p.reset();
        }
        return {};
    }
    template<class Validate>
    void Prune(Validate&& validate) {
        for (auto& p : lookup_) if (p && !validate(p->ticket_)) p.reset();
    }


    template<class Validate>
    void PruneSome(Validate&& validate, std::size_t count = 1) {
        for (std::size_t i = 0; i < std::min(count, Capacity); ++i) {
            auto& p = lookup_[prune_cursor_++ % Capacity];
            if (p && !validate(p->ticket_)) p.reset();
        }
    }
    void ClearLookup() noexcept { for (auto& p : lookup_) p.reset(); }
private:
    std::size_t byte_limit_{MaxBytes};
    std::shared_ptr<Credits> credits_;
    std::array<Pin, Capacity> lookup_{};
    std::size_t cursor_{};
    std::size_t prune_cursor_{};
};
}
#endif

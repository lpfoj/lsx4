// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_queued_producer.h"
#include "gen5_protected_output_ticket.h"
#include <array>
#include <algorithm>
#include <exception>
#include <memory>
#include <mutex>
#include <span>
#include <utility>

namespace Lsx4::Ps5Desktop {






template<class Key, class Resource, class Deleter, class RetiredCache, class Native,
         std::size_t Capacity = 64>
class Gen5QueuedImageCache {
public:
    class Owner {
        friend class Gen5QueuedImageCache;
        Key key_;
        const std::uint64_t generation_;
        const std::size_t charge_;
        Deleter deleter_;
        typename RetiredCache::Reservation reservation_;
        typename RetiredCache::Pin retired_pin_;
        std::shared_ptr<Gen5QueuedProducer> producer_;
        std::shared_ptr<Native> native_;
        Resource resource_{};
        Gen5ProtectedOutputTicket ticket_;
        std::array<Gen5ProtectedOutputTicket, 3> tickets_{};
        std::size_t ticket_count_{};
        bool allow_promotion_{true};
        std::uintptr_t scheduled_domain_{};
        mutable std::mutex mutex_;
        bool committed_{}, promoted_{};
    public:
        Owner(const Key& key, std::uint64_t generation, std::size_t charge, Deleter deleter,
                typename RetiredCache::Reservation reserved,
                std::shared_ptr<Gen5QueuedProducer> producer, std::shared_ptr<Native> native,
                bool allow_promotion, std::uintptr_t scheduled_domain = 0)
            : key_(key), generation_(generation), charge_(charge), deleter_(std::move(deleter)),
              reservation_(std::move(reserved)), producer_(std::move(producer)), native_(std::move(native)),
              allow_promotion_(allow_promotion), scheduled_domain_(scheduled_domain) {}
        ~Owner() {



            if (committed_ && !promoted_) {
                (void)producer_->AwaitRetirement();
                if (!native_->CloseAfterRetirement()) std::terminate();
                deleter_(resource_);
            }
        }



        void TransferCommitted(Resource& resource, Gen5ProtectedOutputTicket ticket) noexcept {
            TransferCommitted(resource, std::span<const Gen5ProtectedOutputTicket>{&ticket, 1});
        }
        void TransferCommitted(Resource& resource, std::span<const Gen5ProtectedOutputTicket> tickets) noexcept {
            const std::lock_guard lock{mutex_};
            if (committed_ || tickets.empty() || tickets.size() > tickets_.size()) std::terminate();
            for (const auto& ticket : tickets) if (!ticket) std::terminate();
            std::copy(tickets.begin(), tickets.end(), tickets_.begin()); ticket_count_ = tickets.size();
            resource_ = std::exchange(resource, {}); ticket_ = tickets.front(); committed_ = true;
        }
        const Resource& ResourceValue() const noexcept { return resource_; }
        const Key& KeyValue() const noexcept { return key_; }
        const Gen5ProtectedOutputTicket& Ticket() const noexcept { return ticket_; }
        std::span<const Gen5ProtectedOutputTicket> Tickets() const noexcept {
            return std::span<const Gen5ProtectedOutputTicket>(tickets_).first(ticket_count_);
        }
        std::size_t AllocationBytes() const noexcept { return charge_; }
        const std::shared_ptr<Gen5QueuedProducer>& Producer() const noexcept { return producer_; }
        bool GpuReadable() const noexcept {
            const std::lock_guard lock{mutex_};
            if (!committed_) return false;
            const auto status = producer_->CurrentStatus();
            return status == Gen5QueuedProducer::Status::Accepted ||
                status == Gen5QueuedProducer::Status::Waiting || status == Gen5QueuedProducer::Status::Retired;
        }
        bool GpuQueueReadable() const noexcept {
            if (GpuReadable()) return true;
            const std::lock_guard lock{mutex_};
            if (!committed_ || !scheduled_domain_) return false;
            if constexpr (requires { native_->HasScheduledQueue(scheduled_domain_); })
                return native_->HasScheduledQueue(scheduled_domain_) &&
                    producer_->HasScheduledInputReceipt(scheduled_domain_);
            return false;
        }



        bool PromoteRetired(RetiredCache& cache) noexcept {
            const std::lock_guard lock{mutex_};
            if (!committed_ || !allow_promotion_ || ticket_count_ != 1 ||
                    producer_->CurrentStatus() != Gen5QueuedProducer::Status::Retired) return false;
            if (promoted_) return true;
            retired_pin_ = reservation_;
            auto resource = resource_;
            cache.Adopt(std::move(reservation_), resource, ticket_);
            promoted_ = true;
            return true;
        }
    };
    using Reservation = std::shared_ptr<Owner>;
    using Pin = std::shared_ptr<const Owner>;
    Reservation Reserve(RetiredCache& retired, const Key& key, std::uint64_t generation,
            std::size_t allocation_bytes, Deleter deleter,
            const typename Native::Prepared& prepared, bool allow_retired_promotion = true) noexcept {
        if (!prepared || !prepared.resolution.MatchesWaiter(prepared.native.get()) ||
                !generation || !allocation_bytes || allocation_bytes > SIZE_MAX - sizeof(Owner)) return {};
        const auto charge = allocation_bytes + sizeof(Owner);
        auto reserved = retired.Reserve(key, generation, charge, deleter);
        if (!reserved) return {};
        try {
            auto owner = std::make_shared<Owner>(key, generation, charge, std::move(deleter),
                std::move(reserved), prepared.resolution.Producer(), prepared.native,
                allow_retired_promotion, scheduled_domain_);
            if (copy_lookup_ && !stable_copy_lookup_) copy_sources_[copy_cursor_++ % Capacity] = owner;
            return owner;
        }
        catch (const std::bad_alloc&) { return {}; }
    }


    void PublishAccepted(const Reservation& owner) noexcept {
        if (!owner || !owner->GpuReadable()) return;
        PublishAcceptedCopySource(owner);
        if (copy_lookup_) {


            for (auto& p : lookup_) if (p && p->key_ == owner->key_) { p = owner; return; }
        }
        lookup_[cursor_++ % Capacity] = owner;
    }
    void SelectScheduledDomain(std::uintptr_t domain) noexcept { scheduled_domain_ = domain; }
    void PublishScheduled(const Reservation& owner, bool sampleable = true) noexcept {
        if (!scheduled_domain_ || !owner || !owner->GpuQueueReadable()) return;
        if (copy_lookup_ && stable_copy_lookup_) {
            bool replaced{};
            for (auto& weak : copy_sources_) if (auto old = weak.lock()) {
                if (old->key_ == owner->key_ && old->generation_ == owner->generation_) {
                    weak = owner; replaced = true; break;
                }
            }
            if (!replaced) copy_sources_[copy_cursor_++ % Capacity] = owner;
        }
        if (!sampleable) return;
        if (copy_lookup_)
            for (auto& old : lookup_) if (old && old->key_ == owner->key_) { old = owner; return; }
        lookup_[cursor_++ % Capacity] = owner;
    }


    void SelectCopyLookup(bool selected) noexcept { copy_lookup_ = selected; }
    bool CopyLookupSelected() const noexcept { return copy_lookup_; }
    void SelectStableCopyLookup(bool selected) noexcept { stable_copy_lookup_ = selected && copy_lookup_; }


    void PublishAcceptedCopySource(const Reservation& owner) noexcept {
        if (!copy_lookup_ || !stable_copy_lookup_ || !owner || !owner->GpuReadable()) return;
        for (auto& weak : copy_sources_) if (auto old = weak.lock()) {
            if (old->key_ == owner->key_ && old->generation_ == owner->generation_) {
                weak = owner; return;
            }
        }
        for (auto& weak : copy_sources_) if (weak.expired()) { weak = owner; return; }
        copy_sources_[copy_cursor_++ % Capacity] = owner;
    }





    template<class Validate>
    Pin FindCopySource(const Key& key, std::uint64_t generation, Validate&& validate) const {
        if (!copy_lookup_) return {};
        for (const auto& weak : copy_sources_) if (auto p = weak.lock()) {
            if (p->key_ != key || p->generation_ != generation || !p->GpuQueueReadable()) continue;
            if (std::all_of(p->Tickets().begin(), p->Tickets().end(), validate)) return p;
        }
        return {};
    }



    template<class Match, class Validate>
    Pin FindCopySourceMatching(std::uint64_t generation, Match&& match, Validate&& validate) const {
        if (!copy_lookup_) return {};
        for (const auto& weak : copy_sources_) if (auto p = weak.lock()) {
            if (p->generation_ == generation && p->GpuQueueReadable() &&
                    match(p->key_,p->resource_) &&
                    std::all_of(p->Tickets().begin(),p->Tickets().end(),validate)) return p;
        }
        return {};
    }
    unsigned DiagnoseMiss(const Key& key, std::uint64_t address) const noexcept {
        unsigned result = 2u;
        for (const auto& p : lookup_) if (p) {
            if (p->key_ == key) return 0u;
            if (std::find(p->key_.begin(), p->key_.end(), address) != p->key_.end()) result = 1u;
        }
        return result;
    }
    template<class Validate>
    Pin Find(const Key& key, std::uint64_t generation, Validate&& validate) {
        for (auto& p : lookup_) if (p && p->key_ == key && p->generation_ == generation) {
            if (p->GpuQueueReadable() && std::all_of(p->Tickets().begin(), p->Tickets().end(), validate)) return p;
            p.reset();
        }
        return {};
    }


    template<class Match, class Validate>
    Pin FindMatching(std::uint64_t generation, Match&& match, Validate&& validate) const {
        for (const auto& p : lookup_) if (p && p->generation_ == generation &&
                match(p->key_, p->resource_) && p->GpuQueueReadable() &&
                std::all_of(p->Tickets().begin(), p->Tickets().end(), validate)) return p;
        return {};
    }
    template<class Validate>
    void Prune(Validate&& validate) {
        for (auto& p : lookup_) if (p && (!p->GpuQueueReadable() ||
                !std::all_of(p->Tickets().begin(), p->Tickets().end(), validate))) p.reset();
    }



    template<class Validate>
    void PruneSome(Validate&& validate, std::size_t count = 1) {
        for (std::size_t i = 0; i < std::min(count, Capacity); ++i) {
            auto& p = lookup_[prune_cursor_++ % Capacity];
            if (p && (!p->GpuQueueReadable() ||
                    !std::all_of(p->Tickets().begin(), p->Tickets().end(), validate))) p.reset();
        }
    }
    void PromoteRetired(RetiredCache& cache) noexcept {
        for (auto& p : lookup_) if (p) (void)p->PromoteRetired(cache);
    }
    void ClearLookup() noexcept { for (auto& p : lookup_) p.reset(); }



    bool DropOneUnpinnedRetiredLookup() noexcept {
        for (std::size_t i=0;i<Capacity;++i) {
            auto& p=lookup_[(cursor_+i)%Capacity];
            if (p && p.use_count()==1 && p->producer_->TryPollRetirement() &&
                    p->producer_->CurrentStatus()==Gen5QueuedProducer::Status::Retired) {
                p.reset(); return true;
            }
        }
        return false;
    }
private:
    std::array<Reservation, Capacity> lookup_{};
    std::size_t cursor_{};
    std::size_t prune_cursor_{};
    bool copy_lookup_{};
    bool stable_copy_lookup_{};
    std::array<std::weak_ptr<Owner>, Capacity> copy_sources_{};
    std::size_t copy_cursor_{};
    std::uintptr_t scheduled_domain_{};
};
}
#endif

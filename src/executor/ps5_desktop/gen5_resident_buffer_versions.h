// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_queued_output_job.h"
#include "gen5_protected_output_ticket.h"
#include <array>
#include <bit>
#include <mutex>
#include <vector>

namespace Lsx4::Ps5Desktop {





template<class Resource, class Deleter, class Native, std::size_t Capacity = 64>
class Gen5ResidentBufferVersions {
public:
    struct Key {
        std::uint64_t address{}, bytes{}, device_generation{}, usage{};
        bool operator==(const Key&) const = default;
    };
    class Owner final : public Gen5QueuedOutputSource {
        friend class Gen5ResidentBufferVersions;
        const Key key_;
        const std::size_t owned_bytes_;
        std::shared_ptr<const void> budget_;
        std::shared_ptr<Gen5QueuedProducer> producer_;
        std::shared_ptr<Native> native_;
        Deleter deleter_;
        Resource resource_{};
        Gen5ProtectedOutputTicket ticket_{};
        std::vector<std::uint8_t> frozen_;
        mutable std::mutex mutex_;
        bool committed_{}, closed_{}, frozen_success_{};
    public:
        Owner(Key key, std::size_t owned_bytes, std::shared_ptr<const void> budget,
                std::shared_ptr<Gen5QueuedProducer> producer, std::shared_ptr<Native> native,
                Deleter deleter) noexcept : key_(key), owned_bytes_(owned_bytes),
            budget_(std::move(budget)), producer_(std::move(producer)), native_(std::move(native)),
            deleter_(std::move(deleter)) {}
        ~Owner() override {
            if (!committed_ || closed_) return;


            (void)producer_->AwaitRetirement();
            if (!native_->CloseAfterRetirement()) std::terminate();
            deleter_(resource_);
        }
        const Key& KeyValue() const noexcept { return key_; }
        const Resource& ResourceValue() const noexcept { return resource_; }
        const Gen5ProtectedOutputTicket& Ticket() const noexcept { return ticket_; }
        std::size_t LinearBytes() const noexcept override { return key_.bytes; }
        std::size_t OwnedBytes() const noexcept override { return owned_bytes_; }


        void TransferCommitted(Resource& resource, Gen5ProtectedOutputTicket ticket) noexcept {
            const std::lock_guard lock{mutex_};
            if (committed_ || !ticket || ticket.address != key_.address || ticket.bytes != key_.bytes ||
                    !resource.map || !resource.buffer || resource.size != key_.bytes) std::terminate();
            resource_ = std::exchange(resource, {}); ticket_ = ticket; committed_ = true;
        }
        bool GpuReadable(std::uintptr_t scheduled_domain=0) const noexcept {
            const std::lock_guard lock{mutex_};
            const auto phase = producer_->CurrentStatus();
            if(!committed_ || closed_)return false;
            if(phase == Gen5QueuedProducer::Status::Accepted ||
                phase == Gen5QueuedProducer::Status::Waiting || phase == Gen5QueuedProducer::Status::Retired)return true;



            if constexpr(requires {native_->HasScheduledQueue(scheduled_domain);})
                return scheduled_domain && phase==Gen5QueuedProducer::Status::Scheduled &&
                    producer_->HasScheduledInputReceipt(scheduled_domain) &&
                    native_->HasScheduledQueue(scheduled_domain);
            return false;
        }
        bool ConsumeAfterRetirement(void* context, typename Gen5QueuedOutputSource::Consumer consume) noexcept override {




            if (!consume || !producer_->AwaitRetirement()) return false;
            const std::lock_guard lock{mutex_};
            if (!committed_) return false;
            if (closed_) return frozen_success_ && consume(context, frozen_);



            return consume(context,
                {static_cast<const std::uint8_t*>(resource_.map), static_cast<std::size_t>(key_.bytes)});
        }
        bool FreezeForDeviceClose() noexcept {
            const std::lock_guard lock{mutex_};
            if (closed_) return frozen_success_;
            if (!committed_) return false;
            if (!producer_->AwaitRetirement()) {
                if (!producer_->RetireForDeviceCleanup() || !native_->CloseAfterRetirement()) return false;
                deleter_(resource_); closed_ = true;
                return false;
            }
            try {
                frozen_.assign(static_cast<const std::uint8_t*>(resource_.map),
                    static_cast<const std::uint8_t*>(resource_.map) + key_.bytes);
            } catch (...) { return false; }
            if (!native_->CloseAfterRetirement()) return false;
            deleter_(resource_); closed_ = frozen_success_ = true;
            return true;
        }
        bool NativeObjectsClosed() const noexcept {
            const std::lock_guard lock{mutex_}; return closed_;
        }
    };
    using Reservation = std::shared_ptr<Owner>;
    using Pin = std::shared_ptr<const Owner>;
    static Reservation Reserve(Key key, std::shared_ptr<const void> original_budget,
            const typename Native::Prepared& prepared, Deleter deleter) noexcept {
        if (!key.address || !key.bytes || key.bytes > 16u*1024u*1024u ||
                key.address > UINT64_MAX-key.bytes || !key.device_generation || !key.usage ||
                !original_budget || !prepared || !prepared.resolution.MatchesWaiter(prepared.native.get())) return {};


        const auto overhead = sizeof(Owner) + prepared.resolution.Producer()->OwnedBytes();
        if (key.bytes > SIZE_MAX-overhead) return {};
        try { return std::make_shared<Owner>(key, overhead+key.bytes, std::move(original_budget),
            prepared.resolution.Producer(), prepared.native, std::move(deleter)); }
        catch (...) { return {}; }
    }
    void PublishAccepted(const Reservation& owner,std::uintptr_t scheduled_domain=0) noexcept {
        if (!owner || !owner->GpuReadable(scheduled_domain)) return;
        for (auto& old : lookup_) if (old && old->KeyValue() == owner->KeyValue()) { old = owner; return; }
        lookup_[cursor_++ % Capacity] = owner;
    }
    template<class Validate>
    Pin Find(std::uint64_t address, std::size_t bytes, std::uint64_t generation,
            std::uint64_t required_usage, std::size_t offset_alignment, Validate&& validate,
            std::uintptr_t scheduled_domain=0) const {
        if (!address || !bytes || address > UINT64_MAX-bytes || !generation ||
                !offset_alignment || !std::has_single_bit(offset_alignment)) return {};
        for (const auto& p : lookup_) if (p) {
            const auto& key = p->KeyValue();
            if (key.device_generation != generation || address < key.address || bytes > key.bytes ||
                    address-key.address > key.bytes-bytes || (address-key.address)%offset_alignment ||
                    (key.usage&required_usage) != required_usage || !p->GpuReadable(scheduled_domain)) continue;


            if (validate(p->Ticket())) return p;
        }
        return {};
    }
    template<class Validate> void Prune(Validate&& validate,std::uintptr_t scheduled_domain=0) {
        for (auto& p : lookup_) if (p && (!p->GpuReadable(scheduled_domain) || !validate(p->Ticket()))) p.reset();
    }
    void ClearLookup() noexcept { for (auto& p : lookup_) p.reset(); }
private:
    std::array<Reservation,Capacity> lookup_{};
    std::size_t cursor_{};
};
}
#endif

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <mutex>
#include <utility>

namespace Lsx4::Ps5Desktop {




class Gen5QueuedProducer final {
public:
    enum class Retirement { Retired, Failed, FailedRetired, DeviceLost };
    enum class Poll { Pending, Retired, DeviceLost };
    enum class Status { Preparing, Accepted, Waiting, Retired, Rejected,
                        RejectedPrefixRetired, Failed, FailedRetired, DeviceLost, Scheduled };
    class Waiter {
    public:
        virtual ~Waiter() = default;


        virtual Retirement WaitAccepted() noexcept = 0;


        virtual Retirement DrainRejectedPrefix() noexcept = 0;


        virtual Poll PollAccepted() noexcept { return Poll::Pending; }
        virtual void RequestSubmission() noexcept {}
        virtual std::size_t OwnedMetadataBytes() const noexcept = 0;


        virtual bool CloseForDeviceCleanup() noexcept { return false; }
    };
    class Preparation {
    public:
        Preparation() = default;
        Preparation(const Preparation&) = delete;
        Preparation& operator=(const Preparation&) = delete;
        Preparation(Preparation&& other) noexcept
            : producer_(std::move(other.producer_)), prefix_(other.prefix_) {}
        Preparation& operator=(Preparation&& other) noexcept {
            if (this != &other) { Reject(); producer_ = std::move(other.producer_); prefix_ = other.prefix_; }
            return *this;
        }
        ~Preparation() { Reject(); }
        explicit operator bool() const noexcept { return bool(producer_); }
        const std::shared_ptr<Gen5QueuedProducer>& Producer() const noexcept { return producer_; }
        bool MatchesWaiter(const Waiter* waiter) const noexcept {
            return producer_ && producer_->waiter_.get() == waiter;
        }


        void NoteAcceptedPrefix() noexcept { prefix_ = true; }
        bool MarkScheduled(std::uintptr_t domain) noexcept {
            if (!producer_ || !domain || prefix_) return false;
            const std::lock_guard lock{producer_->mutex_};
            if (producer_->decided_ || producer_->status_ != Status::Preparing) return false;
            producer_->scheduled_domain_ = domain;
            producer_->status_ = Status::Scheduled;
            return true;
        }
        void Accept() noexcept { Resolve(Decision::Accepted); }
        void Reject() noexcept { Resolve(Decision::Rejected); }
        void DeviceLost() noexcept { Resolve(Decision::DeviceLost); }
    private:
        friend class Gen5QueuedProducer;
        enum class Decision { Accepted, Rejected, DeviceLost };
        explicit Preparation(std::shared_ptr<Gen5QueuedProducer> producer) noexcept
            : producer_(std::move(producer)) {}
        void Resolve(Decision decision) noexcept {
            if (!producer_) return;
            auto producer = std::move(producer_);
            {
                const std::lock_guard lock{producer->mutex_};
                producer->prefix_ = prefix_;
                producer->decision_ = decision;
                producer->decided_ = true;
                producer->status_ = decision == Decision::Accepted ? Status::Accepted :
                    decision == Decision::DeviceLost ? Status::DeviceLost : Status::Rejected;
                producer->finished_ = decision == Decision::DeviceLost ||
                    (decision == Decision::Rejected && !prefix_);
            }
            producer->changed_.notify_all();
        }
        std::shared_ptr<Gen5QueuedProducer> producer_;
        bool prefix_{};
    };



    static Preparation Prepare(std::shared_ptr<Waiter> waiter) noexcept {
        if (!waiter || !waiter->OwnedMetadataBytes() ||
                waiter->OwnedMetadataBytes() > SIZE_MAX - sizeof(Gen5QueuedProducer)) return {};
        try { return Preparation(std::shared_ptr<Gen5QueuedProducer>(
            new Gen5QueuedProducer(std::move(waiter)))); }
        catch (const std::bad_alloc&) { return {}; }
    }


    bool AwaitRetirement() noexcept {
        return AwaitRetirementImpl(true);
    }




    bool AwaitRetirementFromCompletionWorker() noexcept {
        return AwaitRetirementImpl(false);
    }
private:
    bool AwaitRetirementImpl(bool request_submission) noexcept {
        std::unique_lock lock{mutex_};
        if (request_submission && status_ == Status::Scheduled) {
            lock.unlock();
            waiter_->RequestSubmission();
            lock.lock();
        }
        changed_.wait(lock, [&] { return decided_ && (!waiting_ || finished_); });
        if (finished_) return status_ == Status::Retired;
        waiting_ = true;
        status_ = Status::Waiting;
        const bool accepted = decision_ == Preparation::Decision::Accepted;
        lock.unlock();
        const auto result = accepted ? waiter_->WaitAccepted() : waiter_->DrainRejectedPrefix();
        lock.lock();
        status_ = result == Retirement::DeviceLost ? Status::DeviceLost :
            result == Retirement::Failed ? Status::Failed :
            result == Retirement::FailedRetired ? Status::FailedRetired :
            accepted ? Status::Retired : Status::RejectedPrefixRetired;
        waiting_ = false;
        finished_ = true;
        const bool retired = status_ == Status::Retired;
        lock.unlock();
        changed_.notify_all();
        return retired;
    }
public:
    Status CurrentStatus() const noexcept { const std::lock_guard lock{mutex_}; return status_; }
    bool HasScheduledInputReceipt(std::uintptr_t domain) const noexcept {
        const std::lock_guard lock{mutex_};
        return domain && scheduled_domain_ == domain && status_ == Status::Scheduled && !decided_;
    }




    bool TryPollRetirement() noexcept {
        std::unique_lock lock{mutex_, std::try_to_lock};
        if (!lock.owns_lock()) return false;
        if (finished_) return status_ == Status::Retired || status_ == Status::DeviceLost;
        if (!decided_ || waiting_ || decision_ != Preparation::Decision::Accepted) return false;
        const auto result = waiter_->PollAccepted();
        if (result == Poll::Pending) return false;
        status_ = result == Poll::Retired ? Status::Retired : Status::DeviceLost;
        finished_ = true;
        lock.unlock();
        changed_.notify_all();
        return true;
    }
    bool RetireForDeviceCleanup() noexcept {
        (void)AwaitRetirement();
        return CanReleaseResources() || waiter_->CloseForDeviceCleanup();
    }
    static constexpr std::size_t StateBytes() noexcept { return sizeof(Gen5QueuedProducer); }
    std::size_t OwnedBytes() const noexcept { return owned_bytes_; }


    bool CanReleaseResources() const noexcept {
        const std::lock_guard lock{mutex_};
        return finished_ && (status_ == Status::Retired || status_ == Status::Rejected ||
            status_ == Status::RejectedPrefixRetired || status_ == Status::FailedRetired ||
            status_ == Status::DeviceLost);
    }
    Gen5QueuedProducer(const Gen5QueuedProducer&) = delete;
    Gen5QueuedProducer& operator=(const Gen5QueuedProducer&) = delete;
private:
    explicit Gen5QueuedProducer(std::shared_ptr<Waiter> waiter) noexcept
        : waiter_(std::move(waiter)), owned_bytes_(sizeof(*this) + waiter_->OwnedMetadataBytes()) {}
    std::shared_ptr<Waiter> waiter_;
    const std::size_t owned_bytes_;
    mutable std::mutex mutex_;
    std::condition_variable changed_;
    Preparation::Decision decision_{Preparation::Decision::Rejected};
    Status status_{Status::Preparing};
    bool prefix_{}, decided_{}, waiting_{}, finished_{};
    std::uintptr_t scheduled_domain_{};
};
}
#endif

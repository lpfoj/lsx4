// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_queued_producer.h"
#include "gen5_deferred_draw_admission.h"
#include <vulkan/vulkan.h>
#include <exception>
#include <span>

namespace Lsx4::Ps5Desktop {






template<class Api>
class Gen5QueuedVulkanFence final : public Gen5QueuedProducer::Waiter {
public:
    using Producer = Gen5QueuedProducer;
    using Retirement = Producer::Retirement;
    struct Prepared {
        std::shared_ptr<Gen5QueuedVulkanFence> native;
        Producer::Preparation resolution;
        VkResult setup_result{VK_ERROR_INITIALIZATION_FAILED};
        explicit operator bool() const noexcept { return native && bool(resolution); }
    };
    static Prepared Prepare(const Api& api, std::mutex& queue_mutex,
            VkDevice device, VkQueue queue, std::size_t actual_accepted_prefix) noexcept {
        if (!device || !queue || actual_accepted_prefix > Gen5DeferredDrawLimit) return {};
        try {
            auto native = std::shared_ptr<Gen5QueuedVulkanFence>(
                new Gen5QueuedVulkanFence(api, queue_mutex, device, queue));
            const VkFenceCreateInfo info{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO, nullptr, 0};
            const auto result = native->api_.vkCreateFence(device, &info, nullptr, &native->fence_);
            if (result != VK_SUCCESS) {
                native->fence_ = {};
                return {{}, {}, result};
            }
            auto resolution = Producer::Prepare(native);
            if (!resolution) return {{}, {}, VK_ERROR_OUT_OF_HOST_MEMORY};
            native->prefix_pending_ = actual_accepted_prefix != 0;
            native->accepted_prefix_count_ = actual_accepted_prefix;
            if (native->prefix_pending_) resolution.NoteAcceptedPrefix();
            return {std::move(native), std::move(resolution), VK_SUCCESS};
        } catch (const std::bad_alloc&) { return {{}, {}, VK_ERROR_OUT_OF_HOST_MEMORY}; }
    }

    VkFence PlannedFence() const noexcept { return fence_; }
    VkDevice Device() const noexcept { return device_; }
    VkQueue Queue() const noexcept { return queue_; }
    std::size_t ActualAcceptedPrefix() const noexcept { return accepted_prefix_count_; }
    std::size_t OwnedMetadataBytes() const noexcept override { return sizeof(*this); }
    bool MarkScheduled(std::uintptr_t domain, void* owner, void (*flush)(void*) noexcept) noexcept {
        const std::lock_guard lock{mutex_};
        if (!domain || !owner || !flush || attempted_ || prefix_pending_ || scheduled_domain_) return false;
        scheduled_domain_ = domain; scheduled_owner_ = owner; scheduled_flush_ = flush;
        return true;
    }
    bool HasScheduledQueue(std::uintptr_t domain) const noexcept {
        const std::lock_guard lock{mutex_};
        return domain && scheduled_domain_ == domain && !device_lost_ &&
            (!attempted_ || results_.submit == VK_SUCCESS);
    }
    void CancelScheduled(std::uintptr_t domain) noexcept {
        const std::lock_guard lock{mutex_};
        if (!attempted_ && scheduled_domain_ == domain) {
            scheduled_domain_ = 0; scheduled_owner_ = {}; scheduled_flush_ = {};
        }
    }
    void RejectScheduled(VkResult result) noexcept {
        const std::lock_guard lock{mutex_};
        if (attempted_) return;
        attempted_ = true; results_.submit = result;
        device_lost_ = result == VK_ERROR_DEVICE_LOST;
        scheduled_owner_ = {}; scheduled_flush_ = {};
        ReleaseFenceLocked();
    }
    void RequestSubmission() noexcept override {
        void* owner{};
        void (*flush)(void*) noexcept{};
        {
            const std::lock_guard lock{mutex_};
            if (!attempted_) { owner = scheduled_owner_; flush = scheduled_flush_; }
        }
        if (flush) flush(owner);
    }
    static VkResult SubmitScheduledBatch(const std::shared_ptr<Gen5QueuedVulkanFence>& leader,
            std::span<Gen5QueuedVulkanFence* const> members,
            std::span<const VkCommandBuffer> commands, std::uintptr_t domain) noexcept {
        bool valid = leader && !members.empty() && members.front() == leader.get() && !commands.empty();
        for (std::size_t i = 0; i < commands.size(); ++i) {
            valid = valid && bool(commands[i]);
            for (std::size_t j = 0; j < i; ++j) valid = valid && commands[i] != commands[j];
        }
        for (auto* native : members) {
            if (!native) { valid = false; continue; }
            const std::lock_guard lock{native->mutex_};
            valid = valid && leader && native->device_ == leader->device_ && native->queue_ == leader->queue_ &&
                &native->queue_mutex_ == &leader->queue_mutex_ && native->scheduled_domain_ == domain &&
                domain && !native->attempted_ && !native->prefix_pending_ && native->fence_;
        }
        VkResult result = VK_ERROR_INITIALIZATION_FAILED;
        if (valid) {
            const VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO, nullptr, 0, nullptr, nullptr,
                static_cast<std::uint32_t>(commands.size()), commands.data(), 0, nullptr};
            const std::lock_guard lock{leader->queue_mutex_};
            result = leader->api_.vkQueueSubmit(leader->queue_, 1u, &submit, leader->fence_);
        }
        for (auto* native : members) if (native) {
            const std::lock_guard lock{native->mutex_};
            native->attempted_ = true;
            native->scheduled_owner_ = {}; native->scheduled_flush_ = {};
            native->results_.submit = result;
            native->device_lost_ = result == VK_ERROR_DEVICE_LOST;
            if (native == leader.get()) native->fence_pending_ = result == VK_SUCCESS;
            else {
                if (result == VK_SUCCESS) native->batch_leader_ = leader;
                native->ReleaseFenceLocked();
            }
        }
        return result;
    }




    VkResult Submit(Producer::Preparation& resolution,
            std::span<const VkCommandBuffer> commands) noexcept {
        if (!resolution.MatchesWaiter(this)) return VK_ERROR_INITIALIZATION_FAILED;
        bool valid = commands.size() <= 2u * Gen5DeferredDrawLimit + 1u;
        for (std::size_t i = 0; i < commands.size(); ++i) {
            valid = valid && bool(commands[i]);
            for (std::size_t earlier = 0; earlier < i; ++earlier)
                valid = valid && commands[i] != commands[earlier];
        }
        VkResult result = VK_ERROR_INITIALIZATION_FAILED;
        {
            const std::lock_guard lock{mutex_};
            if (valid && !attempted_ && fence_) {
                attempted_ = true;
                const VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO, nullptr,
                    0, nullptr, nullptr, static_cast<std::uint32_t>(commands.size()), commands.data(),
                    0, nullptr};
                const std::lock_guard queue_lock{queue_mutex_};
                result = api_.vkQueueSubmit(queue_, 1u, &submit, fence_);
                fence_pending_ = result == VK_SUCCESS;
                device_lost_ = result == VK_ERROR_DEVICE_LOST;
                results_.submit = result;
            }
        }


        if (result == VK_SUCCESS) resolution.Accept();
        else if (result == VK_ERROR_DEVICE_LOST) resolution.DeviceLost();
        else resolution.Reject();
        return result;
    }
    Retirement WaitAccepted() noexcept override {
        const std::lock_guard lock{mutex_};
        if (!attempted_ || (!batch_leader_ && !fence_pending_ && !retired_ && !device_lost_)) return Retirement::Failed;
        return RetireLocked(false);
    }
    Retirement DrainRejectedPrefix() noexcept override {
        const std::lock_guard lock{mutex_};
        return RetireLocked(true);
    }
    Producer::Poll PollAccepted() noexcept override {
        std::unique_lock lock{mutex_, std::try_to_lock};
        if (!lock.owns_lock()) return Producer::Poll::Pending;
        if (device_lost_) return Producer::Poll::DeviceLost;
        if (retired_) return Producer::Poll::Retired;
        if (batch_leader_) {
            const auto result = batch_leader_->PollAccepted();
            if (result == Producer::Poll::Retired) retired_ = true;
            else if (result == Producer::Poll::DeviceLost) device_lost_ = true;
            return result;
        }
        if (!attempted_ || results_.submit != VK_SUCCESS || !fence_pending_ || !fence_)
            return Producer::Poll::Pending;


        const auto result = api_.vkGetFenceStatus(device_, fence_);
        results_.poll = result;
        if (result == VK_ERROR_DEVICE_LOST) {
            device_lost_ = true; ReleaseFenceLocked();
            return Producer::Poll::DeviceLost;
        }
        if (result != VK_SUCCESS) return Producer::Poll::Pending;
        retired_ = true; fence_pending_ = prefix_pending_ = false;
        ReleaseFenceLocked();
        return Producer::Poll::Retired;
    }



    bool CloseAfterRetirement() noexcept {
        RequestSubmission();
        const std::lock_guard lock{mutex_};
        return RetireLocked(true) != Retirement::Failed;
    }
    bool CloseForDeviceCleanup() noexcept override { return CloseAfterRetirement(); }
    struct Results { VkResult submit{VK_NOT_READY}, wait{VK_NOT_READY}, drain{VK_NOT_READY}, poll{VK_NOT_READY}; };
    Results NativeResults() const noexcept { const std::lock_guard lock{mutex_}; return results_; }
    ~Gen5QueuedVulkanFence() override {




        if (!CloseAfterRetirement()) std::terminate();
    }
private:
    Gen5QueuedVulkanFence(const Api& api, std::mutex& queue_mutex, VkDevice device, VkQueue queue)
        : api_(api), queue_mutex_(queue_mutex), device_(device), queue_(queue) {}
    void ReleaseFenceLocked() noexcept {
        if (fence_) api_.vkDestroyFence(device_, std::exchange(fence_, {}), nullptr);
    }
    Retirement RetireLocked(bool drain_only) noexcept {
        if (device_lost_) { ReleaseFenceLocked(); return Retirement::DeviceLost; }
        if (batch_leader_) {
            const auto result = batch_leader_->WaitAccepted();
            if (result == Retirement::Retired || result == Retirement::FailedRetired) retired_ = true;
            if (result == Retirement::DeviceLost) device_lost_ = true;
            return result;
        }
        if (retired_ || (!fence_pending_ && !prefix_pending_)) {
            ReleaseFenceLocked(); return Retirement::Retired;
        }
        VkResult result = VK_ERROR_UNKNOWN;
        bool wait_failed{};
        if (fence_pending_ && !drain_only) {
            do { result = api_.vkWaitForFences(device_, 1u, &fence_, VK_TRUE, UINT64_C(1000000000)); }
            while (result == VK_TIMEOUT);
            results_.wait = result;
            wait_failed = result != VK_SUCCESS && result != VK_ERROR_DEVICE_LOST;
        }
        if (drain_only || wait_failed) {
            const std::lock_guard queue_lock{queue_mutex_};
            result = api_.vkQueueWaitIdle(queue_);
            results_.drain = result;
        }
        if (result == VK_ERROR_DEVICE_LOST) {
            device_lost_ = true; ReleaseFenceLocked(); return Retirement::DeviceLost;
        }
        if (result != VK_SUCCESS) return Retirement::Failed;
        retired_ = true; fence_pending_ = prefix_pending_ = false;
        ReleaseFenceLocked();
        return wait_failed ? Retirement::FailedRetired : Retirement::Retired;
    }
    Api api_;
    std::mutex& queue_mutex_;
    VkDevice device_{};
    VkQueue queue_{};
    VkFence fence_{};
    mutable std::mutex mutex_;
    Results results_;
    std::size_t accepted_prefix_count_{};
    bool attempted_{}, prefix_pending_{}, fence_pending_{}, retired_{}, device_lost_{};
    std::uintptr_t scheduled_domain_{};
    void* scheduled_owner_{};
    void (*scheduled_flush_)(void*) noexcept{};
    std::shared_ptr<Gen5QueuedVulkanFence> batch_leader_;
};
}
#endif

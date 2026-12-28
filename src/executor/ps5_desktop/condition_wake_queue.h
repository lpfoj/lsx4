// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cassert>
#include <cstdint>

namespace Lsx4::Ps5Desktop {



class ConditionWakeQueue {
public:
    struct Waiter {
        Waiter() = default;
        Waiter(const Waiter&) = delete;
        Waiter& operator=(const Waiter&) = delete;
        bool signaled{};
    private:
        friend class ConditionWakeQueue;
        Waiter* previous{};
        Waiter* next{};
        const ConditionWakeQueue* owner{};
    };
    void Enroll(Waiter& waiter) {
        assert(!waiter.owner);
        waiter.owner = this;
        waiter.signaled = false;
        waiter.previous = tail_;
        waiter.next = nullptr;
        if (tail_) tail_->next = &waiter;
        else head_ = &waiter;
        tail_ = &waiter;
        ++waiting_;
    }
    bool Signal(bool broadcast) {
        bool changed = false;
        for (auto* waiter = head_; waiter; waiter = waiter->next) {
            if (waiter->signaled) continue;
            waiter->signaled = true;
            ++pending_;
            changed = true;
            if (!broadcast) break;
        }
        return changed;
    }
    void Remove(Waiter& waiter) {
        assert(waiter.owner == this && waiting_);
        if (waiter.previous) waiter.previous->next = waiter.next;
        else head_ = waiter.next;
        if (waiter.next) waiter.next->previous = waiter.previous;
        else tail_ = waiter.previous;
        if (waiter.signaled) { assert(pending_); --pending_; }
        --waiting_;
        waiter.owner = nullptr;
        waiter.previous = waiter.next = nullptr;
    }
    std::uint32_t Waiting() const { return waiting_; }
    std::uint32_t Pending() const { return pending_; }
private:
    Waiter* head_{};
    Waiter* tail_{};
    std::uint32_t waiting_{};
    std::uint32_t pending_{};
};
}

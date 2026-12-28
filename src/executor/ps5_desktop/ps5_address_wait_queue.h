// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <limits>
#include <mutex>

namespace Lsx4::Ps5Desktop {




class Ps5AddressWaitQueue {
    struct Waiter {
        std::condition_variable changed;
        Waiter* next{};
        std::uint64_t address{}, thread{};
        bool notified{};
    };
    struct Bucket { std::mutex mutex; Waiter* first{}; };
    std::array<Bucket, 64> buckets_;
    Bucket& BucketFor(std::uint64_t address) noexcept {
        return buckets_[((address >> 3u) * UINT64_C(0x9e3779b97f4a7c15)) >> 58u];
    }
public:
    using Clock = std::chrono::steady_clock;


    enum class WaitExit : unsigned { None, Mismatch, Deadline, Interrupted, Slice, Notified, Changed };
    struct Observation { WaitExit reason{}; std::uint64_t last_value{}; unsigned parks{}; bool notified{}; };
    struct Counts { std::uint64_t active{}, calls{}, selected{}, same_address{},
        other_address{}, requested_one{}, requested_zero{}; };
private:


    std::array<Counts, 64> counts_{};
    Counts& CountFor(Bucket& bucket) noexcept { return counts_[&bucket - buckets_.data()]; }
public:
    template<class Load, class Interrupted>
    bool Wait(std::uint64_t address, std::uint64_t thread, std::uint64_t expected,
              Clock::time_point deadline, Clock::time_point slice_end,
              Load&& load, Interrupted&& interrupted, Observation* observation = nullptr) {
        auto& bucket = BucketFor(address);
        std::unique_lock lock(bucket.mutex);
        if (observation) *observation = {};
        const auto read = [&] {
            const auto value = load();
            if (observation) observation->last_value = value;
            return value;
        };
        const auto note = [&](WaitExit reason) {
            if (observation) observation->reason = reason;
        };
        if (read() != expected) { note(WaitExit::Mismatch); return false; }
        Waiter waiter; waiter.address = address; waiter.thread = thread;
        waiter.next = bucket.first; bucket.first = &waiter;
        auto& counts = CountFor(bucket); ++counts.active;
        struct Remove {
            Bucket& bucket; Waiter& waiter; Counts& counts;
            ~Remove() {
                auto** at = &bucket.first;
                while (*at && *at != &waiter) at = &(*at)->next;
                if (*at) { *at = waiter.next; --counts.active; }
            }
        } remove{bucket, waiter, counts};
        while (!waiter.notified && read() == expected) {
            const auto now = Clock::now();
            if (now >= deadline) { note(WaitExit::Deadline); return true; }
            if (interrupted()) { note(WaitExit::Interrupted); return false; }


            auto until = std::min(deadline, slice_end);
            if (!thread) until = std::min(until, now + std::chrono::milliseconds(2));
            if (observation) ++observation->parks;
            waiter.changed.wait_until(lock, until);
            if (observation) observation->notified = waiter.notified;
            if (Clock::now() >= slice_end) {
                note(WaitExit::Slice);
                return false;
            }
        }
        note(waiter.notified ? WaitExit::Notified : WaitExit::Changed);
        return false;
    }
    std::uint64_t Wake(std::uint64_t address, std::uint64_t limit) {
        auto& bucket = BucketFor(address);
        const std::lock_guard lock(bucket.mutex);
        auto& counts = CountFor(bucket); ++counts.calls;
        counts.requested_one += limit == 1; counts.requested_zero += limit == 0;
        std::uint64_t selected{};
        for (auto* at = bucket.first; at; at = at->next) {
            if (at->notified) continue;
            if (at->address != address) { ++counts.other_address; continue; }
            ++counts.same_address;
            if (selected >= limit) continue;
            at->notified = true; ++selected;
            at->changed.notify_one();
        }
        counts.selected += selected;
        return selected;
    }
    void InterruptThread(std::uint64_t thread) {
        if (!thread) return;
        for (auto& bucket : buckets_) {
            const std::lock_guard lock(bucket.mutex);
            for (auto* at = bucket.first; at; at = at->next) if (at->thread == thread) {
                at->notified = true; at->changed.notify_one();
            }
        }
    }
    void WakeAll() {
        for (auto& bucket : buckets_) {
            const std::lock_guard lock(bucket.mutex);
            for (auto* at = bucket.first; at; at = at->next) {
                at->notified = true; at->changed.notify_one();
            }
        }
    }
    Counts Snapshot() {
        Counts total;
        for (auto& bucket : buckets_) {
            const std::lock_guard lock(bucket.mutex);
            const auto& c = CountFor(bucket);
            total.active += c.active; total.calls += c.calls; total.selected += c.selected;
            total.same_address += c.same_address; total.other_address += c.other_address;
            total.requested_one += c.requested_one; total.requested_zero += c.requested_zero;
        }
        return total;
    }
};
}

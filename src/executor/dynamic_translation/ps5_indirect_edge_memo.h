// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <mutex>
#include <memory>
#include <utility>

namespace Executor::Jit {




template<class Edge, std::size_t Capacity = 256>
class Ps5IndirectEdgeMemo {
    static_assert(Capacity != 0 && (Capacity & (Capacity - 1)) == 0);
public:
    template<class Factory>
    Edge* FindOrCreate(std::uint64_t target, Factory&& factory, bool& reused) {
        const std::lock_guard lock{mutex_};
        reused = false;
        const auto first = static_cast<std::size_t>(
            ((target >> 4u) ^ (target >> 12u) ^ target) & (Capacity - 1));
        for (std::size_t probe = 0; probe < Capacity; ++probe) {
            auto& entry = entries_[(first + probe) & (Capacity - 1)];
            if (entry != nullptr) {
                if (entry->guest_rip == target) {
                    reused = true;
                    return entry;
                }
                continue;
            }


            Edge* const created = std::forward<Factory>(factory)();
            if (created != nullptr) entry = created;
            return created;
        }
        return std::forward<Factory>(factory)();
    }
private:
    std::mutex mutex_;
    std::array<Edge*, Capacity> entries_{};
};



template<class Edge, std::size_t Capacity = 256>
class Ps5LazyIndirectEdgeMemo {
public:
    ~Ps5LazyIndirectEdgeMemo() { delete memo_.load(std::memory_order_relaxed); }
    template<class Factory>
    Edge* FindOrCreate(std::uint64_t target, Factory&& factory, bool& reused) {
        auto* memo = memo_.load(std::memory_order_acquire);
        if (memo == nullptr) {
            auto candidate = std::make_unique<Ps5IndirectEdgeMemo<Edge, Capacity>>();
            if (memo_.compare_exchange_strong(memo, candidate.get(),
                    std::memory_order_acq_rel, std::memory_order_acquire)) {
                memo = candidate.release();
            }
        }
        return memo->FindOrCreate(target, std::forward<Factory>(factory), reused);
    }
private:
    std::atomic<Ps5IndirectEdgeMemo<Edge, Capacity>*> memo_{};
};
}

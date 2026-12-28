// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <memory>

namespace Lsx4::Ps5Desktop {




class Gen5ObjectLookupEpoch {
    std::atomic<std::uint64_t> value_{2};
public:
    std::uint64_t Read() const noexcept { return value_.load(std::memory_order_acquire); }
    static bool Stable(std::uint64_t value) noexcept { return value && !(value & 1u); }
    class Mutation {
        Gen5ObjectLookupEpoch& epoch_;
        std::uint64_t next_{};
    public:
        explicit Mutation(Gen5ObjectLookupEpoch& epoch) noexcept : epoch_(epoch) {
            const auto before = epoch_.value_.load(std::memory_order_relaxed);


            if (!Stable(before) || before >= std::numeric_limits<std::uint64_t>::max() - 2u) {
                epoch_.value_.store(0, std::memory_order_release);
            } else {
                next_ = before + 2u;
                epoch_.value_.store(before + 1u, std::memory_order_release);
            }
        }
        ~Mutation() {
            if (next_) {
                auto expected = next_ - 1u;

                (void)epoch_.value_.compare_exchange_strong(expected, next_,
                    std::memory_order_release, std::memory_order_relaxed);
            }
        }
        Mutation(const Mutation&) = delete;
        Mutation& operator=(const Mutation&) = delete;
    };
};




template<class Object, std::size_t Capacity = 32>
class Gen5ObjectLookupCache {
    static_assert(Capacity && !(Capacity & (Capacity - 1u)));
    struct Entry {
        std::uint64_t address{}, pointed{}, epoch{};
        std::weak_ptr<Object> owner;
    };
    std::array<Entry, Capacity> entries_{};
    Entry& At(std::uint64_t address) noexcept {
        return entries_[((address >> 3u) ^ (address >> 15u)) & (Capacity - 1u)];
    }
public:
    template<class FreshRead>
    std::shared_ptr<Object> Find(std::uint64_t address, const Gen5ObjectLookupEpoch& epoch,
                                FreshRead&& fresh_read) noexcept {
        const auto before = epoch.Read();
        if (!address || !Gen5ObjectLookupEpoch::Stable(before)) return {};
        auto& entry = At(address);
        if (entry.address != address || entry.epoch != before) return {};
        std::uint64_t pointed{};
        try {
            if (!fresh_read(address, pointed) || pointed != entry.pointed) return {};
            auto owner = entry.owner.lock();



            std::atomic_thread_fence(std::memory_order_acquire);
            if (!owner || epoch.Read() != before) return {};
            return owner;
        } catch (...) { return {}; }
    }


    void Remember(std::uint64_t address, std::uint64_t pointed, std::uint64_t epoch,
                  const std::shared_ptr<Object>& owner) noexcept {
        if (!address || !owner || !Gen5ObjectLookupEpoch::Stable(epoch)) return;
        At(address) = Entry{address, pointed, epoch, owner};
    }
};
}
#endif

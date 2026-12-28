// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_memory_content_proof.h"
#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <span>
#include <type_traits>
#include <utility>

namespace Lsx4::Ps5Desktop {





template<class Resource, class Deleter>
class Gen5ImmutableBufferCache {
    static_assert(std::is_nothrow_default_constructible_v<Resource> &&
        std::is_nothrow_move_constructible_v<Resource> && std::is_nothrow_move_assignable_v<Resource>);
    static_assert(std::is_nothrow_copy_constructible_v<Deleter> &&
        std::is_nothrow_invocable_v<Deleter&, Resource&>);
public:
    using Key = std::array<std::uint64_t, 3>;
    static constexpr std::size_t MaxOwners = 64;
    static constexpr std::size_t MaxBytes = 128u * 1024u * 1024u;
    static constexpr std::size_t MaxEntryBytes = 16u * 1024u * 1024u;
    struct Statistics { std::uint64_t checks{}, hits{}, bytes{}, seals{}, refusals{}; } stats;
private:
    struct Credits { std::atomic<std::size_t> owners{}, bytes{}; };
    struct Token {};
public:
    class Owner {
        friend class Gen5ImmutableBufferCache;
        Key key_;
        std::uint64_t generation_;
        std::size_t bytes_;
        Resource resource_{};
        Deleter deleter_;
        std::shared_ptr<Credits> credits_;
        mutable Gen5MemoryContentProof content_proof_{};
    public:
        Owner(Token, Key key, std::uint64_t generation, std::size_t bytes, Deleter deleter)
            : key_(key), generation_(generation), bytes_(bytes), deleter_(deleter) {}
        Owner(const Owner&) = delete;
        ~Owner() noexcept {
            if (!credits_) return;
            deleter_(resource_);
            credits_->bytes.fetch_sub(bytes_, std::memory_order_relaxed);
            credits_->owners.fetch_sub(1, std::memory_order_relaxed);
        }
        const Resource& ResourceValue() const noexcept { return resource_; }
        std::span<const std::uint8_t> Source() const noexcept {
            return {static_cast<const std::uint8_t*>(resource_.map), static_cast<std::size_t>(key_[1])};
        }
        std::size_t AllocationBytes() const noexcept { return bytes_; }
    };
    using Pin = std::shared_ptr<const Owner>;
private:
    std::array<Pin, MaxOwners> lookup_{};
    std::size_t count_{};
    std::shared_ptr<Credits> credits_;
    void Remove(std::size_t i) noexcept {
        auto old = std::move(lookup_[i]);
        for (auto j = i + 1; j < count_; ++j) lookup_[j - 1] = std::move(lookup_[j]);
        lookup_[--count_].reset();
    }
public:
    Gen5ImmutableBufferCache() = default;
    Gen5ImmutableBufferCache(const Gen5ImmutableBufferCache&) = delete;
    Gen5ImmutableBufferCache& operator=(const Gen5ImmutableBufferCache&) = delete;
    Gen5ImmutableBufferCache(Gen5ImmutableBufferCache&& other) noexcept { *this = std::move(other); }
    Gen5ImmutableBufferCache& operator=(Gen5ImmutableBufferCache&& other) noexcept {
        if (this == &other) return *this;
        ClearLookup();
        if (LiveOwners()) return *this;
        lookup_ = std::move(other.lookup_); count_ = std::exchange(other.count_, 0);
        credits_ = std::move(other.credits_); stats = std::exchange(other.stats, {});
        return *this;
    }
    std::size_t LiveOwners() const noexcept { return credits_ ? credits_->owners.load() : 0; }
    std::size_t LiveBytes() const noexcept { return credits_ ? credits_->bytes.load() : 0; }
    void ClearLookup() noexcept { while (count_) Remove(count_ - 1); }
    void TrimIdle() noexcept {
        for (auto i = count_; i;) { --i; if (lookup_[i].use_count() == 1) Remove(i); }
    }
    bool TrimForAdmission(std::size_t bytes) noexcept {
        if (!bytes || bytes > MaxEntryBytes) return false;
        const auto available = [&]() noexcept {
            return LiveOwners() < MaxOwners && LiveBytes() <= MaxBytes - bytes;
        };
        for (auto i = count_; !available() && i;) {
            --i;
            if (lookup_[i].use_count() == 1) Remove(i);
        }
        return available();
    }
    template<class Compare>
    Pin Find(Key key, std::uint64_t generation, Compare&& compare) noexcept {
        if (!generation || !key[0] || !key[1] || key[1] > MaxEntryBytes) return {};
        for (std::size_t i = 0; i < count_; ++i) {
            const auto& entry = lookup_[i];
            if (entry->key_ != key || entry->generation_ != generation) continue;
            ++stats.checks;
            try {
                if constexpr (std::is_invocable_v<Compare,
                        std::span<const std::uint8_t>, Gen5MemoryContentProof&>) {
                    if (!compare(entry->Source(), entry->content_proof_)) return {};
                } else if (!compare(entry->Source())) return {};
            }
            catch (...) { return {}; }
            ++stats.hits; stats.bytes += key[1];
            auto pin = entry;
            for (auto j = i; j; --j) lookup_[j] = std::move(lookup_[j - 1]);
            lookup_[0] = pin;
            return pin;
        }
        return {};
    }



    Pin Seal(Key key, std::uint64_t generation, Resource& resource, std::size_t bytes,
             bool initialized_readonly_private, Deleter deleter) noexcept {
        const auto refuse = [&]() -> Pin { ++stats.refusals; return {}; };
        if (!initialized_readonly_private || !generation || !key[0] || !key[1] ||
                !resource.map || key[1] > resource.size || bytes < resource.size ||
                !bytes || bytes > MaxEntryBytes || count_ >= MaxOwners ||
                LiveOwners() >= MaxOwners || LiveBytes() > MaxBytes - bytes) return refuse();
        try {
            if (!credits_) credits_ = std::make_shared<Credits>();
            auto owner = std::make_shared<Owner>(Token{}, key, generation, bytes, deleter);


            credits_->owners.fetch_add(1); credits_->bytes.fetch_add(bytes);
            owner->resource_ = std::exchange(resource, {}); owner->credits_ = credits_;
            for (std::size_t i = 0; i < count_; ++i)
                if (lookup_[i]->key_ == key && lookup_[i]->generation_ == generation) { Remove(i); break; }
            Pin result = std::move(owner);
            for (auto i = count_; i; --i) lookup_[i] = std::move(lookup_[i - 1]);
            lookup_[0] = result; ++count_; ++stats.seals;
            return result;
        } catch (...) { return refuse(); }
    }
};
}
#endif

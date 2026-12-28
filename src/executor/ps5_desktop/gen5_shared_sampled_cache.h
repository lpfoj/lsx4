// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_memory_content_proof.h"
#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <span>
#include <type_traits>
#include <utility>

namespace Lsx4::Ps5Desktop {




struct Gen5SharedSampledAdmission {
    bool retired_success{}, readonly_color_general{}, creation_identity_admitted{};
};





template<class Key, class Resource, class Deleter>
class Gen5SharedSampledCache {
    static_assert(std::is_nothrow_default_constructible_v<Resource> &&
                  std::is_nothrow_move_assignable_v<Resource> &&
                  std::is_nothrow_destructible_v<Resource> && std::is_nothrow_destructible_v<Key>);
    static_assert(std::is_nothrow_copy_constructible_v<Deleter> &&
                  std::is_nothrow_move_constructible_v<Deleter> &&
                  std::is_nothrow_destructible_v<Deleter> &&
                  std::is_nothrow_invocable_v<Deleter&, Resource&>,
                  "Each owner needs its own by-value, nonthrowing destroy route");
public:
    static constexpr std::size_t DefaultLiveOwners = 64u;
    static constexpr std::size_t MaxLiveOwners = 256u;
    static constexpr std::size_t MaxLiveBytes = 512u * 1024u * 1024u;
    struct Statistics {
        std::uint64_t admissions{}, finds{}, hits{}, busy_shared_hits{}, changed{}, refusals{};
        std::uint64_t direct_checks{}, direct_hits{}, direct_bytes{};
    } stats;

private:
    struct Credits {
        const std::size_t byte_limit, owner_limit;
        std::atomic<std::size_t> bytes{}, owners{};
        Credits(std::size_t byte_limit_, std::size_t owner_limit_) noexcept
            : byte_limit(byte_limit_), owner_limit(owner_limit_) {}
        bool Reserve(std::size_t size) noexcept {
            auto count = owners.load(std::memory_order_relaxed);
            while (count < owner_limit && !owners.compare_exchange_weak(count, count + 1u,
                    std::memory_order_relaxed)) {}
            if (count >= owner_limit) return false;
            auto used = bytes.load(std::memory_order_relaxed);
            while (used <= byte_limit - size && !bytes.compare_exchange_weak(used, used + size,
                    std::memory_order_relaxed)) {}
            if (used > byte_limit - size) {
                owners.fetch_sub(1u, std::memory_order_relaxed);
                return false;
            }
            return true;
        }
        void Release(std::size_t size) noexcept {
            bytes.fetch_sub(size, std::memory_order_relaxed);
            owners.fetch_sub(1u, std::memory_order_relaxed);
        }
    };

public:
    class Owner {
        friend class Gen5SharedSampledCache;
        const Key key_;
        const std::uint64_t generation_;
        const std::size_t source_bytes_, allocation_bytes_;
        Deleter deleter_;
        std::unique_ptr<std::uint8_t[]> source_;
        Resource resource_{};
        std::shared_ptr<Credits> credits_;
        mutable Gen5MemoryContentProof content_proof_{};
    public:


        Owner(const Key& key, std::size_t source_bytes, std::size_t allocation_bytes,
              std::uint64_t generation, Deleter deleter)
            : key_(key), generation_(generation), source_bytes_(source_bytes),
              allocation_bytes_(allocation_bytes), deleter_(std::move(deleter)) {}
        Owner(const Owner&) = delete;
        Owner& operator=(const Owner&) = delete;
        ~Owner() noexcept {
            if (!credits_) return;
            deleter_(resource_);
            source_.reset();

            credits_->Release(source_bytes_ + allocation_bytes_);
        }
        const Key& KeyValue() const noexcept { return key_; }
        std::span<const std::uint8_t> Source() const noexcept { return {source_.get(), source_bytes_}; }
        std::size_t SourceBytes() const noexcept { return source_bytes_; }
        std::size_t AllocationBytes() const noexcept { return allocation_bytes_; }
        const Resource& ResourceValue() const noexcept { return resource_; }
        std::uint64_t Generation() const noexcept { return generation_; }
    };
    using Pin = std::shared_ptr<const Owner>;

private:
    std::array<Pin, MaxLiveOwners> lookup_{};
    std::size_t count_{};
    std::size_t byte_limit_, owner_limit_;
    std::shared_ptr<Credits> credits_;

    void Remove(std::size_t index) noexcept {


        auto removed = std::move(lookup_[index]);
        for (auto i = index + 1u; i < count_; ++i) lookup_[i - 1u] = std::move(lookup_[i]);
        lookup_[--count_].reset();
    }
    void Touch(std::size_t index) noexcept {
        auto pin = std::move(lookup_[index]);
        for (auto i = index; i; --i) lookup_[i] = std::move(lookup_[i - 1u]);
        lookup_[0] = std::move(pin);
    }

public:
    explicit Gen5SharedSampledCache(std::size_t byte_limit = MaxLiveBytes,
                                    std::size_t owner_limit = DefaultLiveOwners) noexcept
        : byte_limit_(byte_limit > MaxLiveBytes ? MaxLiveBytes : byte_limit),
          owner_limit_(owner_limit > MaxLiveOwners ? MaxLiveOwners : owner_limit) {}
    Gen5SharedSampledCache(const Gen5SharedSampledCache&) = delete;
    Gen5SharedSampledCache& operator=(const Gen5SharedSampledCache&) = delete;
    Gen5SharedSampledCache(Gen5SharedSampledCache&& other) noexcept
        : Gen5SharedSampledCache(other.byte_limit_, other.owner_limit_) {
        *this = std::move(other);
    }
    Gen5SharedSampledCache& operator=(Gen5SharedSampledCache&& other) noexcept {
        if (this == &other) return *this;
        ClearLookup();
        if (LiveOwners()) {



            stats = {};
            stats.refusals = other.LiveOwners() || other.count_ ? 1u : 0u;
            return *this;
        }
        lookup_ = std::move(other.lookup_);
        count_ = std::exchange(other.count_, 0u);
        byte_limit_ = other.byte_limit_; owner_limit_ = other.owner_limit_;
        credits_ = std::move(other.credits_);
        stats = std::exchange(other.stats, Statistics{});
        return *this;
    }

    std::size_t LiveOwners() const noexcept {
        return credits_ ? credits_->owners.load(std::memory_order_relaxed) : 0u;
    }
    std::size_t LiveBytes() const noexcept {
        return credits_ ? credits_->bytes.load(std::memory_order_relaxed) : 0u;
    }
    std::size_t CachedEntries() const noexcept { return count_; }
    std::size_t OwnerLimit() const noexcept { return owner_limit_; }

    Pin FindReady(const Key& key, std::span<const std::uint8_t> fresh,
                  std::uint64_t generation) noexcept {
        ++stats.finds;
        if (!generation || fresh.empty() || !fresh.data()) { ++stats.refusals; return {}; }
        try {
            bool other_generation{};
            for (std::size_t i = 0; i < count_; ++i) {
                const auto& ready = lookup_[i];
                if (!(ready->KeyValue() == key)) continue;
                if (ready->Generation() != generation) { other_generation = true; continue; }
                if (ready->SourceBytes() != fresh.size() ||
                    std::memcmp(ready->Source().data(), fresh.data(), fresh.size()) != 0) {
                    ++stats.changed;
                    return {};
                }



                stats.busy_shared_hits += ready.use_count() > 1 ? 1u : 0u;
                ++stats.hits;
                Pin result = ready;
                Touch(i);
                return result;
            }
            if (other_generation) ++stats.refusals;
        } catch (...) { ++stats.refusals; }
        return {};
    }








    template<class CompareFullSource>
    Pin FindReadyCompared(const Key& key, std::size_t source_bytes,
                          std::uint64_t generation, CompareFullSource&& compare) noexcept {
        if (!generation || !source_bytes) { ++stats.refusals; return {}; }
        try {
            for (std::size_t i = 0; i < count_; ++i) {
                const auto& ready = lookup_[i];
                if (ready->Generation() != generation || !(ready->KeyValue() == key) ||
                    ready->SourceBytes() != source_bytes) continue;
                ++stats.direct_checks;
                if constexpr (std::is_invocable_v<CompareFullSource,
                        std::span<const std::uint8_t>, Gen5MemoryContentProof&>) {
                    if (!compare(ready->Source(), ready->content_proof_)) return {};
                } else if (!compare(ready->Source())) return {};
                ++stats.direct_hits;
                stats.direct_bytes += source_bytes;
                stats.busy_shared_hits += ready.use_count() > 1 ? 1u : 0u;
                ++stats.hits;
                Pin result = ready;
                Touch(i);
                return result;
            }
        } catch (...) { ++stats.refusals; }
        return {};
    }





    template<class CompareWindow>
    Pin FindReadyWindowCompared(const Key& key, std::size_t source_bytes,
            std::uint64_t generation, std::size_t offset, std::size_t bytes,
            CompareWindow&& compare) noexcept {
        if (!generation || !source_bytes || !bytes || offset > source_bytes ||
                bytes > source_bytes - offset) { ++stats.refusals; return {}; }
        try {
            for (std::size_t i = 0; i < count_; ++i) {
                const auto& ready = lookup_[i];
                if (ready->Generation() != generation || !(ready->KeyValue() == key) ||
                        ready->SourceBytes() != source_bytes) continue;
                ++stats.direct_checks;
                if (!compare(ready->Source().subspan(offset, bytes), ready->content_proof_)) return {};
                ++stats.direct_hits;
                stats.direct_bytes += bytes;
                stats.busy_shared_hits += ready.use_count() > 1 ? 1u : 0u;
                ++stats.hits;
                Pin result = ready;
                Touch(i);
                return result;
            }
        } catch (...) { ++stats.refusals; }
        return {};
    }

    Pin AdoptRetired(const Key& key, std::unique_ptr<std::uint8_t[]>& source,
                     std::size_t source_bytes, Resource& resource,
                     std::size_t allocation_bytes, std::uint64_t generation,
                     Gen5SharedSampledAdmission admission, Deleter deleter) noexcept {
        const auto refuse = [&]() -> Pin { ++stats.refusals; return {}; };
        if (!admission.retired_success || !admission.readonly_color_general ||
            !admission.creation_identity_admitted || !generation || !source || !source_bytes ||
            !allocation_bytes || !owner_limit_ || source_bytes > byte_limit_ ||
            allocation_bytes > byte_limit_ - source_bytes) return refuse();
        std::size_t replace = count_;
        try {
            for (std::size_t i = 0; i < count_; ++i)
                if (lookup_[i]->Generation() == generation && lookup_[i]->KeyValue() == key) {
                    replace = i; break;
                }
            if (replace == count_ && count_ >= owner_limit_) return refuse();
            if (!credits_) credits_ = std::make_shared<Credits>(byte_limit_, owner_limit_);
            auto owner = std::make_shared<Owner>(key, source_bytes, allocation_bytes,
                                                generation, std::move(deleter));
            const auto bytes = source_bytes + allocation_bytes;
            if (!credits_->Reserve(bytes)) return refuse();


            owner->source_ = std::move(source);
            owner->resource_ = std::move(resource);
            resource = Resource{};
            owner->credits_ = credits_;
            Pin result = std::move(owner);
            if (replace != count_) Remove(replace);
            for (auto i = count_; i; --i) lookup_[i] = std::move(lookup_[i - 1u]);
            lookup_[0] = result;
            ++count_;
            ++stats.admissions;
            return result;
        } catch (...) { return refuse(); }
    }




    void TrimIdleLookup(std::size_t entries_to_keep) noexcept {
        for (auto i = count_; i && count_ > entries_to_keep;) {
            --i;
            if (lookup_[i].use_count() == 1) Remove(i);
        }
    }
    void ClearLookup() noexcept {
        while (count_) Remove(count_ - 1u);
    }
};
}
#endif                         

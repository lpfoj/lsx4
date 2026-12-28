// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>
#include <memory>
#include <span>
#include <type_traits>
#include <utility>

namespace Lsx4::Ps5Desktop {

struct Gen5CpuLinearUploadLayout {
    std::size_t linear_bytes{}, buffer_offset{}, element_bytes{};
    bool operator==(const Gen5CpuLinearUploadLayout&) const = default;

    bool Valid() const noexcept {
        const bool element_ok = element_bytes == 1u || element_bytes == 2u ||
            element_bytes == 4u || element_bytes == 8u || element_bytes == 16u;
        const auto alignment = element_bytes > 4u ? element_bytes : 4u;
        return element_ok && linear_bytes && linear_bytes % element_bytes == 0u &&
            buffer_offset % alignment == 0u &&
            linear_bytes <= std::numeric_limits<std::size_t>::max() - buffer_offset;
    }
    bool ValidFor(std::size_t buffer_bytes) const noexcept {
        return Valid() && buffer_offset <= buffer_bytes &&
            linear_bytes <= buffer_bytes - buffer_offset;
    }
};





struct Gen5CpuLinearUploadAdmission {
    bool exclusive_private_idle_allocation{}, full_cpu_linear_initialized{},
        host_visible_coherent{}, transfer_src_only{}, mapped_and_bound{};
};







template<class Key, class Resource, class Deleter>
class Gen5CpuLinearUploadCache {
    static_assert(std::is_nothrow_default_constructible_v<Resource> &&
                  std::is_nothrow_move_assignable_v<Resource> &&
                  std::is_nothrow_destructible_v<Resource> &&
                  std::is_nothrow_destructible_v<Key>);
    static_assert(std::is_nothrow_copy_constructible_v<Deleter> &&
                  std::is_nothrow_move_constructible_v<Deleter> &&
                  std::is_nothrow_destructible_v<Deleter> &&
                  std::is_nothrow_invocable_v<Deleter&, Resource&>,
                  "Each owner needs its own by-value, nonthrowing destroy route");
public:
    static constexpr std::size_t MaxLiveOwners = 64u;
    static constexpr std::size_t MaxLiveBytes = 128u * 1024u * 1024u;
    static constexpr std::size_t MaxEntryBytes = 32u * 1024u * 1024u;
    static constexpr std::size_t MaxSourceBytes = 32u * 1024u * 1024u;
    struct Statistics {
        std::uint64_t admissions{}, finds{}, hits{}, busy_shared_hits{}, changed{}, refusals{};
    } stats;

private:
    struct SetupToken {};
    struct Credits {
        const std::size_t byte_limit, owner_limit;
        std::atomic<std::size_t> bytes{}, owners{};
        Credits(std::size_t byte_limit_, std::size_t owner_limit_) noexcept
            : byte_limit(byte_limit_), owner_limit(owner_limit_) {}
        bool Reserve(std::size_t size) noexcept {
            if (size > byte_limit) return false;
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
        friend class Gen5CpuLinearUploadCache;
        const Key key_;
        const Gen5CpuLinearUploadLayout layout_;
        const std::uint64_t generation_;
        const std::size_t source_bytes_, buffer_bytes_, allocation_bytes_;
        Deleter deleter_;
        std::unique_ptr<std::uint8_t[]> source_;
        Resource resource_{};
        std::shared_ptr<Credits> credits_;
    public:


        Owner(SetupToken, const Key& key, Gen5CpuLinearUploadLayout layout,
              std::size_t source_bytes, std::size_t buffer_bytes,
              std::size_t allocation_bytes, std::uint64_t generation, Deleter deleter)
            : key_(key), layout_(layout), generation_(generation), source_bytes_(source_bytes),
              buffer_bytes_(buffer_bytes), allocation_bytes_(allocation_bytes),
              deleter_(std::move(deleter)) {}
        Owner(const Owner&) = delete;
        Owner& operator=(const Owner&) = delete;
        ~Owner() noexcept {
            if (!credits_) return;
            deleter_(resource_);
            source_.reset();

            credits_->Release(source_bytes_ + allocation_bytes_);
        }
        const Key& KeyValue() const noexcept { return key_; }
        const Gen5CpuLinearUploadLayout& LayoutValue() const noexcept { return layout_; }
        std::span<const std::uint8_t> Source() const noexcept { return {source_.get(), source_bytes_}; }
        std::size_t SourceBytes() const noexcept { return source_bytes_; }
        const Resource& ResourceValue() const noexcept { return resource_; }
        std::uint64_t Generation() const noexcept { return generation_; }
        std::size_t AllocationBytes() const noexcept { return allocation_bytes_; }
        std::size_t BufferBytes() const noexcept { return buffer_bytes_; }
        std::size_t LinearBytes() const noexcept { return layout_.linear_bytes; }
        std::size_t BufferOffset() const noexcept { return layout_.buffer_offset; }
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
    explicit Gen5CpuLinearUploadCache(std::size_t byte_limit = MaxLiveBytes,
                                     std::size_t owner_limit = MaxLiveOwners) noexcept
        : byte_limit_(byte_limit > MaxLiveBytes ? MaxLiveBytes : byte_limit),
          owner_limit_(owner_limit > MaxLiveOwners ? MaxLiveOwners : owner_limit) {}
    Gen5CpuLinearUploadCache(const Gen5CpuLinearUploadCache&) = delete;
    Gen5CpuLinearUploadCache& operator=(const Gen5CpuLinearUploadCache&) = delete;
    Gen5CpuLinearUploadCache(Gen5CpuLinearUploadCache&& other) noexcept
        : Gen5CpuLinearUploadCache(other.byte_limit_, other.owner_limit_) {
        *this = std::move(other);
    }
    Gen5CpuLinearUploadCache& operator=(Gen5CpuLinearUploadCache&& other) noexcept {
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

    Pin FindReady(const Key& key, Gen5CpuLinearUploadLayout layout,
                  std::span<const std::uint8_t> fresh, std::uint64_t generation) noexcept {
        ++stats.finds;
        if (!layout.Valid() || !generation || fresh.empty() || !fresh.data() ||
            fresh.size() > MaxSourceBytes) { ++stats.refusals; return {}; }
        try {
            bool other_generation{};
            for (std::size_t i = 0; i < count_; ++i) {
                const auto& ready = lookup_[i];
                if (!(ready->KeyValue() == key) || !(ready->LayoutValue() == layout)) continue;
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





    Pin SealCpuInitialized(const Key& key, Gen5CpuLinearUploadLayout layout,
                           std::unique_ptr<std::uint8_t[]>& source, std::size_t source_bytes,
                           Resource& resource, std::size_t buffer_bytes,
                           std::size_t allocation_bytes, std::uint64_t generation,
                           Gen5CpuLinearUploadAdmission admission, Deleter deleter) noexcept {
        const auto refuse = [&]() -> Pin { ++stats.refusals; return {}; };
        if (!admission.exclusive_private_idle_allocation || !admission.full_cpu_linear_initialized ||
            !admission.host_visible_coherent || !admission.transfer_src_only ||
            !admission.mapped_and_bound || !layout.ValidFor(buffer_bytes) || !generation ||
            !source || !source_bytes || source_bytes > MaxSourceBytes || !owner_limit_ ||
            allocation_bytes < buffer_bytes || source_bytes > MaxEntryBytes ||
            allocation_bytes > MaxEntryBytes - source_bytes || source_bytes > byte_limit_ ||
            allocation_bytes > byte_limit_ - source_bytes) return refuse();
        std::size_t replace = count_;
        try {
            for (std::size_t i = 0; i < count_; ++i)
                if (lookup_[i]->Generation() == generation && lookup_[i]->KeyValue() == key &&
                    lookup_[i]->LayoutValue() == layout) { replace = i; break; }
            if (replace == count_ && count_ >= owner_limit_) return refuse();
            if (!credits_) credits_ = std::make_shared<Credits>(byte_limit_, owner_limit_);
            auto owner = std::make_shared<Owner>(SetupToken{}, key, layout, source_bytes,
                buffer_bytes, allocation_bytes, generation, std::move(deleter));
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

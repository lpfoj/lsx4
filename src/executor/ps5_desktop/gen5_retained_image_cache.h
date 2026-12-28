// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <list>
#include <memory>
#include <new>
#include <span>
#include <utility>

namespace Lsx4::Ps5Desktop {

inline constexpr std::size_t Gen5GraphicsSampledEntryLimit(
        const bool sampled_enabled, const bool capacity_experiment) noexcept {
    return sampled_enabled && capacity_experiment ? 256u : 64u;
}






template<class Key, class Resource>
class Gen5RetainedImageCache {
public:
    struct Statistics {
        std::uint64_t requests{}, hits{}, changed{}, hit_source_bytes{};
    } stats;

    explicit Gen5RetainedImageCache(std::size_t budget = 256u * 1024u * 1024u,
                                   std::size_t entries = 64u)
        : budget_(budget), entry_limit_(entries) {}

    bool CanCapture(std::size_t source_size) const {
        return entry_limit_ && source_size && source_size <= budget_ / 2;
    }




    template<class Destroy>
    bool SetEntryLimit(std::size_t entries, Destroy&& destroy) {
        if (entries > 256u) return false;
        while (entries_.size() > entries) {
            auto& last = entries_.back();
            destroy(last.resource);
            retained_bytes_ -= last.source_size + last.allocation_bytes;
            entries_.pop_back();
        }
        entry_limit_ = entries;
        return true;
    }

    template<class Destroy>
    bool Take(const Key& key, std::span<const std::uint8_t> fresh,
              Resource& resource, std::unique_ptr<std::uint8_t[]>& snapshot,
              Destroy&& destroy) {
        ++stats.requests;
        if (fresh.empty()) return false;
        for (auto it = entries_.begin(); it != entries_.end(); ++it) {
            if (it->key != key) continue;
            const bool same = fresh.size() == it->source_size &&
                std::memcmp(fresh.data(), it->source.get(), fresh.size()) == 0;
            retained_bytes_ -= it->source_size + it->allocation_bytes;
            if (same) {
                resource = std::move(it->resource);
                snapshot = std::move(it->source);
                ++stats.hits;
                stats.hit_source_bytes += fresh.size();
            } else {
                ++stats.changed;
                destroy(it->resource);
            }
            entries_.erase(it);
            return same;
        }
        return false;
    }

#if defined(LSX4_PS5_DESKTOP_PATH)
    enum class RetiredRefreshResult { Miss, SameContents, ChangedContents };














    RetiredRefreshResult TakeRetiredForRefresh(const Key& key,
            std::span<const std::uint8_t> fresh, Resource& resource,
            std::unique_ptr<std::uint8_t[]>& snapshot) {
        static_assert(noexcept(std::declval<Resource&>() = std::declval<Resource&&>()),
            "Retired resource checkout must not throw after transferring ownership");
        ++stats.requests;
        if (fresh.empty() || snapshot) return RetiredRefreshResult::Miss;
        for (auto it = entries_.begin(); it != entries_.end(); ++it) {
            if (it->key != key) continue;
            if (fresh.size() != it->source_size || !it->source)
                return RetiredRefreshResult::Miss;
            const bool same = std::memcmp(fresh.data(), it->source.get(), fresh.size()) == 0;
            resource = std::move(it->resource);
            snapshot = std::move(it->source);
            retained_bytes_ -= it->source_size + it->allocation_bytes;
            if (same) {
                ++stats.hits;
                stats.hit_source_bytes += fresh.size();
            } else {
                ++stats.changed;
            }
            entries_.erase(it);
            return same ? RetiredRefreshResult::SameContents : RetiredRefreshResult::ChangedContents;
        }
        return RetiredRefreshResult::Miss;
    }
#endif



    template<class Destroy>
    bool Return(const Key& key, std::unique_ptr<std::uint8_t[]>& snapshot,
                std::size_t source_size, Resource& resource,
                std::size_t allocation_bytes, bool retired, Destroy&& destroy) {
        if (!retired || !snapshot || !CanCapture(source_size) ||
            !allocation_bytes || allocation_bytes > budget_ - source_size) return false;
        const auto bytes = source_size + allocation_bytes;


        for (auto it = entries_.begin(); it != entries_.end();) {
            if (it->key == key) {
                retained_bytes_ -= it->source_size + it->allocation_bytes;
                destroy(it->resource);
                it = entries_.erase(it);
            } else ++it;
        }
        while (!entries_.empty() &&
               (entries_.size() >= entry_limit_ || retained_bytes_ > budget_ - bytes)) {
            auto& last = entries_.back();
            retained_bytes_ -= last.source_size + last.allocation_bytes;
            destroy(last.resource);
            entries_.pop_back();
        }
        try {



            entries_.emplace_front();
        } catch (const std::bad_alloc&) {
            return false;
        }
        auto& entry = entries_.front();
        entry.key = key;
        entry.source_size = source_size;
        entry.allocation_bytes = allocation_bytes;
        entry.source = std::move(snapshot);
        entry.resource = std::move(resource);
        resource = {};
        retained_bytes_ += bytes;
        return true;
    }

    template<class Destroy>
    void Clear(Destroy&& destroy) {
        for (auto& entry : entries_) destroy(entry.resource);
        entries_.clear();
        retained_bytes_ = 0;
    }
    std::size_t RetainedBytes() const { return retained_bytes_; }
    std::size_t EntryCount() const { return entries_.size(); }
    std::size_t EntryLimit() const { return entry_limit_; }

private:
    struct Entry {
        Key key{};
        Resource resource{};
        std::size_t source_size{}, allocation_bytes{};
        std::unique_ptr<std::uint8_t[]> source;
    };
    std::size_t budget_{}, entry_limit_{}, retained_bytes_{};
    std::list<Entry> entries_;
};

}

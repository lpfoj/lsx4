// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "agc_sampled_mip_zero.h"
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <list>
#include <memory>
#include <new>
#include <span>
#include <utility>

namespace Lsx4::Ps5Desktop {

using Gen5ImageUploadKey = std::array<std::uint64_t, 16>;

inline Gen5ImageUploadKey MakeGen5ImageUploadKey(std::uint64_t address,
        std::uint32_t tile, std::uint32_t width, std::uint32_t height,
        std::uint32_t bytes, std::uint32_t depth, std::size_t guest_slice,
        std::size_t linear_slice, const AgcSampledMipZero& mip) {
    return {address, tile, width, height, bytes, depth, guest_slice, linear_slice,
        mip.active, mip.total_bytes, mip.offset, mip.bytes,
        mip.decode_width, mip.decode_height, mip.x, mip.y};
}





class Gen5ImageUploadCache {
public:
    struct Statistics {
        std::uint64_t requests{}, hits{}, copied_bytes{},generated_bytes{};
    } stats;

    explicit Gen5ImageUploadCache(std::size_t budget = 64u * 1024u * 1024u,
                                 std::size_t entries = 32u,
                                 std::size_t entry_bytes = 16u * 1024u * 1024u)
        : budget_(budget), entry_limit_(entries), max_entry_bytes_(entry_bytes) {}

    template<class Generate>
    bool Upload(bool enabled, const Gen5ImageUploadKey& key,
                std::span<const std::uint8_t> source,
                std::span<std::uint8_t> destination, Generate&& generate) {


        if (!enabled || !entry_limit_ || destination.size() < 4096u ||
            source.size() > budget_ || destination.size() > budget_ - source.size() ||
            source.empty()) return generate();
        const auto bytes = source.size() + destination.size();
        if (bytes > max_entry_bytes_) return generate();
        ++stats.requests;
        for (auto it = entries_.begin(); it != entries_.end(); ++it) {
            if (it->key != key) continue;
            if (it->source_size == source.size() && it->output_size == destination.size() &&
                std::memcmp(it->source.get(), source.data(), source.size()) == 0) {
                std::memcpy(destination.data(), it->output.get(), destination.size());
                ++stats.hits;
                stats.copied_bytes += destination.size();
                entries_.splice(entries_.begin(), entries_, it);
                return true;
            }
            if (it->source_size == source.size() && it->output_size == destination.size()) {




                if (!generate()) {
                    retained_bytes_ -= it->source_size + it->output_size;
                    entries_.erase(it);
                    return false;
                }
                std::memcpy(it->source.get(), source.data(), source.size());
                std::memcpy(it->output.get(), destination.data(), destination.size());
                stats.generated_bytes += destination.size();
                entries_.splice(entries_.begin(), entries_, it);
                return true;
            }
            retained_bytes_ -= it->source_size + it->output_size;
            entries_.erase(it);
            break;
        }

        if (!generate()) return false;
        stats.generated_bytes+=destination.size();
        while (!entries_.empty() &&
               (entries_.size() >= entry_limit_ || retained_bytes_ > budget_ - bytes)) {
            retained_bytes_ -= entries_.back().source_size + entries_.back().output_size;
            entries_.pop_back();
        }
        try {
            Entry entry{key, source.size(), destination.size(),
                std::unique_ptr<std::uint8_t[]>(new std::uint8_t[source.size()]),
                std::unique_ptr<std::uint8_t[]>(new std::uint8_t[destination.size()])};
            std::memcpy(entry.source.get(), source.data(), source.size());
            std::memcpy(entry.output.get(), destination.data(), destination.size());
            entries_.push_front(std::move(entry));
            retained_bytes_ += bytes;
        } catch (const std::bad_alloc&) {

        }
        return true;
    }

    std::size_t RetainedBytes() const { return retained_bytes_; }
    std::size_t EntryCount() const { return entries_.size(); }
    void Clear() {
        entries_.clear();
        retained_bytes_ = 0;
    }

private:
    struct Entry {
        Gen5ImageUploadKey key;
        std::size_t source_size{}, output_size{};
        std::unique_ptr<std::uint8_t[]> source, output;
    };
    std::size_t budget_{}, entry_limit_{}, max_entry_bytes_{},retained_bytes_{};
    std::list<Entry> entries_;
};

}

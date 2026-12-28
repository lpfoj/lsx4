// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "agc_sampled_mip_zero.h"
#include "gen5_gpu_detile_plan.h"
#include "gen5_gpu_pattern_detile.h"
#include <list>

namespace Lsx4::Ps5Desktop {
inline constexpr bool Gen5FreshGpuSourceWorthDispatch(std::size_t bytes) noexcept {
    return bytes >= 1024u * 1024u;
}


template<class Key, std::size_t Capacity = 256>
class Gen5FreshUploadSelection {
    std::array<Key, Capacity> keys_{};
    std::size_t count_{}, next_{};
public:
    bool Contains(const Key& key) const noexcept {
        for (std::size_t i = 0; i < count_; ++i) if (keys_[i] == key) return true;
        return false;
    }
    void Remember(const Key& key) noexcept {
        if (Contains(key)) return;
        keys_[next_] = key;
        next_ = (next_ + 1u) % Capacity;
        count_ = std::min(count_ + 1u, Capacity);
    }
};

struct Gen5FreshDetileShape {
    std::uint32_t mode{}, width{}, height{}, bytes{}, depth{};
    std::size_t parent_bytes{}, linear_bytes{};
    AgcSampledMipZero mip{};
    bool pattern_tiled{};
    bool operator==(const Gen5FreshDetileShape& q) const noexcept {
        return mode == q.mode && width == q.width && height == q.height && bytes == q.bytes &&
            depth == q.depth && parent_bytes == q.parent_bytes && linear_bytes == q.linear_bytes &&
            mip.active == q.mip.active && mip.total_bytes == q.mip.total_bytes &&
            mip.offset == q.mip.offset && mip.bytes == q.mip.bytes &&
            mip.decode_width == q.mip.decode_width && mip.decode_height == q.mip.decode_height &&
            mip.x == q.mip.x && mip.y == q.mip.y && pattern_tiled == q.pattern_tiled;
    }
};
struct Gen5FreshDetilePlan {
    Gen5GpuDetilePlan gpu;
    std::size_t offset{}, bytes{};
};




inline bool MakeGen5FreshDetilePlan(const Gen5FreshDetileShape& s,
        Gen5FreshDetilePlan& out, Gen5DetilePatternReader pattern_reader = nullptr) {
    out = {};
    if (!s.width || !s.height || !s.bytes || !s.depth ||
            std::uint64_t(s.width) * s.height * s.bytes * s.depth != s.linear_bytes ||
            s.linear_bytes < 4096u) return false;
    Gen5FreshDetilePlan p;
    const auto make = [&](unsigned width, unsigned height, std::size_t source,
            std::size_t destination, Gen5GpuDetilePlan& plan, unsigned depth) {
        return s.pattern_tiled
            ? MakeGen5PatternDetilePlan(s.mode, width, height, s.bytes, source,
                destination, plan, depth, pattern_reader)
            : MakeGen5GpuDetilePlan(s.mode, width, height, s.bytes, source,
                destination, plan, depth);
    };
    p.bytes = s.parent_bytes;
    if (!s.mip.active) {
        if (!make(s.width, s.height, s.parent_bytes, s.linear_bytes, p.gpu, s.depth)) return false;
    } else {
        const auto& m = s.mip;
        if (s.depth != 1u || m.total_bytes != s.parent_bytes || !m.bytes ||
                m.offset > s.parent_bytes || m.bytes > s.parent_bytes - m.offset ||
                m.x > m.decode_width || m.y > m.decode_height ||
                s.width > m.decode_width - m.x || s.height > m.decode_height - m.y ||
                (std::uint64_t(s.width) * s.bytes) % 4u) return false;
        Gen5GpuDetilePlan decoded;
        if (!make(m.decode_width, m.decode_height,
                static_cast<std::size_t>(m.bytes),
                std::size_t(m.decode_width) * m.decode_height * s.bytes, decoded, 1u)) return false;
        p.offset = static_cast<std::size_t>(m.offset);
        p.bytes = static_cast<std::size_t>(m.bytes);
        p.gpu = decoded;
        p.gpu.width = s.width; p.gpu.height = s.height;
        p.gpu.linear_slice_bytes = static_cast<std::uint32_t>(s.linear_bytes);
        p.gpu.linear_bytes = s.linear_bytes;
        p.gpu.word_count = static_cast<std::uint32_t>(s.linear_bytes / 4u);
        p.gpu.tables.resize(std::size_t(s.width) + 2u * s.height + 1u);
        for (std::uint32_t x = 0; x < s.width; ++x)
            p.gpu.tables[x] = decoded.tables[x + m.x];
        for (std::uint32_t y = 0; y < s.height; ++y) {
            p.gpu.tables[s.width + y] = decoded.tables[decoded.width + y + m.y];
            p.gpu.tables[s.width + s.height + y] = decoded.tables[decoded.width + decoded.height + y + m.y];
        }
        p.gpu.tables[s.width + 2u * s.height] = decoded.tables[decoded.width + 2u * decoded.height];
    }
    out = std::move(p);
    return true;
}



class Gen5FreshDetilePlans {
    struct Entry { Gen5FreshDetileShape key; Gen5FreshDetilePlan plan; };
    std::list<Entry> entries_;
    std::size_t bytes_{};
public:
    static constexpr std::size_t MaxEntries = 32, MaxBytes = 1024u * 1024u;
    std::uint64_t requests{}, hits{}, misses{}, refusals{};
    bool Resolve(const Gen5FreshDetileShape& key, Gen5FreshDetilePlan& out,
            Gen5DetilePatternReader pattern_reader = nullptr) noexcept {
        ++requests;
        if (key.pattern_tiled && !pattern_reader) { ++refusals; return false; }
        try {
            for (auto at = entries_.begin(); at != entries_.end(); ++at) if (at->key == key) {
                auto copy = at->plan;
                entries_.splice(entries_.begin(), entries_, at);
                out = std::move(copy); ++hits; return true;
            }
            ++misses;
            Gen5FreshDetilePlan plan;
            if (!MakeGen5FreshDetilePlan(key, plan, pattern_reader)) { ++refusals; return false; }
            const auto charge = plan.gpu.tables.size() * sizeof(std::uint32_t);
            if (charge <= MaxBytes) {
                auto copy = plan;
                entries_.push_front({key, std::move(copy)});
                bytes_ += charge;
                while (entries_.size() > MaxEntries || bytes_ > MaxBytes) {
                    bytes_ -= entries_.back().plan.gpu.tables.size() * sizeof(std::uint32_t);
                    entries_.pop_back();
                }
            }
            out = std::move(plan); return true;
        } catch (...) { ++refusals; return false; }
    }
};
}
#endif

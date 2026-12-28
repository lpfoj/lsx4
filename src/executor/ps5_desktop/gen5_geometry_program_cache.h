// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_barycentric_geometry.h"
#include <list>
#include <new>

namespace Lsx4::Ps5Desktop {
class Gen5GeometryProgramCache {
public:
    static constexpr std::size_t MaxEntries = 64;
    static constexpr std::size_t MaxBytes = 4u * 1024u * 1024u;
    struct Statistics {
        std::uint64_t requests{}, hits{}, lowerings{}, failures{}, evictions{}, refusals{};
    } stats;

    explicit Gen5GeometryProgramCache(std::size_t limit = MaxEntries,
                                     std::size_t budget = MaxBytes)
        : limit_(std::min(limit, MaxEntries)), budget_(std::min(budget, MaxBytes)) {}

    bool Resolve(std::span<const std::uint32_t> vertex,
                 std::span<const std::uint32_t> pixel, std::uint32_t primitive,
                 const Gen5GeometryLimits& limits, Gen5GeometryBridge& output,
                 std::string& error) {
        ++stats.requests;
        const auto hash = Hash(vertex, pixel);
        for (auto at = entries_.begin(); at != entries_.end(); ++at) {
            if (at->hash != hash || at->primitive != primitive ||
                !SameLimits(at->limits, limits) ||
                !SameWords(at->vertex, vertex) || !SameWords(at->pixel, pixel)) continue;
            try {
                Gen5GeometryBridge ready = at->bridge;
                output = std::move(ready);
                entries_.splice(entries_.begin(), entries_, at);
                ++stats.hits;
                return true;
            } catch (const std::bad_alloc&) { break; }
        }
        ++stats.lowerings;
        if (!LowerGen5BarycentricsWithGeometry(vertex, pixel, primitive, limits, output, error)) {
            ++stats.failures;
            return false;
        }
        if (!limit_ || !budget_) { ++stats.refusals; return true; }
        try {
            Entry entry;
            entry.hash = hash;
            entry.primitive = primitive;
            entry.limits = limits;
            entry.vertex.assign(vertex.begin(), vertex.end());
            entry.pixel.assign(pixel.begin(), pixel.end());
            entry.bridge = output;
            entry.bytes = sizeof(Entry) + sizeof(void*) * 2u + sizeof(std::uint32_t) *
                (entry.vertex.capacity() + entry.pixel.capacity() +
                 entry.bridge.pixel.capacity() + entry.bridge.geometry.capacity());
            if (entry.bytes > budget_) { ++stats.refusals; return true; }
            entries_.push_front(std::move(entry));
            bytes_ += entries_.front().bytes;
            while (entries_.size() > limit_ || bytes_ > budget_) {
                bytes_ -= entries_.back().bytes;
                entries_.pop_back();
                ++stats.evictions;
            }
        } catch (const std::bad_alloc&) { ++stats.refusals; }
        return true;
    }

    void Clear() { entries_.clear(); bytes_ = 0; }
    std::size_t Bytes() const { return bytes_; }
    std::size_t Count() const { return entries_.size(); }

private:
    struct Entry {
        std::uint64_t hash{};
        std::uint32_t primitive{};
        Gen5GeometryLimits limits{};
        std::vector<std::uint32_t> vertex, pixel;
        Gen5GeometryBridge bridge;
        std::size_t bytes{};
    };
    static bool SameLimits(const Gen5GeometryLimits& a, const Gen5GeometryLimits& b) {
        return a.input_components == b.input_components && a.output_components == b.output_components &&
            a.total_output_components == b.total_output_components && a.output_vertices == b.output_vertices &&
            a.fragment_input_components == b.fragment_input_components;
    }
    static bool SameWords(const std::vector<std::uint32_t>& a, std::span<const std::uint32_t> b) {
        return a.size() == b.size() && std::equal(a.begin(), a.end(), b.begin());
    }
    static std::uint64_t Hash(std::span<const std::uint32_t> vertex,
                              std::span<const std::uint32_t> pixel) {
        std::uint64_t hash = UINT64_C(1469598103934665603);
        for (const auto code : {vertex, pixel}) {
            hash = (hash ^ code.size()) * UINT64_C(1099511628211);
            for (const auto word : code) hash = (hash ^ word) * UINT64_C(1099511628211);
        }
        return hash;
    }
    std::list<Entry> entries_;
    std::size_t limit_{}, budget_{}, bytes_{};
};
}
#endif

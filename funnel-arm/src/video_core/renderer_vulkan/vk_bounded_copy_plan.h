// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <cstdint>
#include <limits>
#include <optional>
#include <span>
#include <vector>

namespace Vulkan::BoundedCopy {
struct Control {
    std::uint32_t destination, source, end_inclusive;
};
static_assert(sizeof(Control) == 12);
struct Region {
    std::uint64_t source, destination, size;
};

// Exact semantics of the recognized 64-lane copy kernel, not the older
// fefebf9f kernel: inclusive end, a 64-lane cap and an additional destination
// user-data limit. Refuse integer wrap/OOB/overlap instead of inventing an order
// for racing invocations. Offsets in the result are guest-relative bytes.
inline std::optional<std::vector<Region>> Plan(std::span<const Control> controls,
                                             std::uint64_t source_base,
                                             std::uint64_t source_bytes,
                                             std::uint64_t destination_base,
                                             std::uint64_t destination_bytes,
                                             std::uint32_t destination_limit) {
    constexpr auto Max = std::numeric_limits<std::uint64_t>::max();
    if (controls.size() > 65536 || source_bytes > Max - source_base ||
        destination_bytes > Max - destination_base) {
        return std::nullopt;
    }
    struct Interval { std::uint64_t begin, end; };
    std::vector<Interval> reads, writes;
    std::vector<Region> result;
    reads.reserve(controls.size()); writes.reserve(controls.size());
    result.reserve(controls.size());
    for (const auto& c : controls) {
        const std::uint64_t lanes = std::min<std::uint64_t>(64, std::uint64_t{c.end_inclusive} + 1);
        // The source read occurs even for lanes rejected by destination_limit.
        if (lanes - 1 > std::numeric_limits<std::uint32_t>::max() - c.source ||
            lanes - 1 > std::numeric_limits<std::uint32_t>::max() - c.destination) {
            return std::nullopt;
        }
        const std::uint64_t src = std::uint64_t{c.source} * 4;
        const std::uint64_t dst = std::uint64_t{c.destination} * 4;
        if (src > source_bytes || lanes * 4 > source_bytes - src) {
            return std::nullopt;
        }
        reads.push_back({source_base + src, source_base + src + lanes * 4});
        const std::uint64_t count = c.destination < destination_limit
            ? std::min<std::uint64_t>(lanes, destination_limit - c.destination) : 0;
        if (!count) continue;
        if (dst > destination_bytes || count * 4 > destination_bytes - dst) {
            return std::nullopt;
        }
        writes.push_back({destination_base + dst, destination_base + dst + count * 4});
        if (!result.empty() && result.back().source + result.back().size == src &&
            result.back().destination + result.back().size == dst) {
            result.back().size += count * 4;
        } else {
            result.push_back({src, dst, count * 4});
        }
    }
    const auto order = [](const Interval& a, const Interval& b) { return a.begin < b.begin; };
    std::sort(reads.begin(), reads.end(), order);
    std::sort(writes.begin(), writes.end(), order);
    for (std::size_t i = 1; i < writes.size(); ++i) {
        if (writes[i].begin < writes[i - 1].end) return std::nullopt;
    }
    std::size_t r = 0;
    for (const auto& w : writes) {
        while (r < reads.size() && reads[r].end <= w.begin) ++r;
        if (r < reads.size() && reads[r].begin < w.end) return std::nullopt;
    }
    return result;
}
} // namespace Vulkan::BoundedCopy

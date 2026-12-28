// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_memory_content_proof.h"
#include <atomic>
#include <cstdint>
#include <limits>
#include <span>

namespace Lsx4::Ps5Desktop {
struct Gen5CapturedSnapshotStatistics {
    std::atomic<std::uint64_t> retained_calls{}, captured_calls{}, hits{}, comparisons{}, compared_bytes{},
        captures{}, captured_bytes{}, writes{};
};

inline std::uint64_t NextGen5CapturedVersion(std::atomic<std::uint64_t>& next) noexcept {
    auto value = next.load(std::memory_order_relaxed);
    while (value && value != std::numeric_limits<std::uint64_t>::max())
        if (next.compare_exchange_weak(value,value+1,std::memory_order_relaxed)) return value;
    return 0;
}




template<class Compare>
bool CompareGen5CapturedSnapshot(std::uint64_t address, std::span<const std::uint8_t> captured,
        std::uint64_t version, std::span<const std::uint8_t> expected,
        Gen5MemoryContentProof& proof, Compare&& compare, Gen5CapturedSnapshotStatistics& stats) {
    stats.captured_calls.fetch_add(1,std::memory_order_relaxed);
    if (!address || captured.empty() || !captured.data() || captured.size() != expected.size() ||
            !expected.data() || address > UINT64_MAX-expected.size()) { proof={}; return false; }
    if (version && proof.captured_version == version && proof.captured_source == captured.data() &&
            proof.address == address && proof.size == expected.size() && proof.expected == expected.data() &&
            !proof.session && !proof.gpu_gate) {
        stats.hits.fetch_add(1,std::memory_order_relaxed); return true;
    }
    proof={};stats.comparisons.fetch_add(1,std::memory_order_relaxed);
    stats.compared_bytes.fetch_add(expected.size(),std::memory_order_relaxed);
    const bool equal = compare(captured,expected);
    if (equal && version) {
        proof.address=address;proof.size=expected.size();proof.expected=expected.data();
        proof.captured_version=version;proof.captured_source=captured.data();
    }
    return equal;
}
}
#endif

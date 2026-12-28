// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_memory_content_proof.h"
#include <optional>
#include <span>

namespace Lsx4::Ps5Desktop {
struct Gen5GpuContentProofStatistics {
    std::uint64_t requests{}, hits{}, comparisons{}, unavailable{}, changed{};
};




template<class Coordinator, class Compare>
std::optional<bool> CompareGen5GpuReadableContent(Coordinator& coordinator,
        std::uint64_t address, std::span<const std::uint8_t> expected,
        Gen5MemoryContentProof& proof, Compare&& compare,
        Gen5GpuContentProofStatistics& stats) {
    ++stats.requests;
    if (proof.gpu_gate) {
        typename Coordinator::Ticket old{
            const_cast<typename Coordinator::Gate*>(
                static_cast<const typename Coordinator::Gate*>(proof.gpu_gate)), proof.gpu_version};
        if (proof.address == address && proof.size == expected.size() &&
            proof.expected == expected.data() &&
            coordinator.IsCpuReadableContent(old, address, expected.size())) {
            ++stats.hits;
            return true;
        }
        proof = {};
    }
    const auto ticket = coordinator.FindCpuReadableContent(address, expected.size());
    if (!ticket) { ++stats.unavailable; return std::nullopt; }
    proof = {};
    ++stats.comparisons;
    const bool equal = compare();
    if (equal && coordinator.IsCpuReadableContent(ticket, address, expected.size())) {
        proof.address = address;
        proof.size = expected.size();
        proof.expected = expected.data();
        proof.gpu_gate = ticket.gate;
        proof.gpu_version = ticket.version;
    } else if (equal) ++stats.changed;
    return equal;
}
}
#endif

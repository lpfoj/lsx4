// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <span>

namespace Lsx4::Ps5Desktop {

struct Gen5PendingRetileRun { std::size_t offset{}, bytes{}; };



inline bool Gen5PreservedRangesValid(std::size_t size,
        std::span<const Gen5PendingRetileRun> active) {
    if (!size || active.empty() || active.size() > 16384u) return false;
    std::size_t end{};
    for (const auto& run : active) {
        if (!run.bytes || (run.offset | run.bytes) % 4u || run.offset < end ||
            run.offset > size || run.bytes > size-run.offset) return false;
        end = run.offset+run.bytes;
    }
    return true;
}

inline bool Gen5ByteRangesDisjoint(const void* a, std::size_t a_size,
                                  const void* b, std::size_t b_size) {
    const auto aa = reinterpret_cast<std::uintptr_t>(a);
    const auto bb = reinterpret_cast<std::uintptr_t>(b);
    if (!a || !b || aa > UINTPTR_MAX-a_size || bb > UINTPTR_MAX-b_size) return false;
    return aa+a_size <= bb || bb+b_size <= aa;
}




inline bool Gen5ReadPreservedRangesFromSource(std::span<const std::uint8_t> source,
        std::span<std::uint8_t> output, std::span<const Gen5PendingRetileRun> active,
        std::span<std::uint8_t> oracle = {}) {
    const auto size = output.size();
    if (source.size() != size || !Gen5PreservedRangesValid(size, active) ||
        !Gen5ByteRangesDisjoint(source.data(), size, output.data(), size) ||
        (!oracle.empty() && (oracle.size() != size ||
            !Gen5ByteRangesDisjoint(oracle.data(), size, output.data(), size) ||
            !Gen5ByteRangesDisjoint(oracle.data(), size, source.data(), size)))) return false;
    if (!oracle.empty()) {
        std::memcpy(oracle.data(), source.data(), size);
        source = oracle;
    }
    std::size_t end{};
    for (const auto& run : active) {
        if (run.offset != end)
            std::memcpy(output.data()+end, source.data()+end, run.offset-end);
        end = run.offset+run.bytes;
    }
    if (end != size) std::memcpy(output.data()+end, source.data()+end, size-end);
    return true;
}

}

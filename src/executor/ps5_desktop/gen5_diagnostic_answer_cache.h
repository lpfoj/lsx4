// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstddef>
#include <cstdint>

namespace Lsx4::Ps5Desktop {



template<std::size_t Capacity = 256>
class Gen5DiagnosticAnswerCache {
    static_assert(Capacity && (Capacity & (Capacity - 1u)) == 0u);
    struct Entry { const char* name{}; std::int64_t checked_ms{-1}; bool value{}; };
    std::array<Entry, Capacity> entries_{};
public:
    template<class Loader>
    bool Resolve(const char* name, std::int64_t now, Loader&& loader) {
        if (!name) return false;
        const auto key = reinterpret_cast<std::uintptr_t>(name);
        const auto first = ((key >> 3u) ^ (key >> 11u)) & (Capacity - 1u);
        Entry* selected = &entries_[first];
        for (std::size_t i = 0; i < Capacity; ++i) {
            auto& entry = entries_[(first + i) & (Capacity - 1u)];
            if (!entry.name || entry.name == name) { selected = &entry; break; }
        }


        if (selected->name != name || selected->checked_ms < 0 ||
                now < selected->checked_ms || now - selected->checked_ms >= 2000) {
            const bool value = loader(name);
            *selected = {name, now, value};
        }
        return selected->value;
    }
};
}

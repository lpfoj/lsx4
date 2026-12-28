// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <string_view>

namespace Lsx4::Ps5Desktop {

inline constexpr std::size_t ExactNidBytes = 11;



template <std::size_t Count>
class ExactNidIndex {
public:
    static constexpr std::size_t NidBytes = ExactNidBytes;
    static constexpr std::size_t NotFound = Count;
    static constexpr std::size_t BucketCount = [] {
        std::size_t size = 1;
        while (size < Count * 2 + 1) size *= 2;
        return size;
    }();

    template <class Table>
    constexpr explicit ExactNidIndex(const Table& entries) {
        for (std::size_t ordinal = 0; ordinal < Count; ++ordinal) {
            const std::string_view name = [&] {
                if constexpr (requires { entries[ordinal].first; })
                    return std::string_view(entries[ordinal].first);
                else
                    return std::string_view(entries[ordinal]);
            }();

            if (name.size() != NidBytes) continue;
            keys_[ordinal] = Encode(name);
            auto bucket = Hash(keys_[ordinal]) & (BucketCount - 1);
            for (std::size_t probe = 0; probe < BucketCount; ++probe) {
                if (slots_[bucket] == 0) {
                    slots_[bucket] = ordinal + 1;
                    break;
                }

                if (keys_[slots_[bucket] - 1] == keys_[ordinal]) break;
                bucket = (bucket + 1) & (BucketCount - 1);
            }
        }
    }

    [[nodiscard]] constexpr std::size_t Find(std::string_view name) const {
        if (name.size() != NidBytes) return NotFound;
        const auto key = Encode(name);
        auto bucket = Hash(key) & (BucketCount - 1);
        for (std::size_t probe = 0; probe < BucketCount; ++probe) {
            const auto entry = slots_[bucket];
            if (entry == 0) return NotFound;

            if (keys_[entry - 1] == key) return entry - 1;
            bucket = (bucket + 1) & (BucketCount - 1);
        }
        return NotFound;
    }

private:
    struct Key {
        std::uint64_t first{};
        std::uint32_t last{};
        constexpr bool operator==(const Key&) const = default;
    };
    static constexpr Key Encode(std::string_view name) {
        Key key;

        for (unsigned i = 0; i < 8; ++i)
            key.first |= std::uint64_t(static_cast<unsigned char>(name[i])) << (i * 8);
        for (unsigned i = 0; i < 3; ++i)
            key.last |= std::uint32_t(static_cast<unsigned char>(name[8 + i])) << (i * 8);
        return key;
    }
    static constexpr std::uint64_t Hash(Key key) {
        auto hash = key.first ^ (std::uint64_t(key.last) * 0x9e3779b97f4a7c15ull);
        hash = (hash ^ (hash >> 30)) * 0xbf58476d1ce4e5b9ull;
        hash = (hash ^ (hash >> 27)) * 0x94d049bb133111ebull;
        return hash ^ (hash >> 31);
    }
    std::array<Key, Count> keys_{};
    std::array<std::size_t, BucketCount> slots_{};
};

template <class Entry, std::size_t Count>
constexpr auto MakeExactNidIndex(const Entry (&entries)[Count]) {
    return ExactNidIndex<Count>(entries);
}
template <class Entry, std::size_t Count>
constexpr auto MakeExactNidIndex(const std::array<Entry, Count>& entries) {
    return ExactNidIndex<Count>(entries);
}

}

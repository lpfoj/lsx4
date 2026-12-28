// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <charconv>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string_view>

namespace MemoryPatcher {
// A bounded whole-instruction check, performed before any writes in a patch.
// Accepting the exact replacement also permits idempotent application when an
// older diagnostic repository already applied the same patch. Never accept a
// mixture of original and replacement bytes within an instruction.
inline bool BundledInstructionMatches(std::span<const std::uint8_t> image,
                                      std::string_view address,
                                      std::string_view original,
                                      std::string_view replacement) {
    if (address.starts_with("0x")) {
        address.remove_prefix(2);
    }
    std::uint64_t absolute{};
    const auto parsed = std::from_chars(address.data(), address.data() + address.size(),
                                        absolute, 16);
    if (address.empty() || parsed.ec != std::errc{} ||
        parsed.ptr != address.data() + address.size() || absolute < 0x400000) {
        return false;
    }
    const auto offset = absolute - 0x400000;
    if (original.empty() || original.size() % 2 != 0 ||
        replacement.size() != original.size() || offset > image.size() ||
        original.size() / 2 > image.size() - offset) {
        return false;
    }
    const auto matches = [&](std::string_view hex) {
        bool equal = true;
        for (std::size_t i = 0; i < hex.size(); i += 2) {
            unsigned byte{};
            const auto value = std::from_chars(hex.data() + i, hex.data() + i + 2, byte, 16);
            if (value.ec != std::errc{} || value.ptr != hex.data() + i + 2 || byte > 255) {
                return false;
            }
            equal &= image[static_cast<std::size_t>(offset) + i / 2] == byte;
        }
        return equal;
    };
    return matches(original) || matches(replacement);
}
} // namespace MemoryPatcher

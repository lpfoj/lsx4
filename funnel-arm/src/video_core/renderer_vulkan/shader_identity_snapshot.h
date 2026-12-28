// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <cstring>
#include <span>
#include <vector>
#include "common/types.h"

namespace Vulkan {
// At most 16 MiB for the existing 4096-entry cache. Larger/non-canonical
// programs keep the metadata scanner. Compare bytes, not a collision-prone
// abbreviated hash: this also detects an earlier metadata record after reuse.
inline constexpr size_t MaxExactShaderIdentityBytes = 4096;

inline std::vector<u8> CaptureExactShaderIdentity(const u32* code, size_t code_bytes,
                                                 size_t metadata_offset,
                                                 size_t metadata_bytes) {
    if (!code || code_bytes == 0 || code_bytes > MaxExactShaderIdentityBytes ||
        metadata_offset > MaxExactShaderIdentityBytes || metadata_bytes == 0 ||
        metadata_bytes > MaxExactShaderIdentityBytes - metadata_offset) {
        return {};
    }
    u32 header{};
    std::memcpy(&header, code, sizeof(header));
    if (header == 0xBEEB03FF) {
        return {}; // Preserve the canonical O(1) guard.
    }
    const size_t size = std::max(code_bytes, metadata_offset + metadata_bytes);
    const auto* bytes = reinterpret_cast<const u8*>(code);
    return {bytes, bytes + size};
}

inline bool ExactShaderIdentityMatches(const u32* code, std::span<const u8> snapshot) {
    return code && !snapshot.empty() && snapshot.size() <= MaxExactShaderIdentityBytes &&
           std::memcmp(code, snapshot.data(), snapshot.size()) == 0;
}
} // namespace Vulkan

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <cstdint>
#include <cstring>
#include <limits>
#include <span>

namespace Shader {

// Diagnostic only: follow one contiguous descriptor's immutable portable recipe.
// Never call this as a replacement for flattening or binding a guest resource.
struct SharpSourceObservation {
    enum Status : unsigned { Unsupported, Inline, Readable, ReadFailed, Unstable };
    Status status{Unsupported};
    std::uint64_t address{};
    std::array<std::uint32_t, 8> words{};
};

template <class Nodes, class Copies, class Reader>
SharpSourceObservation ObserveSharpSource(std::uint32_t sharp_idx,
                                         std::span<const std::uint32_t> user_data,
                                         const Nodes& nodes, const Copies& copies,
                                         Reader&& read) {
    SharpSourceObservation out;
    if (copies.size() > 4096 || nodes.size() > 4096 ||
        sharp_idx > std::numeric_limits<std::uint32_t>::max() - 8) {
        return out;
    }
    std::array<std::uint32_t, 8> source_nodes{}, source_offsets{};
    unsigned found{};
    for (const auto& copy : copies) {
        if (copy.dst_off_dw >= sharp_idx && copy.dst_off_dw - sharp_idx < 8) {
            const unsigned i = copy.dst_off_dw - sharp_idx;
            source_nodes[i] = copy.node;
            source_offsets[i] = copy.src_off_dw;
            found |= 1u << i; // Last copy wins, exactly as in the portable walker.
        }
    }
    if (!found && sharp_idx <= user_data.size() && user_data.size() - sharp_idx >= 8) {
        std::memcpy(out.words.data(), user_data.data() + sharp_idx, sizeof(out.words));
        out.status = SharpSourceObservation::Inline;
        return out;
    }
    if (found != 255 || source_nodes[0] >= nodes.size() ||
        source_offsets[0] > std::numeric_limits<std::uint32_t>::max() - 7) {
        return out;
    }
    for (unsigned i = 1; i < 8; ++i) {
        if (source_nodes[i] != source_nodes[0] || source_offsets[i] != source_offsets[0] + i) {
            return out;
        }
    }
    std::array<std::uint32_t, 16> chain{};
    unsigned count{};
    auto node = source_nodes[0];
    for (;;) {
        if (count == chain.size()) {
            return out;
        }
        chain[count++] = node;
        const auto parent = nodes[node].parent;
        if (parent < 0) {
            break;
        }
        if (static_cast<std::uint32_t>(parent) >= node) {
            return out; // Invalid, forward, or cyclic recipe; no speculative read.
        }
        node = static_cast<std::uint32_t>(parent);
    }
    std::uint64_t base{};
    while (count) {
        const auto& item = nodes[chain[--count]];
        const std::uint64_t offset = std::uint64_t(item.ptr_off_dw) * 4;
        std::uint64_t pointer{};
        if (item.parent < 0) {
            if (item.ptr_off_dw > user_data.size() || user_data.size() - item.ptr_off_dw < 2) {
                return out;
            }
            std::memcpy(&pointer, user_data.data() + item.ptr_off_dw, sizeof(pointer));
        } else {
            if (!base || offset > 0xffffffffffffULL - base - 7 ||
                !read(base + offset, &pointer, sizeof(pointer))) {
                out.status = SharpSourceObservation::ReadFailed;
                return out;
            }
        }
        base = pointer & 0xffffffffffffULL;
        if (!base || base > 0xfffffffffff8ULL) {
            out.status = SharpSourceObservation::ReadFailed;
            return out;
        }
    }
    const std::uint64_t offset = std::uint64_t(source_offsets[0]) * 4;
    if (base > 0xffffffffffe0ULL || offset > 0xffffffffffffULL - base - 31) {
        return out;
    }
    out.address = base + offset;
    std::array<std::uint32_t, 8> repeat{};
    if (!read(out.address, out.words.data(), sizeof(out.words)) ||
        !read(out.address, repeat.data(), sizeof(repeat))) {
        out.words = {};
        out.status = SharpSourceObservation::ReadFailed;
    } else {
        // This says only that the two payload reads agree; not that the guest
        // cannot modify the table before or after this bounded observation.
        out.status = out.words == repeat ? SharpSourceObservation::Readable
                                        : SharpSourceObservation::Unstable;
    }
    return out;
}

} // namespace Shader

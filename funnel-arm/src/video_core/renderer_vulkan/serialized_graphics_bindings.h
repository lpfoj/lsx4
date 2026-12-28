// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstddef>
#include <cstdint>
#include <limits>

namespace Vulkan {

// Permutation indices are local to a compilation history. Independently saved
// pipeline keys and shader metadata must agree before a restored pipeline can
// reach the driver. A mismatch is a cache miss, never a live negative decision.
template <typename Stages, typename Starts, typename Support>
bool SerializedGraphicsBindingsMatch(const Stages& stages, const Starts& starts,
                                    const Support& support) {
    if (stages.size() != starts.size()) {
        return false;
    }
    std::uint64_t binding{};
    std::size_t buffers{};
    std::size_t images{};
    for (std::size_t stage = 0; stage < stages.size(); ++stage) {
        const auto* info = stages[stage];
        if (!info) {
            continue;
        }
        if (starts[stage].unified != binding || starts[stage].buffer != buffers ||
            info->buffers.size() > support.storage_buffers.size() - buffers ||
            info->images.size() > support.image_bindings.size() - images) {
            return false;
        }
        buffers += info->buffers.size();
        binding += info->buffers.size();
        for (std::size_t image = 0; image < info->images.size(); ++image) {
            const auto count = support.image_bindings[images++];
            if (count == 0) {
                return false;
            }
            binding += count;
        }
        binding += info->samplers.size();
        if (binding > std::numeric_limits<std::uint32_t>::max()) {
            return false;
        }
    }
    return buffers == support.storage_buffers.size() &&
           images == support.image_bindings.size();
}

} // namespace Vulkan

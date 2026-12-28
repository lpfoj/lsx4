// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <cstdint>
#include <deque>
#include <optional>
#include <unordered_map>

namespace Vulkan {

// Only allocation handles are retained, never descriptor contents. The caller
// rewrites every binding before binding the returned set. Identity is the unique
// pipeline lifetime, NOT a recyclable VkDescriptorSetLayout handle.
template <class Handle>
class RetiredDescriptorCache {
public:
    struct Entry {
        Handle set;
        std::uint32_t pool;
        std::uint64_t tick;
    };

    void Add(std::uint64_t identity, Handle set, std::uint32_t pool) {
        entries[identity].push_front({set, pool, 0});
    }

    std::optional<Entry> Acquire(std::uint64_t identity, std::uint64_t completed,
                                 std::uint64_t recording, bool device_lost) {
        auto it = entries.find(identity);
        if (device_lost || it == entries.end() || it->second.empty()) return {};
        auto& queue = it->second;
        const auto front = queue.front();
        // A set cannot be updated twice in the same command-buffer epoch, even
        // if a malformed completion value claims that epoch has retired.
        if (front.tick > completed || front.tick >= recording) return {};
        queue.pop_front();
        Entry used{front.set, front.pool, recording};
        queue.push_back(used);
        return used;
    }

    // Called only after the ENTIRE owning pool's last use has retired, before
    // resetting it. Remove handles before Vulkan invalidates them.
    void ForgetPool(std::uint32_t pool) {
        for (auto it = entries.begin(); it != entries.end();) {
            std::erase_if(it->second, [pool](const Entry& e) { return e.pool == pool; });
            if (it->second.empty()) it = entries.erase(it);
            else ++it;
        }
    }

private:
    std::unordered_map<std::uint64_t, std::deque<Entry>> entries;
};
} // namespace Vulkan

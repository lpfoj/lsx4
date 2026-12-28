// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstddef>
#include <list>
#include <unordered_map>
#include <utility>

namespace Lsx4::Ps5Desktop {



template <class Key, class Value, std::size_t Capacity>
class BoundedShaderCache {
    static_assert(Capacity > 0);
    using Nodes = std::list<std::pair<Key, Value>>;
    Nodes recent;
    std::unordered_map<Key, typename Nodes::iterator> index;

public:
    BoundedShaderCache() = default;
    BoundedShaderCache(const BoundedShaderCache&) = delete;
    BoundedShaderCache& operator=(const BoundedShaderCache&) = delete;
    BoundedShaderCache(BoundedShaderCache&&) = delete;
    BoundedShaderCache& operator=(BoundedShaderCache&&) = delete;

    Value Find(const Key& key) {
        const auto found = index.find(key);
        if (found == index.end()) {
            return {};
        }
        recent.splice(recent.begin(), recent, found->second);
        return found->second->second;
    }

    void Insert(const Key& key, Value value) {
        if (const auto found = index.find(key); found != index.end()) {
            found->second->second = std::move(value);
            recent.splice(recent.begin(), recent, found->second);
            return;
        }
        recent.emplace_front(key, std::move(value));
        try {
            index.emplace(key, recent.begin());
        } catch (...) {
            recent.pop_front();
            throw;
        }
        if (recent.size() > Capacity) {
            index.erase(recent.back().first);
            recent.pop_back();
        }
    }

    std::size_t Size() const { return index.size(); }
    void Clear() { index.clear(); recent.clear(); }
};

}

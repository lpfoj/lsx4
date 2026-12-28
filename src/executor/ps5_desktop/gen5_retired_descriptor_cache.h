// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_retired_command_cache.h"
#include <array>
#include <tuple>

namespace Lsx4::Ps5Desktop {



template<class Device, class Pool>
class Gen5RetiredDescriptorCache {
public:
    struct Shape {
        std::uint32_t sets{};

        std::array<std::uint32_t, 4> counts{};
        bool operator==(const Shape&) const = default;
        bool Valid() const noexcept {
            if (!sets || sets > 2u) return false;
            std::uint32_t sum{};
            for (auto n : counts) { if (n > 1024u) return false; sum += n; }
            return sum != 0u && sum <= 1024u;
        }
    };
    struct Resource { Device device{}; std::uint64_t generation{}; Pool pool{}; Shape shape{}; };
    struct Statistics { std::uint64_t checkouts{}, hits{}, returns{}, reset_failures{}; } stats;

    template<class Reset, class Destroy>
    bool Take(bool enabled, Device device, std::uint64_t generation, bool failed,
              const Shape& shape, Resource& out, Reset&& reset, Destroy&& destroy) {
        if (!enabled || !device || !generation || failed || !shape.Valid() || out.pool) return false;
        ++stats.checkouts;
        Resource candidate;
        if (!storage_.Take(Key{device, generation, shape}, candidate)) return false;
        if (!reset(candidate)) { ++stats.reset_failures; destroy(candidate); return false; }
        out = std::exchange(candidate, {});
        ++stats.hits;
        return true;
    }
    template<class Destroy>
    bool Return(bool enabled, Device device, std::uint64_t generation,
                Resource& resource, const Gen5CommandRetirementProof& proof, Destroy&& destroy) {
        if (!enabled || !device || !generation || resource.device != device ||
                resource.generation != generation || !resource.pool || !resource.shape.Valid() ||
                !proof.submitted || !proof.retired || !proof.operation_succeeded ||
                proof.queued_owner || proof.permanently_failed) return false;
        if (!storage_.Return(Key{device, generation, resource.shape}, resource, 1u, true,
                             std::forward<Destroy>(destroy))) return false;
        ++stats.returns;
        return true;
    }




    template<class Reset, class Destroy>
    bool TakeCompatible(bool enabled, Device device, std::uint64_t generation, bool failed,
              const Shape& shape, Resource& out, Reset&& reset, Destroy&& destroy) {
        if (!enabled || !device || !generation || failed || !shape.Valid() || out.pool) return false;
        ++stats.checkouts;
        Resource candidate;
        if (!storage_.TakeCompatible([&](const Key& key) {
                if (std::get<0>(key) != device || std::get<1>(key) != generation) return false;
                const auto& capacity = std::get<2>(key);
                if (!capacity.Valid() || capacity.sets < shape.sets) return false;
                for (std::size_t n = 0; n < shape.counts.size(); ++n)
                    if (capacity.counts[n] < shape.counts[n]) return false;
                return true;
            }, candidate)) return false;
        if (!reset(candidate)) { ++stats.reset_failures; destroy(candidate); return false; }
        out = std::exchange(candidate, {});
        ++stats.hits;
        return true;
    }
    template<class Destroy> void Clear(Destroy&& destroy) { storage_.Clear(std::forward<Destroy>(destroy)); }
    std::size_t Count() const { return storage_.Count(); }
private:
    using Key = std::tuple<Device, std::uint64_t, Shape>;
    Gen5RetiredResourcePool<Key, Resource> storage_{64u, 64u};
};
}
#endif

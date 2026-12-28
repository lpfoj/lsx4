// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "gen5_retired_resource_pool.h"
#include <utility>

namespace Lsx4::Ps5Desktop {

struct Gen5CommandRetirementProof {
    bool submitted{};
    bool retired{};
    bool operation_succeeded{};
    bool queued_owner{};
    bool permanently_failed{};
};





template<class Device, class CommandPool, class CommandBuffer, class Fence, std::size_t Capacity = 8u>
class Gen5RetiredCommandCache {
public:
    struct Resource {
        Device device{};
        CommandPool pool{};
        CommandBuffer command_buffer{};
        Fence fence{};
    };
    struct Statistics {
        std::uint64_t checkouts{}, hits{}, returns{}, reset_failures{};
    } stats;

    template<class ResetCommand, class ResetFence, class Destroy>
    bool Take(bool enabled, Device device, CommandPool pool, bool failed,
              Resource& out, ResetCommand&& reset_command,
              ResetFence&& reset_fence, Destroy&& destroy) {
        if (!enabled || !device || !pool || failed || out.command_buffer || out.fence)
            return false;
        ++stats.checkouts;
        Resource candidate;
        if (!storage_.Take(Owner{device, pool}, candidate)) return false;


        if (!reset_command(candidate) || !reset_fence(candidate)) {
            ++stats.reset_failures;
            destroy(candidate);
            return false;
        }
        out = std::exchange(candidate, {});
        ++stats.hits;
        return true;
    }

    template<class Destroy>
    bool Return(bool enabled, Device device, CommandPool pool,
                Resource& resource, const Gen5CommandRetirementProof& proof,
                Destroy&& destroy) {
        if (!enabled || !device || !pool || resource.device != device ||
            resource.pool != pool || !resource.command_buffer || !resource.fence ||
            !proof.submitted || !proof.retired || !proof.operation_succeeded ||
            proof.queued_owner || proof.permanently_failed)
            return false;
        if (!storage_.Return(Owner{device, pool}, resource, 1u, true,
                             std::forward<Destroy>(destroy))) return false;
        ++stats.returns;
        return true;
    }

    template<class Destroy> void Clear(Destroy&& destroy) {
        storage_.Clear(std::forward<Destroy>(destroy));
    }
    std::size_t Count() const { return storage_.Count(); }
private:
    using Owner = std::pair<Device, CommandPool>;

    Gen5RetiredResourcePool<Owner, Resource> storage_{Capacity, Capacity};
};

}

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstddef>
#include <cstdint>

namespace Lsx4::Ps5Desktop {






struct Gen5PendingPoolReleaseProof {
    bool active_before{}, dirty_before{}, stale_before{};
    std::uint64_t publishes_before{}, publishes_after{};
    bool publish_result{}, retirement_proven{};
};

inline bool Gen5PendingPoolPublicationCompleted(
        const Gen5PendingPoolReleaseProof& proof) noexcept {
    return proof.active_before && proof.dirty_before && !proof.stale_before &&
        proof.publish_result && proof.retirement_proven &&
        proof.publishes_after == proof.publishes_before + std::uint64_t{1};
}





struct Gen5PendingAllocationPoolAdmission {
    bool enabled{}, allocation_eligible{};
    bool device_live{}, same_device{}, device_failed{};
    bool handles_complete{};
    std::size_t allocation_bytes{};
};

inline bool Gen5CanReturnPendingAllocation(
        const Gen5PendingPoolReleaseProof& proof,
        const Gen5PendingAllocationPoolAdmission& admission) noexcept {
    return Gen5PendingPoolPublicationCompleted(proof) && admission.enabled &&
        admission.allocation_eligible && admission.device_live &&
        admission.same_device && !admission.device_failed &&
        admission.handles_complete && admission.allocation_bytes != 0u;
}

}

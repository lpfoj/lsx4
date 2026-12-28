// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "gen5_deferred_draw_admission.h"
#include <array>
#include <cstddef>
#include <cstdint>
#include <span>
#include <utility>

namespace Lsx4::Ps5Desktop {

inline constexpr std::size_t Gen5JointPublicationExtraBytes = 64u * 1024u * 1024u;

inline bool Gen5JointPublicationAllocationFits(std::size_t allocated, std::uint64_t added) {
    return allocated <= Gen5JointPublicationExtraBytes &&
        added <= Gen5JointPublicationExtraBytes - allocated;
}



struct Gen5SubmitRetirementWitness {
    bool accepted{}, retired{}, device_lost{};
};

enum class Gen5JointPublicationAdmission {
    Off, NoDeferredDraws, SetupUnavailable, DrawLimit, ByteLimit,
    InvalidHandle, DuplicateCommand, Ready,
};





template<class Command, class Fence>
class Gen5JointPublicationPlan {
public:
    static Gen5JointPublicationPlan Build(bool enabled, bool setup_ready,
            std::span<const Command> deferred, std::size_t retained_bytes,
            Command publication, Fence publication_fence) {
        Gen5JointPublicationPlan plan;
        if (!enabled) return plan;
        if (deferred.empty()) return plan.Refuse(Gen5JointPublicationAdmission::NoDeferredDraws);
        if (!setup_ready) return plan.Refuse(Gen5JointPublicationAdmission::SetupUnavailable);
        if (deferred.size() > Gen5DeferredDrawLimit)
            return plan.Refuse(Gen5JointPublicationAdmission::DrawLimit);
        if (retained_bytes > Gen5DeferredDrawBytes)
            return plan.Refuse(Gen5JointPublicationAdmission::ByteLimit);
        if (!publication || !publication_fence)
            return plan.Refuse(Gen5JointPublicationAdmission::InvalidHandle);
        for (std::size_t i = 0; i < deferred.size(); ++i) {
            if (!deferred[i]) return plan.Refuse(Gen5JointPublicationAdmission::InvalidHandle);
            if (deferred[i] == publication)
                return plan.Refuse(Gen5JointPublicationAdmission::DuplicateCommand);
            for (std::size_t j = 0; j < i; ++j)
                if (deferred[i] == deferred[j])
                    return plan.Refuse(Gen5JointPublicationAdmission::DuplicateCommand);
        }
        for (const auto command : deferred) plan.commands_[plan.count_++] = command;
        plan.commands_[plan.count_++] = publication;
        plan.fence_ = publication_fence;
        plan.admission_ = Gen5JointPublicationAdmission::Ready;
        return plan;
    }

    bool Ready() const { return admission_ == Gen5JointPublicationAdmission::Ready; }
    Gen5JointPublicationAdmission Admission() const { return admission_; }
    std::span<const Command> Commands() const { return {commands_.data(), count_}; }
    Fence PublicationFence() const { return fence_; }

private:
    Gen5JointPublicationPlan Refuse(Gen5JointPublicationAdmission reason) {
        admission_ = reason;
        return *this;
    }
    std::array<Command, Gen5DeferredDrawLimit + 1u> commands_{};
    std::size_t count_{};
    Fence fence_{};
    Gen5JointPublicationAdmission admission_{Gen5JointPublicationAdmission::Off};
};




enum class Gen5JointPublicationCompletion {
    Rejected,
    Retired,
    RetiredError,
    DeviceLost,
    Pending,
};

inline Gen5JointPublicationCompletion Gen5JointPublicationClassify(
        const Gen5SubmitRetirementWitness& witness, bool operation_succeeded) {
    if (witness.device_lost) return Gen5JointPublicationCompletion::DeviceLost;
    if (!witness.accepted) return Gen5JointPublicationCompletion::Rejected;
    if (!witness.retired) return Gen5JointPublicationCompletion::Pending;
    return operation_succeeded ? Gen5JointPublicationCompletion::Retired :
        Gen5JointPublicationCompletion::RetiredError;
}

struct Gen5JointPublicationResult {
    Gen5JointPublicationCompletion completion{Gen5JointPublicationCompletion::Rejected};
    bool joint_attempted{};
    bool old_drain_failed{};

    bool CanPublish() const {
        return !old_drain_failed && completion == Gen5JointPublicationCompletion::Retired;
    }
    bool CanReleasePublication() const {
        return completion == Gen5JointPublicationCompletion::Rejected ||
            completion == Gen5JointPublicationCompletion::Retired ||
            completion == Gen5JointPublicationCompletion::RetiredError ||
            completion == Gen5JointPublicationCompletion::DeviceLost;
    }
};
















template<class Command, class Fence, class OldDrain, class OldPublication,
         class JointSubmitAndRetire, class ReleaseDraws>
Gen5JointPublicationResult Gen5SubmitJointPublication(
        const Gen5JointPublicationPlan<Command, Fence>& plan,
        OldDrain&& old_drain, OldPublication&& old_publication,
        JointSubmitAndRetire&& joint_submit_and_retire, ReleaseDraws&& release_draws) {
    if (!plan.Ready()) {
        if (!std::forward<OldDrain>(old_drain)())
            return {Gen5JointPublicationCompletion::Rejected, false, true};
        return {std::forward<OldPublication>(old_publication)(), false, false};
    }
    const auto completion = std::forward<JointSubmitAndRetire>(joint_submit_and_retire)(
        plan.Commands(), plan.PublicationFence());
    const Gen5JointPublicationResult result{completion, true, false};
    if (result.CanReleasePublication())
        std::forward<ReleaseDraws>(release_draws)(result.CanPublish());
    return result;
}

}

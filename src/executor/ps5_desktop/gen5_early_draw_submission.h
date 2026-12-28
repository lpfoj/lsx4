// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_deferred_draw_admission.h"
#include <array>
#include <cstddef>
#include <span>
#include <type_traits>
#include <utility>

namespace Lsx4::Ps5Desktop {


enum class Gen5EarlySubmitAcceptance { Rejected, Accepted, DeviceLost };
enum class Gen5EarlyDrawAdmission {
    Off, OwnershipUncommitted, AlreadyAttempted, Empty, DrawLimit, ByteLimit,
    InvalidHandle, DuplicateCommand, PrefixMismatch, FinalAttempted,
    DeviceLost, UnknownSubmission, Ready,
};

struct Gen5EarlyDrawAttempt {
    Gen5EarlyDrawAdmission admission{Gen5EarlyDrawAdmission::Off};
    Gen5EarlySubmitAcceptance acceptance{Gen5EarlySubmitAcceptance::Rejected};
    bool attempted{};
};




struct Gen5EarlyDrawOwnership {
    std::size_t accepted_prefix{}, unsubmitted_suffix{};
    bool valid{}, release_prefix{}, release_suffix{}, promote_prefix{}, publish{};
};

template<class Command, class Fence>
class Gen5EarlyDrawPlan {
public:
    bool Ready() const noexcept { return admission_ == Gen5EarlyDrawAdmission::Ready; }
    Gen5EarlyDrawAdmission Admission() const noexcept { return admission_; }
    std::span<const Command> Commands() const noexcept { return {commands_.data(), count_}; }
    Fence PublicationFence() const noexcept { return fence_; }
    std::size_t AcceptedPrefix() const noexcept { return prefix_; }
    std::size_t TotalDraws() const noexcept { return draws_; }
    std::size_t UnsubmittedDraws() const noexcept { return draws_ - prefix_; }
    bool IncludesPublication() const noexcept { return publication_; }

    bool RequiresRetirement() const noexcept { return Ready() && draws_ != 0; }

private:
    template<class> friend class Gen5EarlyDrawSubmission;
    std::array<Command, Gen5DeferredDrawLimit + 1> commands_{};
    std::array<Command, Gen5DeferredDrawLimit> draws_commands_{};
    std::size_t count_{}, prefix_{}, draws_{}, retained_bytes_{};
    Fence fence_{};
    bool publication_{};
    Gen5EarlyDrawAdmission admission_{Gen5EarlyDrawAdmission::Empty};
};






template<class Command>
class Gen5EarlyDrawSubmission {
    static_assert(std::is_trivially_copyable_v<Command>);
public:
    bool SetDrawLimit(std::size_t limit) noexcept {
        if (!limit || limit > Gen5DeferredDrawLimit) return false;
        if (limit == active_limit_) return true;
        if (accepted_ || early_attempted_ || final_attempted_ || device_lost_ ||
                unknown_submission_ || growing_rejected_) return false;
        active_limit_ = limit;
        return true;
    }
    std::size_t AcceptedPrefix() const noexcept { return accepted_; }
    bool PrefixAttempted() const noexcept { return early_attempted_; }
    bool FinalAttempted() const noexcept { return final_attempted_; }
    bool DeviceLost() const noexcept { return device_lost_; }
    bool UnknownSubmission() const noexcept { return unknown_submission_; }

    bool Fits(std::size_t total_count, std::size_t retained_bytes,
              std::size_t added_bytes) const noexcept {
        return !final_attempted_ && !device_lost_ && !unknown_submission_ &&
            total_count >= accepted_ && retained_bytes >= accepted_bytes_ &&
            Gen5DeferredDrawFits(total_count, retained_bytes, added_bytes, active_limit_);
    }






    template<class Submit>
    Gen5EarlyDrawAttempt TrySubmitPrefix(bool enabled, bool ownership_committed,
            std::span<const Command> all, std::size_t retained_bytes, Submit&& submit) noexcept {
        static_assert(std::is_nothrow_invocable_r_v<Gen5EarlySubmitAcceptance,
            Submit, std::span<const Command>>);
        if (!enabled) return {};
        if (!ownership_committed) return {Gen5EarlyDrawAdmission::OwnershipUncommitted};
        if (early_attempted_) return {Gen5EarlyDrawAdmission::AlreadyAttempted};
        auto admission = Validate(all, retained_bytes);
        if (admission != Gen5EarlyDrawAdmission::Ready) return {admission};
        early_attempted_ = true;
        const auto acceptance = std::forward<Submit>(submit)(all);
        RecordAcceptance(all, retained_bytes, acceptance);
        return {Gen5EarlyDrawAdmission::Ready, acceptance, true};
    }





    template<class Submit>
    Gen5EarlyDrawAttempt TrySubmitGrowingPrefix(bool enabled, bool ownership_committed,
            std::span<const Command> all, std::size_t retained_bytes,
            std::size_t minimum_added, Submit&& submit,
            bool batch_first_prefix = false) noexcept {
        static_assert(std::is_nothrow_invocable_r_v<Gen5EarlySubmitAcceptance,
            Submit, std::span<const Command>>);
        if (!enabled) return {};
        if (!ownership_committed) return {Gen5EarlyDrawAdmission::OwnershipUncommitted};
        const auto admission = Validate(all, retained_bytes);
        if (admission != Gen5EarlyDrawAdmission::Ready) return {admission};


        if (growing_rejected_ || (early_attempted_ && accepted_ == 0))
            return {Gen5EarlyDrawAdmission::AlreadyAttempted};
        if (!minimum_added || minimum_added > active_limit_)
            return {Gen5EarlyDrawAdmission::DrawLimit};
        const auto suffix = all.subspan(accepted_);
        if (suffix.empty() || ((accepted_ != 0 || batch_first_prefix) &&
                suffix.size() < minimum_added))
            return {Gen5EarlyDrawAdmission::Empty};
        early_attempted_ = true;
        const auto acceptance = std::forward<Submit>(submit)(suffix);
        RecordAcceptance(all, retained_bytes, acceptance);
        growing_rejected_ = acceptance == Gen5EarlySubmitAcceptance::Rejected;
        return {Gen5EarlyDrawAdmission::Ready, acceptance, true};
    }

    template<class Fence>
    Gen5EarlyDrawPlan<Command, Fence> BuildPublicationPlan(std::span<const Command> all,
            std::size_t retained_bytes, Command publication, Fence fence) const noexcept {
        return BuildPlan(all, retained_bytes, publication, fence, true);
    }




    template<class Fence>
    Gen5EarlyDrawPlan<Command, Fence> BuildDrainPlan(std::span<const Command> all,
            std::size_t retained_bytes, Fence fence) const noexcept {
        return BuildPlan(all, retained_bytes, Command{}, fence, false);
    }

    template<class Fence, class Submit>
    Gen5EarlyDrawAttempt TrySubmitFinal(const Gen5EarlyDrawPlan<Command, Fence>& plan,
            Submit&& submit) noexcept {
        static_assert(std::is_nothrow_invocable_r_v<Gen5EarlySubmitAcceptance,
            Submit, std::span<const Command>, Fence>);
        if (!plan.Ready()) return {plan.Admission()};
        const auto all = std::span<const Command>(plan.draws_commands_.data(), plan.draws_);
        const auto admission = Validate(all, plan.retained_bytes_);
        if (admission != Gen5EarlyDrawAdmission::Ready) return {admission};
        if (plan.prefix_ != accepted_) return {Gen5EarlyDrawAdmission::PrefixMismatch};


        final_attempted_ = true;
        const auto acceptance = std::forward<Submit>(submit)(plan.Commands(), plan.fence_);
        RecordAcceptance(all, plan.retained_bytes_, acceptance);
        final_accepted_ = acceptance == Gen5EarlySubmitAcceptance::Accepted;
        final_publication_ = final_accepted_ && plan.publication_;
        return {Gen5EarlyDrawAdmission::Ready, acceptance, true};
    }

    Gen5EarlyDrawOwnership Ownership(std::size_t total_count, bool all_accepted_retired,
            bool device_lost, bool operation_succeeded) const noexcept {
        if (total_count < accepted_ || total_count > active_limit_) return {};
        const bool lost = device_lost_ || device_lost;
        const bool safe = !unknown_submission_ && (accepted_ == 0 || all_accepted_retired);
        const bool success = !lost && !unknown_submission_ && all_accepted_retired &&
            operation_succeeded;
        return {accepted_, total_count - accepted_, true, lost || safe,
            !unknown_submission_ || lost, success && accepted_ != 0,
            success && final_publication_ && accepted_ == total_count};
    }



    bool ResetAfterRelease(bool all_accepted_retired, bool device_lost) noexcept {
        if (!(device_lost_ || device_lost) &&
            (unknown_submission_ || (accepted_ != 0 && !all_accepted_retired))) return false;
        const auto limit = active_limit_;
        *this = {};
        active_limit_ = limit;
        return true;
    }

private:
    Gen5EarlyDrawAdmission Validate(std::span<const Command> all,
            std::size_t retained_bytes) const noexcept {
        if (device_lost_) return Gen5EarlyDrawAdmission::DeviceLost;
        if (unknown_submission_) return Gen5EarlyDrawAdmission::UnknownSubmission;
        if (final_attempted_) return Gen5EarlyDrawAdmission::FinalAttempted;
        if (all.empty()) return Gen5EarlyDrawAdmission::Empty;
        if (all.size() > active_limit_) return Gen5EarlyDrawAdmission::DrawLimit;
        if (retained_bytes > Gen5DeferredDrawBytes) return Gen5EarlyDrawAdmission::ByteLimit;
        if (all.size() < accepted_ || retained_bytes < accepted_bytes_ ||
            (all.size() == accepted_ && retained_bytes != accepted_bytes_))
            return Gen5EarlyDrawAdmission::PrefixMismatch;
        for (std::size_t i = 0; i < all.size(); ++i) {
            if (!all[i]) return Gen5EarlyDrawAdmission::InvalidHandle;
            if (i < accepted_ && all[i] != accepted_commands_[i])
                return Gen5EarlyDrawAdmission::PrefixMismatch;
            for (std::size_t j = 0; j < i; ++j)
                if (all[i] == all[j]) return Gen5EarlyDrawAdmission::DuplicateCommand;
        }
        return Gen5EarlyDrawAdmission::Ready;
    }

    template<class Fence>
    Gen5EarlyDrawPlan<Command, Fence> BuildPlan(std::span<const Command> all,
            std::size_t retained_bytes, Command publication, Fence fence,
            bool include_publication) const noexcept {
        Gen5EarlyDrawPlan<Command, Fence> plan;
        plan.admission_ = Validate(all, retained_bytes);
        if (!plan.Ready()) return plan;
        if (!fence || (include_publication && !publication)) {
            plan.admission_ = Gen5EarlyDrawAdmission::InvalidHandle;
            return plan;
        }
        for (const auto command : all) {
            if (include_publication && command == publication) {
                plan.admission_ = Gen5EarlyDrawAdmission::DuplicateCommand;
                return plan;
            }
        }
        plan.prefix_ = accepted_;
        plan.draws_ = all.size();
        plan.retained_bytes_ = retained_bytes;
        for (std::size_t i = 0; i < all.size(); ++i) plan.draws_commands_[i] = all[i];
        for (std::size_t i = accepted_; i < all.size(); ++i)
            plan.commands_[plan.count_++] = all[i];
        if (include_publication) plan.commands_[plan.count_++] = publication;
        plan.fence_ = fence;
        plan.publication_ = include_publication;
        return plan;
    }

    void RecordAcceptance(std::span<const Command> all, std::size_t retained_bytes,
            Gen5EarlySubmitAcceptance acceptance) noexcept {
        if (acceptance == Gen5EarlySubmitAcceptance::Accepted) {
            for (std::size_t i = 0; i < all.size(); ++i) accepted_commands_[i] = all[i];
            accepted_ = all.size();
            accepted_bytes_ = retained_bytes;
        } else if (acceptance == Gen5EarlySubmitAcceptance::DeviceLost) {
            device_lost_ = true;
        } else if (acceptance != Gen5EarlySubmitAcceptance::Rejected) {

            unknown_submission_ = true;
        }
    }

    std::array<Command, Gen5DeferredDrawLimit> accepted_commands_{};
    std::size_t accepted_{}, accepted_bytes_{}, active_limit_{16u};
    bool early_attempted_{}, final_attempted_{}, final_accepted_{}, final_publication_{};
    bool device_lost_{}, unknown_submission_{}, growing_rejected_{};
};

}
#endif

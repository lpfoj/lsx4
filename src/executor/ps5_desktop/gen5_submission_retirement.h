// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_deferred_draw_admission.h"
#include "gen5_queued_producer.h"
#include "gen5_suspend_point.h"
#include <array>
#include <cstdint>
#include <memory>
#include <span>
#include <utility>

namespace Lsx4::Ps5Desktop {
#if defined(LSX4_PS5_OWNED_FLIP_HANDOFF)


struct Gen5RetiredFrame {
    virtual ~Gen5RetiredFrame() = default;
    virtual bool Finish() = 0;
};
#endif



class Gen5DcbCompletionBatch final {
    std::size_t pending_{};
public:
    static constexpr std::size_t Limit=64;
    std::size_t Pending() const noexcept { return pending_; }
    bool Full() const noexcept { return pending_==Limit; }
    bool DeferFollowing(bool following) noexcept {
        if(!following || Full())return false;
        ++pending_;return true;
    }
    std::size_t Take() noexcept { return std::exchange(pending_,0); }
};


class Gen5SubmissionRetirement final {
public:
    Gen5SubmissionRetirement() = default;
    Gen5SubmissionRetirement(const Gen5SubmissionRetirement&) = delete;
    Gen5SubmissionRetirement& operator=(const Gen5SubmissionRetirement&) = delete;
    Gen5SubmissionRetirement(Gen5SubmissionRetirement&&) noexcept = default;
    Gen5SubmissionRetirement& operator=(Gen5SubmissionRetirement&&) noexcept = default;

    Gen5SuspendPoint::Owner suspend_point;
    std::size_t completion_events{1};
#if defined(LSX4_PS5_OWNED_FLIP_HANDOFF)
    std::shared_ptr<Gen5RetiredFrame> frame;
#endif



    static constexpr std::size_t EndOfPipeInterruptLimit=64;
    bool SetEndOfPipeInterrupts(std::span<const std::uint32_t> contexts) noexcept {
        if(contexts.size()>end_of_pipe_interrupts_.size())return false;
        for(std::size_t i=0;i<contexts.size();++i)end_of_pipe_interrupts_[i]=contexts[i];
        end_of_pipe_interrupt_count_=contexts.size();
        return true;
    }
    std::span<const std::uint32_t> EndOfPipeInterrupts() const noexcept {
        return {end_of_pipe_interrupts_.data(),end_of_pipe_interrupt_count_};
    }

    bool Add(const std::shared_ptr<Gen5QueuedProducer>& producer) noexcept {
        if (!producer) return false;
        for (std::size_t i = 0; i < count_; ++i)
            if (producers_[i] == producer) return true;
        if (count_ == producers_.size()) return false;
        producers_[count_++] = producer;
        return true;
    }
    std::size_t Size() const noexcept { return count_; }
    bool AwaitRetirement() noexcept {
        bool success = true;

        for (std::size_t i = 0; i < count_; ++i)
            success = producers_[i]->AwaitRetirement() && success;
        return success;
    }
    bool AwaitRetirementFromCompletionWorker() noexcept {
        bool success=true;


        for (std::size_t i=0;i<count_;++i)
            success=producers_[i]->AwaitRetirementFromCompletionWorker() && success;
        return success;
    }
private:
    std::array<std::uint32_t,EndOfPipeInterruptLimit> end_of_pipe_interrupts_{};
    std::size_t end_of_pipe_interrupt_count_{};
    std::array<std::shared_ptr<Gen5QueuedProducer>, Gen5DeferredDrawLimit> producers_{};
    std::size_t count_{};
};
enum class Gen5SubmissionCapture { Refused, Captured, Failed };
}
#endif

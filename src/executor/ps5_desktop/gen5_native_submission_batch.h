// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <atomic>
#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <memory>
#include <mutex>
#include <span>
#include <thread>
#include <utility>

namespace Lsx4::Ps5Desktop {
template<class Native, std::size_t Capacity = 16>
class Gen5NativeSubmissionBatch final {
    using Preparation = Gen5QueuedProducer::Preparation;
    static constexpr std::size_t CommandsPerCohort = 2 * Gen5DeferredDrawLimit + 1;
    struct Job {
        std::shared_ptr<Native> native;
        Preparation resolution;
        std::array<VkCommandBuffer, CommandsPerCohort> commands{};
        std::size_t count{};
    };
public:
    enum class FlushSource : unsigned { Observer, Full, Threshold, Deadline, Shutdown, CompletionBoundary, Count };
    using TimingSelection = bool (*)() noexcept;
    using ObserverTrace = void (*)(std::size_t,std::size_t) noexcept;
    struct TimingStatistics {
        std::uint64_t samples{}, cohorts{}, age_ns{}, submit_wall_ns{}, max_age_ns{}, max_submit_wall_ns{};
        std::array<std::uint64_t,static_cast<unsigned>(FlushSource::Count)> reasons{};
    };
    enum class Admission { None, InvalidNative, InvalidCommands, WrongWaiter,
        AcceptedPrefix, NullCommand, Closed, TerminalFailure, NativeScheduled,
        ResolutionScheduled };
    explicit Gen5NativeSubmissionBatch(std::chrono::milliseconds maximum_delay = std::chrono::milliseconds(4),
            TimingSelection timing_selection = nullptr, ObserverTrace observer_trace = nullptr)
        : maximum_delay_(std::clamp(maximum_delay, std::chrono::milliseconds(1),
              std::chrono::milliseconds(1000))), timing_selection_(timing_selection),
          observer_trace_(observer_trace), worker_([this] { Run(); }) {}
    Gen5NativeSubmissionBatch(const Gen5NativeSubmissionBatch&) = delete;
    ~Gen5NativeSubmissionBatch() { Close(); }
    std::uintptr_t Domain() const noexcept { return reinterpret_cast<std::uintptr_t>(this); }
    static void RequestFlush(void* instance) noexcept {
        static_cast<Gen5NativeSubmissionBatch*>(instance)->Flush();
    }
    bool Enqueue(const std::shared_ptr<Native>& native, Preparation& resolution,
            std::span<const VkCommandBuffer> commands) noexcept {
        const auto refuse = [&](Admission why) { last_admission_.store(why); return false; };
        if (!native) return refuse(Admission::InvalidNative);
        if (commands.empty() || commands.size() > CommandsPerCohort) return refuse(Admission::InvalidCommands);
        if (!resolution.MatchesWaiter(native.get())) return refuse(Admission::WrongWaiter);
        if (native->ActualAcceptedPrefix()) return refuse(Admission::AcceptedPrefix);
        for (auto command : commands) if (!command) return refuse(Admission::NullCommand);
        for (;;) {
            std::unique_lock lock{mutex_};
            if (closed_) return refuse(Admission::Closed);
            if (terminal_failure_ != VK_SUCCESS) return refuse(Admission::TerminalFailure);
            if (count_ != Capacity) {
                auto& job = jobs_[(head_ + count_) % Capacity];
                if (!native->MarkScheduled(Domain(), this, RequestFlush)) return refuse(Admission::NativeScheduled);
                if (!resolution.MarkScheduled(Domain())) {
                    native->CancelScheduled(Domain()); return refuse(Admission::ResolutionScheduled);
                }
                job.native = native;
                std::copy(commands.begin(), commands.end(), job.commands.begin());
                job.count = commands.size();
                job.resolution = std::move(resolution);
                if (!count_) deadline_ = std::chrono::steady_clock::now() + maximum_delay_;
                ++count_;
                lock.unlock();
                changed_.notify_one();
                return true;
            }
            lock.unlock();
            Flush(FlushSource::Full);
        }
    }
    void Flush(FlushSource source = FlushSource::Observer) noexcept {
        const std::lock_guard submit_lock{submit_mutex_};
        std::array<Job, Capacity> batch;
        std::size_t size{};
        VkResult previous_failure{};
        bool timed{};
        std::chrono::steady_clock::time_point first_enqueued{}, submit_started{};
        {
            const std::lock_guard lock{mutex_};
            size = count_;
            timed = size && timing_selection_ && timing_selection_();
            if (timed) first_enqueued = deadline_ - maximum_delay_;
            for (std::size_t i = 0; i < size; ++i)
                batch[i] = std::move(jobs_[(head_ + i) % Capacity]);
            head_ = (head_ + size) % Capacity;
            count_ = 0;
            previous_failure = terminal_failure_;
        }
        if (!size) return;
        std::array<VkCommandBuffer, Capacity * CommandsPerCohort> commands{};
        std::array<Native*, Capacity> natives{};
        std::size_t command_count{};
        for (std::size_t i = 0; i < size; ++i) {
            natives[i] = batch[i].native.get();
            std::copy_n(batch[i].commands.begin(), batch[i].count, commands.begin() + command_count);
            command_count += batch[i].count;
        }


        if (timed && source==FlushSource::Observer && observer_trace_)
            observer_trace_(size,command_count);
        if (timed) submit_started = std::chrono::steady_clock::now();
        const auto result = previous_failure != VK_SUCCESS ? previous_failure :
            Native::SubmitScheduledBatch(batch[0].native,
                std::span(natives).first(size), std::span(commands).first(command_count), Domain());
        const auto submit_ended = timed ? std::chrono::steady_clock::now()
                                       : std::chrono::steady_clock::time_point{};
        if (previous_failure != VK_SUCCESS)
            for (auto* native : std::span(natives).first(size)) native->RejectScheduled(result);
        {
            const std::lock_guard lock{mutex_};
            if (previous_failure == VK_SUCCESS) ++submissions_;
            cohorts_ += size; commands_ += command_count;
            if (result != VK_SUCCESS) { ++failures_; terminal_failure_ = result; }
            if (timed) {
                const auto age = std::chrono::duration_cast<std::chrono::nanoseconds>(submit_started-first_enqueued).count();
                const auto submit = std::chrono::duration_cast<std::chrono::nanoseconds>(submit_ended-submit_started).count();
                if (age >= 0 && submit >= 0) {
                    ++timing_.samples; timing_.cohorts += size;
                    timing_.age_ns += static_cast<std::uint64_t>(age);
                    timing_.submit_wall_ns += static_cast<std::uint64_t>(submit);
                    timing_.max_age_ns = std::max(timing_.max_age_ns,static_cast<std::uint64_t>(age));
                    timing_.max_submit_wall_ns = std::max(timing_.max_submit_wall_ns,static_cast<std::uint64_t>(submit));
                    ++timing_.reasons[static_cast<unsigned>(source)];
                }
            }
        }
        for (std::size_t i = 0; i < size; ++i) {
            if (result == VK_SUCCESS) batch[i].resolution.Accept();
            else if (result == VK_ERROR_DEVICE_LOST) batch[i].resolution.DeviceLost();
            else batch[i].resolution.Reject();
        }
        changed_.notify_all();
    }
    void Close() noexcept {
        {
            const std::lock_guard lock{mutex_};
            closed_ = true;
        }
        changed_.notify_all();
        if (worker_.joinable()) worker_.join();
        Flush(FlushSource::Shutdown);
    }
    struct Statistics { std::uint64_t submissions{}, cohorts{}, commands{}, failures{}; TimingStatistics timing; };
    Statistics Stats() const noexcept {
        const std::lock_guard lock{mutex_};
        return {submissions_, cohorts_, commands_, failures_,timing_};
    }
    Admission LastAdmission() const noexcept { return last_admission_.load(); }
    VkResult TerminalResult() const noexcept {
        const std::lock_guard lock{mutex_};return terminal_failure_;
    }
private:
    void Run() noexcept {
        for (;;) {
            std::unique_lock lock{mutex_};
            changed_.wait(lock, [&] { return closed_ || count_; });
            if (closed_) return;
            changed_.wait_until(lock, deadline_, [&] { return closed_ || count_ >= Capacity / 2; });
            if (closed_) return;
            const auto source = count_ >= Capacity / 2 ? FlushSource::Threshold : FlushSource::Deadline;
            lock.unlock();
            Flush(source);
        }
    }
    std::array<Job, Capacity> jobs_{};
    std::size_t head_{}, count_{};
    bool closed_{};
    VkResult terminal_failure_{VK_SUCCESS};
    std::atomic<Admission> last_admission_{Admission::None};
    std::chrono::steady_clock::time_point deadline_{};
    std::uint64_t submissions_{}, cohorts_{}, commands_{}, failures_{};
    TimingStatistics timing_{};
    mutable std::mutex mutex_;
    std::mutex submit_mutex_;
    std::condition_variable changed_;
    const std::chrono::milliseconds maximum_delay_;
    const TimingSelection timing_selection_;
    const ObserverTrace observer_trace_;
    std::thread worker_;
};
}
#endif

// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <mutex>
#include <optional>
#include <thread>
#include <type_traits>
#include <utility>

namespace Lsx4::Ps5Desktop {









template<class Job, std::size_t Slots = 4, std::size_t ByteLimit = 64u << 20>
class Gen5CommandWorker {
    static_assert(Slots > 0 && ByteLimit > 0);
    static_assert(std::is_nothrow_move_constructible_v<Job>);
public:
    using Execute = bool (*)(void*, Job&);
    enum class Admission { Accepted, Unavailable, TooLarge, Failed };
    struct Statistics {
        std::uint64_t accepted{}, retired{}, failed{}, cancelled{}, full_waits{};
        std::size_t outstanding{}, bytes{}, peak_bytes{};
        bool running{}, stopping{}, poisoned{};
    };
    Gen5CommandWorker() = default;
    Gen5CommandWorker(const Gen5CommandWorker&) = delete;
    ~Gen5CommandWorker() { Stop(); }

    bool Start(Execute execute, void* context) noexcept {
        const std::lock_guard lifecycle{lifecycle_mutex_};
        const std::lock_guard lock{mutex_};
        if (worker_.joinable()) return !state_.stopping && !state_.poisoned &&
            execute_ == execute && context_ == context;
        if (!execute || state_.outstanding || state_.stopping || state_.poisoned) return false;
        execute_ = execute; context_ = context; state_ = {};
        head_ = tail_ = queued_ = 0;
        try {
            worker_ = std::thread([this] { Run(); });
            state_.running = true;
            return true;
        } catch (...) { execute_ = nullptr; context_ = nullptr; return false; }
    }

    Admission Submit(Job&& job, std::size_t bytes) {
        if (!bytes || bytes > ByteLimit) return Admission::TooLarge;
        std::unique_lock lock{mutex_};
        return SubmitLocked(job, bytes, lock);
    }



    bool Drain() {
        std::unique_lock lock{mutex_};
        changed_.wait(lock, [&] { return state_.outstanding == 0; });
        return !state_.poisoned && !state_.stopping;
    }

    void Stop() noexcept {
        const std::lock_guard lifecycle{lifecycle_mutex_};
        {
            const std::lock_guard lock{mutex_};
            state_.stopping = true;
            CancelQueuedLocked();
            changed_.notify_all();
        }


        if (worker_.joinable()) worker_.join();
        const std::lock_guard lock{mutex_};
        state_.running = false;
    }

    Statistics Snapshot() const {
        const std::lock_guard lock{mutex_};
        return state_;
    }


    bool ResetSession() noexcept {
        const std::lock_guard lifecycle{lifecycle_mutex_};
        const std::lock_guard lock{mutex_};
        if (worker_.joinable() || state_.outstanding || queued_) return false;
        state_ = {}; execute_ = nullptr; context_ = nullptr;
        head_ = tail_ = 0;
        return true;
    }
private:
    struct Slot { std::optional<Job> job; std::size_t bytes{}; };


    Admission SubmitLocked(Job& job, std::size_t bytes,
                            std::unique_lock<std::mutex>& lock) {
        const auto available = [&] {
            return state_.outstanding < Slots && bytes <= ByteLimit - state_.bytes;
        };
        if (state_.running && !state_.stopping && !state_.poisoned && !available())
            ++state_.full_waits;
        changed_.wait(lock, [&] {
            return !state_.running || state_.stopping || state_.poisoned || available();
        });
        if (state_.poisoned) return Admission::Failed;
        if (!state_.running || state_.stopping) return Admission::Unavailable;
        auto& slot = jobs_[tail_];
        slot.job.emplace(std::move(job)); slot.bytes = bytes;
        tail_ = (tail_ + 1) % Slots; ++queued_;
        ++state_.accepted; ++state_.outstanding; state_.bytes += bytes;
        if (state_.bytes > state_.peak_bytes) state_.peak_bytes = state_.bytes;
        changed_.notify_all();
        return Admission::Accepted;
    }
    void CancelQueuedLocked() noexcept {
        while (queued_) {
            auto& slot = jobs_[head_];
            state_.bytes -= slot.bytes; --state_.outstanding; ++state_.cancelled;
            slot.job.reset(); slot.bytes = 0;
            head_ = (head_ + 1) % Slots; --queued_;
        }
    }
    void Run() noexcept {
        for (;;) {
            std::optional<Job> job;
            std::size_t bytes{};
            {
                std::unique_lock lock{mutex_};
                changed_.wait(lock, [&] { return state_.stopping || state_.poisoned || queued_; });
                if (state_.stopping || state_.poisoned) break;
                auto& slot = jobs_[head_];
                job.emplace(std::move(*slot.job)); bytes = slot.bytes;
                slot.job.reset(); slot.bytes = 0;
                head_ = (head_ + 1) % Slots; --queued_;
            }
            bool completed = false;
            try { completed = execute_(context_, *job); } catch (...) {}

            job.reset();
            {
                const std::lock_guard lock{mutex_};
                state_.bytes -= bytes; --state_.outstanding;
                if (completed) ++state_.retired;
                else { ++state_.failed; state_.poisoned = true; CancelQueuedLocked(); }
                changed_.notify_all();
            }
        }
    }
    mutable std::mutex mutex_;
    std::mutex lifecycle_mutex_;
    std::condition_variable changed_;
    std::thread worker_;
    std::array<Slot, Slots> jobs_;
    std::size_t head_{}, tail_{}, queued_{};
    Execute execute_{};
    void* context_{};
    Statistics state_{};
};
}
#endif

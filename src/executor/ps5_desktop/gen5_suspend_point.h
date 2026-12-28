// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <condition_variable>
#include <memory>
#include <mutex>
#include <utility>

namespace Lsx4::Ps5Desktop {
class Gen5SuspendPoint final {
    struct Completion {
        std::mutex mutex;
        std::condition_variable changed;
        bool finished{}, retired{};
        void Finish(bool success) noexcept {
            { const std::lock_guard lock{mutex};
              if (finished) return;
              retired = success; finished = true; }
            changed.notify_all();
        }
        bool Wait() {
            std::unique_lock lock{mutex};
            changed.wait(lock, [&] { return finished; });
            return retired;
        }
    };
public:


    class Owner {
        friend class Gen5SuspendPoint;
        std::shared_ptr<Completion> completion_;
    public:
        Owner() = default;
        Owner(const Owner&) = delete;
        Owner& operator=(const Owner&) = delete;
        Owner(Owner&&) noexcept = default;
        Owner& operator=(Owner&& other) noexcept {
            if (this != &other) { Finish(false); completion_ = std::move(other.completion_); }
            return *this;
        }
        ~Owner() { Finish(false); }
        explicit operator bool() const noexcept { return bool(completion_); }
        void Finish(bool retired) noexcept {
            if (auto completion = std::move(completion_)) completion->Finish(retired);
        }
    };


    bool Acquire(Owner& owner) {
        if (owner) return false;
        std::shared_ptr<Completion> previous;
        { const std::lock_guard lock{mutex_};
          if (stopping_) return false;
          previous = previous_; }
        if (previous && !previous->Wait()) return false;
        std::shared_ptr<Completion> next;
        try { next = std::make_shared<Completion>(); }
        catch (const std::bad_alloc&) { return false; }
        const std::lock_guard lock{mutex_};
        if (stopping_ || previous_ != previous) return false;
        previous_ = next;
        owner.completion_ = std::move(next);
        return true;
    }
    void Stop() noexcept {
        std::shared_ptr<Completion> previous;
        { const std::lock_guard lock{mutex_}; stopping_ = true; previous = previous_; }
        if (previous) previous->Finish(false);
    }

    void ResetSession() noexcept {
        const std::lock_guard lock{mutex_};
        previous_.reset(); stopping_ = false;
    }
private:
    std::mutex mutex_;
    std::shared_ptr<Completion> previous_;
    bool stopping_{};
};
}
#endif

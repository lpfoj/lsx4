// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <functional>
#include <memory>
#include <mutex>
#include <thread>
#include <unordered_map>
#include <vector>

namespace Lsx4::Ps5Desktop {




inline constexpr bool AmprCompare(std::uint64_t value, std::uint64_t expected,
                                  std::uint8_t compare, bool counter) {
    const auto sign = UINT64_C(1) << (counter ? 31 : 63);
    switch (compare) {
    case 0: return value == expected;
    case 1: return value > expected;
    case 2: return value < expected;
    case 3: return value != expected;
    case 4: return ((value - expected) & sign) == 0;
    case 5: return (value ^ sign) > (expected ^ sign);
    case 6: return (value ^ sign) < (expected ^ sign);
    default: return false;
    }
}

class AmprCommandEngine {
public:
    static constexpr std::uint32_t InvalidArgument = 0x80020003;
    static constexpr std::uint32_t MemoryFault = 0x80020101;
    static constexpr std::uint32_t Cancelled = 0x8002007d;
    struct Command {
        enum class Kind { Action, WaitAddress, WaitCounter, WriteCounter };
        Kind kind{Kind::Action};
        std::uint64_t source{};
        std::uint64_t value{};
        std::uint8_t compare{};
        std::uint32_t offset{};
        std::function<std::uint32_t()> action;
    };
    struct Completion {
        std::mutex mutex;
        std::condition_variable condition;
        bool done{};
        std::uint32_t error{};
        std::uint32_t error_offset{};
    };
    using ReadAddress = std::function<bool(std::uint64_t, std::uint64_t&)>;
    using Publish = std::function<bool(std::uint32_t, std::uint32_t)>;

    explicit AmprCommandEngine(ReadAddress read)
        : read_address_(std::move(read)), worker_([this] { Run(); }) {}
    ~AmprCommandEngine() { Stop(); }
    AmprCommandEngine(const AmprCommandEngine&) = delete;
    AmprCommandEngine& operator=(const AmprCommandEngine&) = delete;

    std::shared_ptr<Completion> Submit(std::uint32_t priority,
        std::vector<Command> commands, Publish publish,
        std::function<bool(const std::shared_ptr<Completion>&)> admit = {},
        std::uint32_t domain = 0) {
        if (priority >= 7 || domain >= 2) return {};
        auto completion = std::make_shared<Completion>();
        std::lock_guard lock(mutex_);
        if (stopped_) return {};


        if (admit && !admit(completion)) return {};
        queues_[priority * 2 + domain].push_back({std::move(commands), 0, completion, std::move(publish)});
        condition_.notify_one();
        return completion;
    }

    static std::uint32_t Wait(const std::shared_ptr<Completion>& completion,
                              const std::atomic<bool>& cancel) {
        if (!completion) return InvalidArgument;
        std::unique_lock lock(completion->mutex);
        while (!completion->done && !cancel.load(std::memory_order_acquire)) {
            completion->condition.wait_for(lock, std::chrono::milliseconds(1));
        }
        return completion->done ? completion->error : Cancelled;
    }

    void Stop() {


        {
            std::lock_guard lock(mutex_);
            stopped_ = true;
        }
        condition_.notify_all();
        if (worker_.joinable()) worker_.join();
    }

private:
    struct Submission {
        std::vector<Command> commands;
        std::size_t cursor;
        std::shared_ptr<Completion> completion;
        Publish publish;
    };
    void Finish(Submission& submission, std::uint32_t error, std::uint32_t offset) {
        if (submission.publish && !submission.publish(error, offset)) error = MemoryFault;
        auto& completion = *submission.completion;
        {
            std::lock_guard lock(completion.mutex);
            completion.error = error;
            completion.error_offset = offset;

            completion.done = true;
        }
        completion.condition.notify_all();
    }
    bool Ready(const Command& command, std::uint32_t& error) {
        if (command.kind != Command::Kind::WaitAddress &&
            command.kind != Command::Kind::WaitCounter) return true;
        if (command.compare > 6 ||
            (command.kind == Command::Kind::WaitCounter &&
             (command.source >= counters_.size() || command.value > UINT32_MAX))) {
            error = InvalidArgument;
            return true;
        }
        std::uint64_t value{};
        if (command.kind == Command::Kind::WaitCounter) {
            value = counters_[command.source].load(std::memory_order_acquire);
        } else if (!read_address_ || !read_address_(command.source, value)) {
            error = MemoryFault;
            return true;
        }
        return AmprCompare(value, command.value, command.compare,
                           command.kind == Command::Kind::WaitCounter);
    }
    std::uint32_t Execute(const Command& command) {
        if (command.kind == Command::Kind::WriteCounter) {
            if (command.source >= 128) return InvalidArgument;
            counters_[command.source].store(static_cast<std::uint32_t>(command.value),
                                           std::memory_order_release);
        } else if (command.kind == Command::Kind::Action) {
            if (!command.action) return InvalidArgument;
            return command.action();
        }
        return 0;
    }
    void Run() {
        std::unique_lock lock(mutex_);
        while (!stopped_) {
            Submission* ready = nullptr;
            bool pending = false;
            std::uint32_t error = 0;
            for (auto& queue : queues_) {
                if (queue.empty()) continue;
                pending = true;
                auto& front = queue.front();
                bool eligible = front.cursor == front.commands.size();
                if (!eligible) {


                    lock.unlock();
                    eligible = Ready(front.commands[front.cursor], error);
                    lock.lock();
                }
                if (stopped_) break;
                if (eligible) {
                    ready = &front;
                    break;
                }
            }
            if (stopped_) break;
            if (ready == nullptr) {
                if (pending) condition_.wait_for(lock, std::chrono::microseconds(100));
                else condition_.wait(lock);
                continue;
            }

            auto* submission = ready;
            std::uint32_t offset = 0;
            lock.unlock();
            if (submission->cursor < submission->commands.size()) {
                const auto& command = submission->commands[submission->cursor++];
                offset = command.offset;
                if (error == 0) error = Execute(command);
            }
            const bool complete = error != 0 || submission->cursor == submission->commands.size();
            if (complete) Finish(*submission, error, error == 0 ? 0 : offset);
            lock.lock();
            if (complete) {
                for (auto& queue : queues_) {
                    if (!queue.empty() && &queue.front() == submission) {
                        queue.pop_front();
                        break;
                    }
                }
            }
        }


        for (auto& queue : queues_) {
            for (auto& submission : queue) {
                submission.publish = {};
                Finish(submission, Cancelled, 0);
            }
            queue.clear();
        }
    }

    std::mutex mutex_;
    std::condition_variable condition_;

    std::array<std::deque<Submission>, 14> queues_;
    std::array<std::atomic<std::uint32_t>, 256> counters_{};
    ReadAddress read_address_;
    bool stopped_{};
    std::thread worker_;
};

}

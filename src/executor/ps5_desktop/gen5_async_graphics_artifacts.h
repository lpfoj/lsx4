// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_spirv_optimizer.h"
#include <algorithm>
#include <condition_variable>
#include <array>
#include <cstdint>
#include <deque>
#include <functional>
#include <list>
#include <iterator>
#include <memory>
#include <mutex>
#include <span>
#include <string_view>
#include <thread>
#include <vector>

namespace Lsx4::Ps5Desktop {




class Gen5AsyncGraphicsArtifacts {
    struct Budget { std::size_t bytes{}; std::mutex mutex; };
    struct Reservation {
        std::shared_ptr<Budget> budget;
        std::size_t bytes{};
        ~Reservation() { if (bytes) { std::lock_guard lock(budget->mutex); budget->bytes -= bytes; } }
    };
public:
    static constexpr std::size_t Limit = 32, ByteLimit = 8u * 1024u * 1024u;
    static constexpr std::size_t MaxWords = 262144;
    using Optimizer = decltype(&OptimizeGen5SpirvCandidate);
    struct Artifact {


        std::shared_ptr<Reservation> reservation;
        std::vector<std::uint32_t> original, optimized;
        std::uint64_t hash{};
        bool complete{};
    };
    using Pin = std::shared_ptr<const Artifact>;
    struct Statistics { std::uint64_t requests{}, queued{}, ready{}, refused{}, completed{}, failed{}; };

    explicit Gen5AsyncGraphicsArtifacts(Optimizer optimizer = OptimizeGen5SpirvCandidate,
            std::size_t limit = Limit, std::size_t bytes = ByteLimit)
        : optimizer_(optimizer), limit_(std::min(limit, Limit)), byte_limit_(std::min(bytes, ByteLimit)) {}
    Gen5AsyncGraphicsArtifacts(const Gen5AsyncGraphicsArtifacts&) = delete;
    ~Gen5AsyncGraphicsArtifacts() { Close(); }

    Pin FindOrQueue(std::span<const std::uint32_t> original, bool admit = true) noexcept {
        try {
            std::unique_lock lock(mutex_);
            ++stats_.requests;
            if (stopping_ || !optimizer_ || !limit_ || original.size() < 5 ||
                    original.size() > MaxWords || original[0] != 0x07230203u) return {};
            const auto hash = Hash(original);
            for (auto i = entries_.begin(); i != entries_.end(); ++i) {
                auto entry = *i;
                if (entry->hash != hash || entry->original.size() != original.size() ||
                        !std::equal(original.begin(), original.end(), entry->original.begin())) continue;
                entries_.splice(entries_.begin(), entries_, i);
                if (!entry->complete || entry->optimized.empty()) return {};
                ++stats_.ready; return entry;
            }
            if (!admit) return {};



            while (entries_.size() >= limit_) {
                auto victim = std::find_if(entries_.rbegin(), entries_.rend(),
                    [](const auto& e) { return e->complete; });
                if (victim == entries_.rend()) { ++stats_.refused; return {}; }
                entries_.erase(std::next(victim).base());
            }
            auto entry = std::make_shared<Artifact>();
            entry->original.assign(original.begin(), original.end());
            const auto input_bytes = entry->original.capacity() * sizeof(std::uint32_t);
            if (input_bytes > byte_limit_ / 2) { ++stats_.refused; return {}; }
            auto reservation = std::make_shared<Reservation>();
            reservation->budget = budget_;
            {
                std::lock_guard budget_lock(budget_->mutex);
                if (input_bytes * 2 > byte_limit_ - budget_->bytes) { ++stats_.refused; return {}; }
                reservation->bytes = input_bytes * 2;
                budget_->bytes += reservation->bytes;
            }
            entry->reservation = std::move(reservation); entry->hash = hash;
            if (!worker_.joinable()) worker_ = std::thread([this] { Work(); });
            entries_.push_front(entry);
            try { pending_.push_back(entry); }
            catch (...) { entries_.pop_front(); throw; }
            ++stats_.queued; wake_.notify_one();
        } catch (...) {                                                                }
        return {};
    }

    void Close() noexcept {


        { std::lock_guard lock(mutex_); stopping_ = true; pending_.clear(); wake_.notify_all(); }
        if (worker_.joinable()) worker_.join();
        std::lock_guard lock(mutex_); entries_.clear();
    }
    Statistics Stats() const { std::lock_guard lock(mutex_); return stats_; }
    std::size_t OwnedBytes() const { std::lock_guard lock(budget_->mutex); return budget_->bytes; }
private:
    static std::uint64_t Hash(std::span<const std::uint32_t> code) {
        const auto bytes = code.empty() ? std::string_view{} :
            std::string_view(reinterpret_cast<const char*>(code.data()), code.size_bytes());
        return std::hash<std::string_view>{}(bytes);
    }
    void Work() noexcept {
        for (;;) {
            std::shared_ptr<Artifact> entry;
            { std::unique_lock lock(mutex_); wake_.wait(lock, [&] { return stopping_ || !pending_.empty(); });
              if (stopping_) return;
              entry = std::move(pending_.front()); pending_.pop_front(); }
            std::vector<std::uint32_t> output;
            std::string error;
            bool ok{};
            try { ok = optimizer_(entry->original, output, error); } catch (...) {}



            ok = ok && output.size() >= 5 && output.size() <= MaxWords &&
                output[0] == entry->original[0] && output[1] == entry->original[1] &&
                output.capacity() <= entry->original.capacity();
            std::lock_guard lock(mutex_);
            if (ok) entry->optimized = std::move(output);
            entry->complete = true; ++stats_.completed;
            if (!ok) ++stats_.failed;
        }
    }
    Optimizer optimizer_{};
    std::size_t limit_{}, byte_limit_{};
    std::shared_ptr<Budget> budget_ = std::make_shared<Budget>();
    mutable std::mutex mutex_;
    std::condition_variable wake_;
    bool stopping_{};
    std::thread worker_;
    std::list<std::shared_ptr<Artifact>> entries_;
    std::deque<std::shared_ptr<Artifact>> pending_;
    Statistics stats_;
};

struct Gen5FinalGraphicsArtifacts {
    std::array<Gen5AsyncGraphicsArtifacts::Pin, 3> pins;
    std::size_t stages{};
    bool Ready() const {
        if (stages < 2 || stages > pins.size()) return false;
        for (std::size_t i = 0; i < stages; ++i) if (!pins[i]) return false;
        return true;
    }
    std::span<const std::uint32_t> Code(std::size_t i,
            std::span<const std::uint32_t> original) const {
        return Ready() && i < stages ? std::span<const std::uint32_t>(pins[i]->optimized) : original;
    }
};
inline Gen5FinalGraphicsArtifacts RequestGen5FinalGraphicsArtifacts(
        Gen5AsyncGraphicsArtifacts* worker,
        std::span<const std::span<const std::uint32_t>> originals, bool admit = true) {
    Gen5FinalGraphicsArtifacts result;
    if (!worker || originals.size() < 2 || originals.size() > result.pins.size()) return result;
    result.stages = originals.size();
    for (std::size_t i = 0; i < result.stages; ++i) result.pins[i] = worker->FindOrQueue(originals[i], admit);
    return result;
}
}
#endif

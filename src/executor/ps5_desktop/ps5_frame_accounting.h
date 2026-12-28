// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <mutex>

#include <unistd.h>

namespace Lsx4::Ps5Desktop {






class Ps5Accounting {
public:
    enum Slot : std::uint32_t {
        Dcb, Acb, Graphics, ComputeImages, ComputeBuffers, SubmitWait, Flip,
        GuestReadBytes, GuestWriteBytes, Presents,


        DrawSnapshot, DrawPipeline, DrawRecord, DrawGpuWait, DrawPublish, SlotCount
    };

    static Ps5Accounting& Instance() {
        static auto* accounting = new Ps5Accounting();
        return *accounting;
    }

    bool Enabled() {
        const auto now = Now();
        const auto checked = checked_at_.load(std::memory_order_relaxed);
        if (checked == 0 || now - checked >= 2'000'000'000) {
            checked_at_.store(now, std::memory_order_relaxed);
            enabled_.store(::access("/data/user/0/app.lsx4.android/files/lsx4-home/"
                                    "claude-ps5-accounting", F_OK) == 0,
                           std::memory_order_relaxed);
        }
        return enabled_.load(std::memory_order_relaxed);
    }

    void Add(const Slot slot, const std::uint64_t value) {
        totals_[slot].fetch_add(value, std::memory_order_relaxed);
        counts_[slot].fetch_add(1, std::memory_order_relaxed);
        MaybeFlush();
    }

    static std::int64_t Now() {
        return std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::steady_clock::now().time_since_epoch()).count();
    }

private:
    void MaybeFlush() {
        const auto now = Now();
        auto window = window_start_.load(std::memory_order_relaxed);
        if (window == 0) {
            window_start_.compare_exchange_strong(window, now, std::memory_order_relaxed);
            return;
        }
        if (now - window < 2'000'000'000 ||
            !window_start_.compare_exchange_strong(window, now, std::memory_order_relaxed)) {
            return;
        }
        std::array<std::uint64_t, SlotCount> totals{}, counts{};
        for (std::uint32_t i = 0; i < SlotCount; ++i) {
            totals[i] = totals_[i].exchange(0, std::memory_order_relaxed);
            counts[i] = counts_[i].exchange(0, std::memory_order_relaxed);
        }
        const std::lock_guard lock{file_mutex_};
        auto* file = std::fopen("/data/user/0/app.lsx4.android/files/lsx4-home/"
                                "claude-ps5-accounting.log", "a");
        if (!file) return;
        const auto ms = [&](Slot slot) { return static_cast<double>(totals[slot]) / 1e6; };
        std::fprintf(file,
            "t=%lld window_ms=%.0f presents=%llu dcb=%.0f/%llu acb=%.0f/%llu gfx=%.0f/%llu "
            "cimg=%.0f/%llu cbuf=%.0f/%llu wait=%.0f/%llu flip=%.0f/%llu readMB=%.0f writeMB=%.0f draw[snap=%.0f pipe=%.0f rec=%.0f gpu=%.0f pub=%.0f]/%llu\n",
            static_cast<long long>(now / 1'000'000), static_cast<double>(now - window) / 1e6,
            static_cast<unsigned long long>(counts[Presents]),
            ms(Dcb), static_cast<unsigned long long>(counts[Dcb]),
            ms(Acb), static_cast<unsigned long long>(counts[Acb]),
            ms(Graphics), static_cast<unsigned long long>(counts[Graphics]),
            ms(ComputeImages), static_cast<unsigned long long>(counts[ComputeImages]),
            ms(ComputeBuffers), static_cast<unsigned long long>(counts[ComputeBuffers]),
            ms(SubmitWait), static_cast<unsigned long long>(counts[SubmitWait]),
            ms(Flip), static_cast<unsigned long long>(counts[Flip]),
            static_cast<double>(totals[GuestReadBytes]) / 1e6,
            static_cast<double>(totals[GuestWriteBytes]) / 1e6,
            ms(DrawSnapshot), ms(DrawPipeline), ms(DrawRecord), ms(DrawGpuWait), ms(DrawPublish),
            static_cast<unsigned long long>(counts[DrawSnapshot]));
        std::fclose(file);
    }

    std::array<std::atomic<std::uint64_t>, SlotCount> totals_{}, counts_{};
    std::atomic<std::int64_t> window_start_{0}, checked_at_{0};
    std::atomic<bool> enabled_{false};
    std::mutex file_mutex_;
};

class Ps5AccountingScope {
public:
    explicit Ps5AccountingScope(const Ps5Accounting::Slot slot)
        : slot_(slot), start_(Ps5Accounting::Instance().Enabled() ? Ps5Accounting::Now() : 0) {}
    ~Ps5AccountingScope() {
        if (start_ != 0) {
            Ps5Accounting::Instance().Add(
                slot_, static_cast<std::uint64_t>(Ps5Accounting::Now() - start_));
        }
    }
    Ps5AccountingScope(const Ps5AccountingScope&) = delete;
    Ps5AccountingScope& operator=(const Ps5AccountingScope&) = delete;

private:
    Ps5Accounting::Slot slot_;
    std::int64_t start_;
};

inline void Ps5AccountBytes(const Ps5Accounting::Slot slot, const std::uint64_t bytes) {
    auto& accounting = Ps5Accounting::Instance();
    if (accounting.Enabled()) accounting.Add(slot, bytes);
}

}

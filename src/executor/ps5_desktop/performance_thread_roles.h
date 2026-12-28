// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <cstdint>
#include <mutex>
#include <new>

namespace Lsx4::Ps5Desktop {
enum class PerformanceThreadRole : std::uint8_t { None, GameMain, Command, GuestWorker };




class PerformanceThreadRoles {
public:
    struct Entry { std::int32_t tid{}; PerformanceThreadRole role{}; std::uint64_t token{}; };
    using Snapshot = std::array<Entry, 64>;
    std::uint64_t Register(std::int32_t tid, PerformanceThreadRole role) noexcept {
        if (tid <= 0 || role == PerformanceThreadRole::None) return 0;
        try {
            const std::lock_guard lock{mutex_};
            if (next_ == UINT64_MAX) return 0;
            for (const auto& entry : entries_) if (entry.tid == tid) return 0;
            for (auto& entry : entries_) if (!entry.tid) {
                entry = {tid, role, ++next_}; return entry.token;
            }



            if (role == PerformanceThreadRole::GameMain || role == PerformanceThreadRole::Command) {
                for (auto& entry : entries_) if (entry.role == PerformanceThreadRole::GuestWorker) {
                    entry = {tid, role, ++next_}; return entry.token;
                }
            }
        } catch (...) {}
        return 0;
    }
    void Unregister(std::int32_t tid, std::uint64_t token) noexcept {
        if (!token) return;
        try {
            const std::lock_guard lock{mutex_};
            for (auto& entry : entries_) if (entry.tid == tid && entry.token == token) {
                entry = {}; return;
            }
        } catch (...) {}
    }
    Snapshot Read() noexcept {
        try { const std::lock_guard lock{mutex_}; return entries_; }
        catch (...) { return {}; }
    }
    static PerformanceThreadRoles* Process() noexcept {


        static auto* roles = new (std::nothrow) PerformanceThreadRoles;
        return roles;
    }
private:
    std::mutex mutex_;
    Snapshot entries_{};
    std::uint64_t next_{};
};

class ScopedPerformanceThreadRole {
public:
    ScopedPerformanceThreadRole(std::int32_t tid, PerformanceThreadRole role) noexcept
        : registry_(PerformanceThreadRoles::Process()), tid_(tid),
          token_(registry_ ? registry_->Register(tid, role) : 0) {}
    ~ScopedPerformanceThreadRole() { if (registry_) registry_->Unregister(tid_, token_); }
    ScopedPerformanceThreadRole(const ScopedPerformanceThreadRole&) = delete;
    ScopedPerformanceThreadRole& operator=(const ScopedPerformanceThreadRole&) = delete;
private:
    PerformanceThreadRoles* registry_{};
    std::int32_t tid_{};
    std::uint64_t token_{};
};
}
#endif

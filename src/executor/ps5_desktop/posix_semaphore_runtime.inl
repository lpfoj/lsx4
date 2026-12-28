// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
// Pinned PS5 Posix semaphore ABI: 16-byte guest record, errno/-1 errors.
struct Ps5PosixSemRecord {
    std::uint16_t magic{0x09fa}, name{};
    std::uint32_t waiters{}, count{}, flags{};
};
static_assert(sizeof(Ps5PosixSemRecord) == 16);
struct Ps5PosixSemaphore {
    std::mutex mutex;
    std::condition_variable condition;
    std::uint64_t address{};
    std::uint32_t count{}, waiters{};
    bool Publish() const {
        const Ps5PosixSemRecord record{0x09fa, 0, waiters ? 1u : 0u, count, 0};
        return TryWriteGuestBytes(address, &record, sizeof(record));
    }
};
std::mutex g_ps5_posix_semaphore_mutex;
std::unordered_map<std::uint64_t, std::shared_ptr<Ps5PosixSemaphore>> g_ps5_posix_semaphores;

void ResetGuestPosixSemaphores() {
    const std::lock_guard lock{g_ps5_posix_semaphore_mutex};
    g_ps5_posix_semaphores.clear(); // All admitted executions drained first.
}

bool TryGuestPosixSemaphoreOperation(std::string_view symbol,
    const Lsx4::Translation::HleBridgeRequest& request, std::uint64_t& result) {
    const bool init = symbol == "pDuPEf3m4fI", destroy = symbol == "cDW233RAwWo";
    const bool wait = symbol == "YCV5dGGBcCo", poll = symbol == "WBWzsRifCEA";
    const bool relative = symbol == "4SbrhCozqQU", absolute = symbol == "w5IHyvahg-o";
    const bool post = symbol == "IKP8typ0QUk", get = symbol == "Bq+LRV-N6Hk";
    if (!init && !destroy && !wait && !poll && !relative && !absolute && !post && !get) return false;
    const auto finish = [&](int error) {
        result = error ? UINT64_MAX : 0;
        if (error) {
            const std::int32_t value = error;
            const auto errno_address = CurrentThreadTlsScratch(0x40);
            if (errno_address) (void)TryWriteGuestBytes(errno_address, &value, sizeof(value));
        }
        return true;
    };
    const auto address = request.integer_arguments[0];
    if (!address) return finish(22);
    if (init || destroy) {
        const std::lock_guard lock{g_ps5_posix_semaphore_mutex};
        auto found = g_ps5_posix_semaphores.find(address);
        if (found != g_ps5_posix_semaphores.end() && found->second.use_count() != 1) return finish(16);
        if (init) {
            const auto count = static_cast<std::uint32_t>(request.integer_arguments[2]);
            if (count > INT32_MAX || static_cast<std::int32_t>(request.integer_arguments[1]) != 0) return finish(22);
            auto sem = std::make_shared<Ps5PosixSemaphore>(); sem->address = address; sem->count = count;
            if (!sem->Publish()) return finish(14);
            g_ps5_posix_semaphores[address] = std::move(sem);
        } else {
            if (found == g_ps5_posix_semaphores.end()) return finish(22);
            const std::array<std::uint32_t, 4> zero{};
            if (!TryWriteGuestBytes(address, zero.data(), sizeof(zero))) return finish(14);
            g_ps5_posix_semaphores.erase(found);
        }
        return finish(0);
    }
    std::shared_ptr<Ps5PosixSemaphore> sem;
    {
        const std::lock_guard lock{g_ps5_posix_semaphore_mutex};
        const auto found = g_ps5_posix_semaphores.find(address);
        if (found != g_ps5_posix_semaphores.end()) sem = found->second;
    }
    if (!sem) return finish(22);
    std::unique_lock lock{sem->mutex};
    if (get) {
        const auto count = static_cast<std::int32_t>(sem->count);
        return finish(TryWriteGuestBytes(request.integer_arguments[1], &count, sizeof(count)) ? 0 : 14);
    }
    if (post) {
        if (sem->count == INT32_MAX) return finish(84);
        ++sem->count;
        if (!sem->Publish()) { --sem->count; return finish(14); }
        sem->condition.notify_one(); return finish(0);
    }
    std::optional<std::chrono::steady_clock::time_point> deadline;
    if (relative) deadline = std::chrono::steady_clock::now() +
        std::chrono::microseconds(static_cast<std::uint32_t>(request.integer_arguments[1]));
    if (absolute) {
        struct Timespec {std::int64_t seconds, nanoseconds;} time{};
        if (!TryReadGuestBytes(request.integer_arguments[1], &time, sizeof(time))) return finish(14);
        if (time.seconds < 0 || time.nanoseconds < 0 || time.nanoseconds >= 1000000000) return finish(22);
        // The pinned ABI caps the converted relative wait at uint32 microseconds.
        // Floating duration arithmetic avoids signed overflow for very distant dates.
        const auto now = std::chrono::duration<long double>(
            std::chrono::system_clock::now().time_since_epoch()).count();
        const auto micros = std::clamp((static_cast<long double>(time.seconds) +
            static_cast<long double>(time.nanoseconds) / 1000000000.0L - now) * 1000000.0L,
            0.0L, static_cast<long double>(UINT32_MAX));
        deadline = std::chrono::steady_clock::now() + std::chrono::microseconds(static_cast<std::uint32_t>(micros));
    }
    if (!sem->count && poll) return finish(35);
    if (!sem->count) {
        ++sem->waiters;
        if (!sem->Publish()) { --sem->waiters; return finish(14); }
        while (!sem->count && !g_runtime.shutdown_requested.load(std::memory_order_acquire)) {
            auto until = std::chrono::steady_clock::now() + std::chrono::milliseconds(10);
            if (deadline && *deadline <= std::chrono::steady_clock::now()) break;
            if (deadline) until = std::min(until, *deadline);
            sem->condition.wait_until(lock, until);
            DeliverGuestExceptionsUnlocked(lock);
        }
        --sem->waiters;
        if (!sem->Publish()) return finish(14);
        if (g_runtime.shutdown_requested.load(std::memory_order_acquire)) {
            (void)CompletePs5GuestExecution(0); return finish(85);
        }
        if (!sem->count) return finish(60);
    }
    --sem->count;
    if (!sem->Publish()) { ++sem->count; return finish(14); }
    return finish(0);
}

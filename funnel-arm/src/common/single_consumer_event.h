// SPDX-FileCopyrightText: Copyright 2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <atomic>
#include <cerrno>
#include <cstdint>
#include <system_error>

#ifdef __ANDROID__
#include <linux/futex.h>
#include <sys/syscall.h>
#include <unistd.h>
#endif

namespace Common {

// Coalescing wake event for exactly one consumer. The condition itself remains
// in its owner's atomics; notifications only request another predicate check.
// Android Notify is usable from a memory-write signal handler: no allocation,
// mutex or library atomic-wait table is used, and the interrupted errno survives.
class SingleConsumerEvent {
public:
    void Notify() noexcept {
        const int saved_errno = errno;
        pending.store(1, std::memory_order_release);
#ifdef __ANDROID__
        (void)::syscall(SYS_futex, reinterpret_cast<std::uint32_t*>(&pending),
                        FUTEX_WAKE_PRIVATE, 1, nullptr, nullptr, 0);
#else
        pending.notify_one();
#endif
        errno = saved_errno;
    }

    template <typename Predicate>
    void Wait(Predicate ready) {
        for (;;) {
            // Consume BEFORE checking. A publication after the predicate sets
            // pending=1, so the kernel comparison either rejects sleeping or
            // wakes this consumer. A binary flag also has no epoch-wrap ABA.
            pending.exchange(0, std::memory_order_acquire);
            if (ready()) {
                return;
            }
#ifdef __ANDROID__
            const int saved_errno = errno;
            const long result = ::syscall(
                SYS_futex, reinterpret_cast<std::uint32_t*>(&pending),
                FUTEX_WAIT_PRIVATE, 0, nullptr, nullptr, 0);
            const int wait_error = errno;
            errno = saved_errno;
            // EAGAIN closes the predicate-to-park race. EINTR and an ordinary
            // wake both require rechecking; neither authorizes work by itself.
            if (result == -1 && wait_error != EAGAIN && wait_error != EINTR) {
                throw std::system_error(wait_error, std::generic_category(), "futex wait");
            }
#else
            pending.wait(0, std::memory_order_acquire);
#endif
        }
    }

private:
    static_assert(std::atomic<std::uint32_t>::is_always_lock_free);
    static_assert(sizeof(std::atomic<std::uint32_t>) == sizeof(std::uint32_t));
    alignas(4) std::atomic<std::uint32_t> pending{0};
};

} // namespace Common

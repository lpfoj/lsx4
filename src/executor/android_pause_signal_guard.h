// SPDX-FileCopyrightText: Copyright 2026 LSX4
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cerrno>
#include <pthread.h>
#include <signal.h>

namespace Executor {





class AndroidPauseSignalGuard final {
public:
    AndroidPauseSignalGuard() noexcept {
        const int saved_errno = errno;
        sigset_t pause;
        sigemptyset(&pause);
        sigaddset(&pause, SIGVTALRM);
        restore = pthread_sigmask(SIG_BLOCK, &pause, &previous) == 0;
        errno = saved_errno;
    }
    ~AndroidPauseSignalGuard() {
        const int saved_errno = errno;
        if (restore) {
            pthread_sigmask(SIG_SETMASK, &previous, nullptr);
        }
        errno = saved_errno;
    }
    AndroidPauseSignalGuard(const AndroidPauseSignalGuard&) = delete;
    AndroidPauseSignalGuard& operator=(const AndroidPauseSignalGuard&) = delete;

private:
    sigset_t previous{};
    bool restore{};
};
}

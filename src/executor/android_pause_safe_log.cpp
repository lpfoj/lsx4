// SPDX-FileCopyrightText: Copyright 2026 LSX4
// SPDX-License-Identifier: GPL-2.0-or-later
#include <android/log.h>
#include <cstdarg>
#include "android_pause_signal_guard.h"
#include "core/signals.h"

static_assert(SIGSLEEP == SIGVTALRM, "Keep the logging guard aligned with guest pause");



extern "C" int __real___android_log_vprint(int, const char*, const char*, va_list);
extern "C" int __real___android_log_buf_vprint(int, int, const char*, const char*, va_list);
extern "C" int __real___android_log_write(int, const char*, const char*);
extern "C" int __real___android_log_buf_write(int, int, const char*, const char*);

extern "C" int __wrap___android_log_vprint(int priority, const char* tag,
                                          const char* format, va_list args) {
    const Executor::AndroidPauseSignalGuard guard;
    return __real___android_log_vprint(priority, tag, format, args);
}
extern "C" int __wrap___android_log_print(int priority, const char* tag,
                                         const char* format, ...) {
    const Executor::AndroidPauseSignalGuard guard;
    va_list args;
    va_start(args, format);
    const int result = __real___android_log_vprint(priority, tag, format, args);
    va_end(args);
    return result;
}
extern "C" int __wrap___android_log_buf_vprint(int buffer, int priority,
    const char* tag, const char* format, va_list args) {
    const Executor::AndroidPauseSignalGuard guard;
    return __real___android_log_buf_vprint(buffer, priority, tag, format, args);
}
extern "C" int __wrap___android_log_buf_print(int buffer, int priority,
    const char* tag, const char* format, ...) {
    const Executor::AndroidPauseSignalGuard guard;
    va_list args;
    va_start(args, format);
    const int result = __real___android_log_buf_vprint(buffer, priority, tag, format, args);
    va_end(args);
    return result;
}
extern "C" int __wrap___android_log_write(int priority, const char* tag, const char* text) {
    const Executor::AndroidPauseSignalGuard guard;
    return __real___android_log_write(priority, tag, text);
}
extern "C" int __wrap___android_log_buf_write(int buffer, int priority,
    const char* tag, const char* text) {
    const Executor::AndroidPauseSignalGuard guard;
    return __real___android_log_buf_write(buffer, priority, tag, text);
}

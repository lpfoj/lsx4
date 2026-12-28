// SPDX-FileCopyrightText: Copyright 2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <limits>
#include "net_error.h"

namespace Libraries::Net {

enum class SocketTimeoutFormat { Timeval, Microseconds };

// FreeBSD AMD64 time_t and suseconds_t are both signed 64-bit. Do not use the
// host timeval as guest storage: Windows uses 32-bit long and DWORD timeouts.
struct SocketTimeoutValue {
    std::int64_t tv_sec;
    std::int64_t tv_usec;
};
static_assert(sizeof(SocketTimeoutValue) == 16);

inline int DecodeSocketTimeout(SocketTimeoutFormat format, const void* value, std::uint32_t size,
                               SocketTimeoutValue& timeout) {
    if (!value && size != 0) {
        return ORBIS_NET_EFAULT;
    }
    const auto required = format == SocketTimeoutFormat::Timeval ? sizeof(timeout)
                                                                : sizeof(std::int32_t);
    // sooptcopyin ignores trailing bytes, but rejects a truncated option.
    if (size < required || size > std::uint32_t(std::numeric_limits<std::int32_t>::max())) {
        return ORBIS_NET_EINVAL;
    }
    if (format == SocketTimeoutFormat::Timeval) {
        std::memcpy(&timeout, value, sizeof(timeout));
    } else {
        std::int32_t microseconds;
        std::memcpy(&microseconds, value, sizeof(microseconds));
        timeout = {microseconds / 1000000, microseconds % 1000000};
    }
    if (timeout.tv_sec < 0 || timeout.tv_usec < 0 || timeout.tv_usec >= 1000000) {
        return ORBIS_NET_EDOM;
    }
    return 0;
}

inline int EncodeSocketTimeout(SocketTimeoutFormat format, const SocketTimeoutValue& timeout,
                               void* value, std::uint32_t* size) {
    if (!size) {
        return ORBIS_NET_EFAULT;
    }
    if (!value) {
        *size = 0;
        return 0;
    }
    if (*size > std::uint32_t(std::numeric_limits<std::int32_t>::max())) {
        return ORBIS_NET_EINVAL;
    }
    const void* source = &timeout;
    std::uint32_t source_size = sizeof(timeout);
    std::int32_t microseconds{};
    if (format == SocketTimeoutFormat::Microseconds) {
        constexpr auto max = std::numeric_limits<std::int32_t>::max();
        if (timeout.tv_sec < 0 || timeout.tv_usec < 0 || timeout.tv_usec >= 1000000 ||
            timeout.tv_sec > max / 1000000 ||
            timeout.tv_sec * 1000000 + timeout.tv_usec > max) {
            return ORBIS_NET_EOVERFLOW;
        }
        microseconds = static_cast<std::int32_t>(timeout.tv_sec * 1000000 + timeout.tv_usec);
        source = &microseconds;
        source_size = sizeof(microseconds);
    }
    // getsockopt reports bytes actually copied, including a short/zero buffer.
    *size = std::min(*size, source_size);
    std::memcpy(value, source, *size);
    return 0;
}

template <typename NativeTimeval>
inline int ToNativeSocketTimeval(const SocketTimeoutValue& timeout, NativeTimeval& native) {
    if (timeout.tv_sec > std::numeric_limits<decltype(native.tv_sec)>::max()) {
        return ORBIS_NET_EDOM;
    }
    native.tv_sec = static_cast<decltype(native.tv_sec)>(timeout.tv_sec);
    native.tv_usec = static_cast<decltype(native.tv_usec)>(timeout.tv_usec);
    return 0;
}

inline int ToSocketTimeoutMilliseconds(const SocketTimeoutValue& timeout, std::uint32_t& native) {
    constexpr auto max = std::numeric_limits<std::uint32_t>::max();
    // Winsock zero disables the timeout. Round positive sub-ms durations up,
    // so a finite guest timeout can never become an infinite host wait.
    const auto fraction = (timeout.tv_usec + 999) / 1000;
    if (timeout.tv_sec > max / 1000 || timeout.tv_sec * 1000 + fraction > max) {
        return ORBIS_NET_EDOM;
    }
    native = static_cast<std::uint32_t>(timeout.tv_sec * 1000 + fraction);
    return 0;
}

} // namespace Libraries::Net

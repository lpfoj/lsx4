// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH) && defined(__linux__)
#include "gen5_gpu_output_authority.h"
#include <cerrno>
#include <climits>
#include <linux/futex.h>
#include <poll.h>
#include <sys/eventfd.h>
#include <sys/syscall.h>
#include <unistd.h>

namespace Lsx4::Ps5Desktop {








class Gen5GpuOutputMailbox {
public:
    using Protect = decltype(Gen5GpuOutputAuthority::Backend::protect);
    Gen5GpuOutputMailbox() = default;
    Gen5GpuOutputMailbox(const Gen5GpuOutputMailbox&) = delete;
    bool Open(void* protection_context, Protect protection) noexcept {
        if (fd_ >= 0 || !protection) return false;
        const int next = eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK);
        if (next < 0) return false;
        protection_context_ = protection_context;
        protection_ = protection;
        fd_ = next;
        return true;
    }
    Gen5GpuOutputAuthority::Backend Backend() noexcept {
        if (fd_ < 0) return {};
        return {this, ProtectMemory, Notify, WaitPhase, WakePhase};
    }



    bool WaitRequest() noexcept {
        if (fd_ < 0) return false;
        for (;;) {
            pollfd entry{fd_, POLLIN, 0};
            const auto result = poll(&entry, 1, -1);
            if (result < 0 && errno == EINTR) continue;
            if (result != 1 || (entry.revents & (POLLERR | POLLNVAL | POLLHUP))) return false;
            if (!(entry.revents & POLLIN)) continue;
            std::uint64_t value{};
            const auto read = syscall(SYS_read, fd_, &value, sizeof(value));
            if (read == sizeof(value)) return value != 0;
            if (read < 0 && (errno == EINTR || errno == EAGAIN)) continue;
            return false;
        }
    }
    bool NotifyCoordinator() noexcept { return fd_ >= 0 && Notify(this); }


    void CloseAfterGuestQuiescence() noexcept {
        if (fd_ >= 0) { const int old = fd_; fd_ = -1; (void)close(old); }
        protection_ = nullptr; protection_context_ = nullptr;
    }
private:
    using Phase = Gen5GpuOutputAuthority::Phase;
    static_assert(sizeof(std::atomic<Phase>) == sizeof(std::uint32_t));
    static_assert(alignof(std::atomic<Phase>) >= alignof(std::uint32_t));
    struct PreserveErrno {
        int saved{errno};
        ~PreserveErrno() { errno = saved; }
    };
    static bool ProtectMemory(void* context, std::uint64_t address, std::size_t bytes,
                              std::uint32_t protection) noexcept {
        auto& self = *static_cast<Gen5GpuOutputMailbox*>(context);
        return self.protection_(self.protection_context_, address, bytes, protection);
    }
    static bool Notify(void* context) noexcept {
        PreserveErrno error;
        const auto& self = *static_cast<Gen5GpuOutputMailbox*>(context);
        const std::uint64_t one = 1;
        for (;;) {
            const auto sent = syscall(SYS_write, self.fd_, &one, sizeof(one));
            if (sent == sizeof(one)) return true;
            if (sent < 0 && errno == EINTR) continue;

            return sent < 0 && errno == EAGAIN;
        }
    }
    static bool WaitPhase(void*, const std::atomic<Phase>* phase, Phase expected) noexcept {
        PreserveErrno error;
        const auto waited = syscall(SYS_futex, const_cast<std::atomic<Phase>*>(phase),
            FUTEX_WAIT_PRIVATE, static_cast<std::uint32_t>(expected), nullptr, nullptr, 0);
        return waited == 0 || (waited < 0 && (errno == EAGAIN || errno == EINTR));
    }
    static void WakePhase(void*, const std::atomic<Phase>* phase) noexcept {
        PreserveErrno error;
        (void)syscall(SYS_futex, const_cast<std::atomic<Phase>*>(phase),
            FUTEX_WAKE_PRIVATE, INT_MAX, nullptr, nullptr, 0);
    }
    int fd_{-1};
    void* protection_context_{};
    Protect protection_{};
};
}
#endif

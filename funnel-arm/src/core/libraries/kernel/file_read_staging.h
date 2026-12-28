// SPDX-FileCopyrightText: Copyright 2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>

namespace Libraries::Kernel::Detail {

// OS reads into a page protected for GPU tracking cannot run our userspace fault
// handler: they return EFAULT/short data instead. Read into host memory first and
// publish only bytes actually obtained through the ordinary guest write path.
// Bounded scratch avoids allocating the entire size of a large guest request.
template <std::size_t Size, typename Read, typename Publish>
std::uint64_t ReadViaHostStaging(std::array<std::byte, Size>& scratch,
                               std::uint64_t requested, Read&& read, Publish&& publish) {
    static_assert(Size != 0);
    std::uint64_t total = 0;
    while (total < requested) {
        const auto chunk = static_cast<std::size_t>(
            std::min<std::uint64_t>(requested - total, Size));
        const std::size_t obtained = read(scratch.data(), chunk);
        if (obtained != 0) {
            publish(total, scratch.data(), obtained);
            total += obtained;
        }
        // Preserve fread's short-read / EOF / error boundary. In particular, do
        // not retry an error or publish the uninitialised remainder of scratch.
        if (obtained != chunk) {
            break;
        }
    }
    return total;
}

} // namespace Libraries::Kernel::Detail

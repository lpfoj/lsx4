// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "common/types.h"

namespace VideoCore {

// This is the current renderer's tracking address space, not the number of
// address bits in the guest descriptor encoding. Never truncate a descriptor
// into this space: that could alias an unrelated, valid guest allocation.
inline constexpr u32 GuestGpuAddressBits = 40;
inline constexpr u64 GuestGpuAddressLimit = u64{1} << GuestGpuAddressBits;

constexpr bool IsGuestGpuRange(VAddr address, u64 size) noexcept {
    return size != 0 && address < GuestGpuAddressLimit &&
           size <= GuestGpuAddressLimit - address;
}

} // namespace VideoCore

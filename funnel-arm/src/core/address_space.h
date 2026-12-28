// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <memory>
#include <boost/icl/separate_interval_set.hpp>
#include "common/arch.h"
#include "common/enum.h"
#include "common/types.h"

namespace Core {

enum class MemoryPermission : u32 {
    None = 0,
    Read = 1 << 0,
    Write = 1 << 1,
    ReadWrite = Read | Write,
    Execute = 1 << 2,
    ReadWriteExecute = Read | Write | Execute,
};
DECLARE_ENUM_FLAG_OPERATORS(MemoryPermission)

class AddressSpace {
public:
    explicit AddressSpace();
    ~AddressSpace();

    [[nodiscard]] u8* BackingBase() const noexcept {
        return backing_base;
    }

    [[nodiscard]] VAddr SystemManagedVirtualBase() noexcept {
        return reinterpret_cast<VAddr>(system_managed_base);
    }
    [[nodiscard]] const u8* SystemManagedVirtualBase() const noexcept {
        return system_managed_base;
    }
    [[nodiscard]] u64 SystemManagedVirtualSize() const noexcept {
        return system_managed_size;
    }

    [[nodiscard]] VAddr SystemReservedVirtualBase() noexcept {
        return reinterpret_cast<VAddr>(system_reserved_base);
    }
    [[nodiscard]] const u8* SystemReservedVirtualBase() const noexcept {
        return system_reserved_base;
    }
    [[nodiscard]] u64 SystemReservedVirtualSize() const noexcept {
        return system_reserved_size;
    }

    [[nodiscard]] VAddr UserVirtualBase() noexcept {
        return reinterpret_cast<VAddr>(user_base);
    }
    [[nodiscard]] const u8* UserVirtualBase() const noexcept {
        return user_base;
    }
    [[nodiscard]] u64 UserVirtualSize() const noexcept {
        return user_size;
    }

    [[nodiscard]] bool ContainsOwnedRange(VAddr virtual_addr, u64 size) const noexcept;

    // Drops physical pages from the shared guest-memory backing without
    // changing its size. The caller must have already removed every live
    // alias of the range and must provide page-aligned bounds.
    [[nodiscard]] bool DiscardBackingRange(PAddr phys_addr, u64 size) noexcept;

    // Zero-copy guest memory (Android, marker-gated; no-ops elsewhere): back a
    // direct-memory range with a dma-buf so the GPU can import it later.
    bool CreateDmaSegment(PAddr phys_addr, u64 size) noexcept;
    void ReleaseDmaSegment(PAddr phys_addr, u64 size) noexcept;
    // Returns the dma-buf fd backing [phys_addr, phys_addr + size) when the
    // whole range lies inside one segment (offset receives the offset of
    // phys_addr inside that dma-buf), -1 otherwise.
    [[nodiscard]] int DmaSegmentFd(PAddr phys_addr, u64 size, u64* offset,
                                   u64* segment_size = nullptr) const noexcept;

    // Zero-copy on-demand promotion: move the physical chunk [phys_addr,
    // phys_addr + size) from the memfd to a fresh dma-buf. `guest_pieces` lists
    // every guest mapping of the chunk as (virtual address, byte length,
    // physical offset inside the chunk). Every listed piece and the emulator's
    // own alias are remapped onto the dma-buf with their current host
    // protections preserved. The caller must have quiesced all guest writers.
    struct GuestPiece {
        VAddr virtual_addr;
        u64 size;
        u64 chunk_offset;
    };
    bool PromoteChunkQuiesced(PAddr phys_addr, u64 size,
                              const std::vector<GuestPiece>& guest_pieces) noexcept;
    [[nodiscard]] u64 DmaPinnedBytes() const noexcept;

    void* Map(VAddr virtual_addr, u64 size, PAddr phys_addr = -1, bool exec = false);

    void* MapFile(VAddr virtual_addr, u64 size, u64 offset, u32 prot, uintptr_t fd);

    void Unmap(VAddr virtual_addr, u64 size);

    void ReserveRange(VAddr virtual_addr, u64 size);

    void Protect(VAddr virtual_addr, u64 size, MemoryPermission perms);

    boost::icl::interval_set<VAddr> GetUsableRegions();

private:
    struct Impl;
    std::unique_ptr<Impl> impl;
    u8* backing_base{};
    u8* system_managed_base{};
    u64 system_managed_size{};
    u8* system_reserved_base{};
    u64 system_reserved_size{};
    u8* user_base{};
    u64 user_size{};
};

}

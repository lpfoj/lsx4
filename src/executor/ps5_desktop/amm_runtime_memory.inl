// SPDX-License-Identifier: GPL-2.0-or-later
// Included after PS5 memory helpers. This is not the PS4/FEX memory manager.
// All mappings share one sparse physical backing; aliases never copy snapshots.
bool RegisterAmmGuestMappingLocked(std::uint64_t address, std::uint64_t size,
                                  std::uint32_t cpu_protection, const char* label = "ps5-amm-memory") {
    if (cpu_protection != 0u)
        return RegisterMappingLocked(address, size, cpu_protection, label, true);
    if (address == 0 || size == 0 || address >= g_runtime.guest_address_limit ||
        size > g_runtime.guest_address_limit - address) return false;
    // This internal owner record deliberately grants NO CPU access. The host
    // mapper has already reserved this exact VA with PROT_NONE, without FIXED.
    g_runtime.mappings.Insert({address, size, 0u, label, true});
    return true;
}

std::uint32_t ExecuteAmmCurrentLocked(std::uint32_t type, std::uint64_t address,
    std::uint64_t byte_count, std::uint64_t direct_offset,
    std::uint32_t protection, std::int32_t memory_type, const char* label = "ps5-amm-memory") {
    constexpr auto Invalid = UINT32_C(0x80020003), Busy = UINT32_C(0x80020010);
    constexpr auto Unsupported = UINT32_C(0x8002004e), NoMemory = UINT32_C(0x8002000c);
    constexpr auto Page = UINT64_C(0x4000);
    if (type < 8 || type > 10 || !address || !byte_count ||
        ((address | byte_count) & (Page - 1)) || address > UINT64_MAX - byte_count ||
        byte_count > SIZE_MAX || (type == 9 && (direct_offset & (Page - 1)))) return Invalid;
    if (g_runtime.shutdown_requested.load(std::memory_order_acquire)) return UINT32_C(0x8002007d);
    if (address >= g_runtime.guest_address_limit || byte_count > g_runtime.guest_address_limit - address) return Invalid;
    if (type == 10) {
#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)
        if (g_ps5_gpu_only_amm_pins.ConflictsVirtual(address, byte_count)) return Busy;
#endif
        // Native dispatch callbacks and resources remain alive until checked
        // GPU retirement. Do not unmap/recycle physical aliases in that window.
        // Conservative AMM-wide pin; unrelated map insertion remains allowed.
        if (g_runtime.active_gpu_memory_contexts != 0u) return Busy;
        const auto end = address + byte_count;
        std::vector<AmmGuestMapping> originals, survivors, fragments;
        survivors.reserve(g_runtime.amm_guest_mappings.size() + 1);
        for (const auto& mapping : g_runtime.amm_guest_mappings) {
            if (!mapping.byte_count || mapping.address > UINT64_MAX - mapping.byte_count) return Invalid;
            const auto mapping_end = mapping.address + mapping.byte_count;
            if (mapping.address >= end || mapping_end <= address) {
                survivors.push_back(mapping);
                continue;
            }
            originals.push_back(mapping);
            if (mapping.address < address) {
                auto left = mapping; left.byte_count = address - mapping.address;
                fragments.push_back(left); survivors.push_back(left);
            }
            if (mapping_end > end) {
                auto right = mapping; right.address = end;
                right.byte_count = mapping_end - end;
                if (right.direct_offset > UINT64_MAX - (end - mapping.address)) return Invalid;
                right.direct_offset += end - mapping.address;
                fragments.push_back(right); survivors.push_back(right);
            }
        }
        // Host munmap would happily consume holes. Require one exact owned
        // covering union first, rejecting gaps and overlapping/duplicate owners.
        // Map insertion order and physical adjacency do not define VA ownership.
        std::sort(originals.begin(), originals.end(), [](const auto& a, const auto& b) {return a.address < b.address;});
        auto cursor = address;
        for (const auto& mapping : originals) {
            if (std::max(address, mapping.address) != cursor) return Invalid;
            cursor = std::min(end, mapping.address + mapping.byte_count);
        }
        if (cursor != end) return Invalid;
#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)
        if (!g_ps5_immutable_pages.ExposeVirtual(address, byte_count,
                Lsx4::Ps5Desktop::AmmImmutablePageWatch::ExposureReason::RetiredMapping)) return Busy;
        // Retire signal readers of the OLD VA before the kernel may recycle it.
        if (!Ps5PublishWatchViewsLocked(survivors) && !g_ps5_immutable_pages.Disable()) return Busy;
#endif
        // Prepare all survivor metadata before the irreversible syscall. One
        // host operation avoids a partially unmapped multi-view transaction.
#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)
        if (munmap(reinterpret_cast<void*>(address), static_cast<std::size_t>(byte_count)) != 0) {
            (void)Ps5PublishWatchViewsLocked(g_runtime.amm_guest_mappings);
            return Busy;
        }
#else
        if (munmap(reinterpret_cast<void*>(address), static_cast<std::size_t>(byte_count)) != 0) return Busy;
#endif
        for (const auto& original : originals) {
            (void)g_runtime.mappings.EraseExact(original.address, original.byte_count, true);
        }
        for (const auto& fragment : fragments) {
            (void)RegisterAmmGuestMappingLocked(fragment.address, fragment.byte_count,
                fragment.guest_protection);
        }
        g_runtime.amm_guest_mappings.swap(survivors);
        std::erase_if(g_runtime.direct_allocations, [&](const auto& allocation) {
            return allocation.automatic && std::none_of(g_runtime.amm_guest_mappings.begin(), g_runtime.amm_guest_mappings.end(),
                [&](const auto& mapping) {return mapping.direct_offset < allocation.offset + allocation.byte_count && allocation.offset < mapping.direct_offset + mapping.byte_count;});
        });
        return 0;
    }
    if (protection & ~UINT32_C(0x3f7)) return Invalid;
    // AMPR/ACP access requires host CPU access for the ordered transfer engine.
    auto normalized = protection & 0x37u;
    if (protection & 0x140u) normalized |= 1u;
    if (protection & 0x280u) normalized |= 3u;
    const auto gpu_protection = protection & 0x30u;
    if (!(normalized & 7u) && gpu_protection == 0u) return Unsupported;
    std::uint32_t guest_protection{}; int host_protection{};
    if (normalized & 1u) {guest_protection |= LSX4_PS5_GUEST_READ; host_protection |= PROT_READ;}
    if (normalized & 2u) {guest_protection |= LSX4_PS5_GUEST_READ | LSX4_PS5_GUEST_WRITE; host_protection |= PROT_READ | PROT_WRITE;}
    if (normalized & 4u) {guest_protection |= LSX4_PS5_GUEST_READ | LSX4_PS5_GUEST_EXECUTE; host_protection |= PROT_READ | PROT_EXEC;}
    bool auto_allocation = type == 8;
    if (auto_allocation) {
        direct_offset = 0;
        while (direct_offset < Ps5DirectMemorySize && byte_count <= Ps5DirectMemorySize - direct_offset) {
            const auto conflict = std::find_if(g_runtime.direct_allocations.begin(), g_runtime.direct_allocations.end(),
                [&](const auto& allocation) {return direct_offset < allocation.offset + allocation.byte_count && allocation.offset < direct_offset + byte_count;});
            if (conflict == g_runtime.direct_allocations.end()) break;
            if (!AlignUp(conflict->offset + conflict->byte_count, Page, direct_offset)) return NoMemory;
        }
        if (direct_offset >= Ps5DirectMemorySize || byte_count > Ps5DirectMemorySize - direct_offset) return NoMemory;
    } else {
        const auto allocation = std::find_if(g_runtime.direct_allocations.begin(), g_runtime.direct_allocations.end(),
            [&](const auto& candidate) {return direct_offset >= candidate.offset && direct_offset - candidate.offset <= candidate.byte_count && byte_count <= candidate.byte_count - (direct_offset - candidate.offset);});
        if (allocation == g_runtime.direct_allocations.end()) return Invalid;
    }
    if (g_runtime.amm_physical_fd < 0) {
#if defined(SYS_memfd_create)
        const int fd = static_cast<int>(syscall(SYS_memfd_create, "lsx4-ps5-amm", 1u /* MFD_CLOEXEC */));
        if (fd < 0) return NoMemory;
        if (ftruncate(fd, static_cast<off_t>(Ps5DirectMemorySize)) != 0) {close(fd); return NoMemory;}
        g_runtime.amm_physical_fd = fd;
#else
        return Unsupported;
#endif
    }
    // A hint is deliberately not MAP_FIXED: an unrelated host mapping must
    // never be overwritten. A kernel-selected different address is rejected.
#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)
    if (g_ps5_gpu_only_amm_pins.ConflictsPhysical(direct_offset, byte_count)) return Busy;
    if (!g_ps5_immutable_pages.BeforeNewAlias(direct_offset, byte_count)) return Busy;
#endif
    void* allocation = mmap(reinterpret_cast<void*>(address), static_cast<std::size_t>(byte_count),
        host_protection, MAP_SHARED, g_runtime.amm_physical_fd, static_cast<off_t>(direct_offset));
    if (allocation == MAP_FAILED) return NoMemory;
    if (reinterpret_cast<std::uint64_t>(allocation) != address ||
        !RegisterAmmGuestMappingLocked(address, byte_count, guest_protection, label)) {
        munmap(allocation, static_cast<std::size_t>(byte_count)); return Busy;
    }
    if (auto_allocation) g_runtime.direct_allocations.push_back({direct_offset, byte_count, Page, memory_type, true});
    g_runtime.amm_guest_mappings.push_back({address, byte_count, direct_offset, guest_protection, auto_allocation, gpu_protection});
#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)
    (void)Ps5PublishWatchViewsLocked(g_runtime.amm_guest_mappings);
#endif
    return 0;
}

std::uint32_t ExecuteAmmCurrent(std::uint32_t type, std::uint64_t address,
    std::uint64_t byte_count, std::uint64_t direct_offset,
    std::uint32_t protection, std::int32_t memory_type) {
    const std::lock_guard lock{g_runtime.mutex};
    return ExecuteAmmCurrentLocked(type, address, byte_count, direct_offset, protection, memory_type);
}

bool TryMapDirectCurrent(const Lsx4::Translation::HleBridgeRequest& request, std::uint64_t& result, const char* label = "ps5-amm-memory") {
    const auto output = request.integer_arguments[0], size = request.integer_arguments[1];
    const auto protection = static_cast<std::uint32_t>(request.integer_arguments[2]);
    const auto flags = static_cast<std::uint32_t>(request.integer_arguments[3]);
    const auto offset = request.integer_arguments[4];
    const auto alignment = request.integer_arguments[5] ? request.integer_arguments[5] : UINT64_C(0x4000);
    if (!output || !size || (size & 0x3fff) || !IsPowerOfTwo(alignment) || alignment < 0x4000 || (flags & ~0x10u)) {
        result = OrbisError(UINT32_C(0x80020003)); return true;
    }
    const std::lock_guard lock{g_runtime.mutex};
    std::uint64_t address{};
    if (!HasAccessLocked(output, 8, LSX4_PS5_GUEST_WRITE) || !GuestReadU64Locked(output, address)) {
        result = OrbisError(UINT32_C(0x80020101)); return true;
    }
    if (!address) {
        if ((flags & 0x10u) || !AlignUp(g_runtime.next_direct_map_hint, alignment, address)) {
            result = OrbisError(UINT32_C(0x80020003)); return true;
        }
    }
    if (address & (alignment - 1)) {result = OrbisError(UINT32_C(0x80020003)); return true;}
    auto error = ExecuteAmmCurrentLocked(9, address, size, offset, protection, 0, label);
    if (error) {result = OrbisError(error); return true;}
    // Both output validation and mapping registration remain under the same lock.
    std::memcpy(reinterpret_cast<void*>(output), &address, 8);
    g_runtime.next_direct_map_hint = std::max(g_runtime.next_direct_map_hint, address + size);
    result = 0; return true;
}

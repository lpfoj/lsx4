// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
// PS5-only opaque pthread rwlocks. ABI/policy reference: pinned upstream
// 85876388, src/kernel/pthread.cpp and src/libs/libKernel.cpp. No PS4 registry edits.
// Native policy gives waiting writers priority, but permits recursive readers
// and the writer's own read acquisitions; unlock retires reads before the write.

struct Ps5GuestRwlock {
    std::mutex mutex;
    std::condition_variable condition;
    std::unordered_map<std::uint64_t, std::uint32_t> readers;
    std::uint64_t writer{};
    std::uint64_t reader_count{};
    std::uint32_t waiting_writers{};

    int Acquire(std::uint64_t owner, bool write, bool try_only) {
        std::unique_lock lock{mutex};
        if (!owner) return 22;
        if (write && (writer == owner || readers.contains(owner))) return 11;
        const auto ready = [&] {
            return write ? !writer && !reader_count
                : writer == owner || (!writer && (!waiting_writers || readers.contains(owner)));
        };
        if (!ready() && try_only) return 16;
        const bool waiting = write && !ready();
        if (waiting) ++waiting_writers;
        while (!ready() && !g_runtime.shutdown_requested.load(std::memory_order_acquire)) {
            condition.wait_for(lock, std::chrono::milliseconds(10));
            DeliverGuestExceptionsUnlocked(lock);
        }
        if (waiting) { --waiting_writers; condition.notify_all(); }
        if (g_runtime.shutdown_requested.load(std::memory_order_acquire)) return 85;
        if (write) writer = owner;
        else {
            const auto found = readers.find(owner);
            if (found != readers.end() && found->second == UINT32_MAX) return 35;
            ++readers[owner]; ++reader_count;
        }
        return 0;
    }

    int Unlock(std::uint64_t owner) {
        const std::lock_guard lock{mutex};
        const auto found = readers.find(owner);
        if (found != readers.end()) {
            --reader_count;
            if (!--found->second) readers.erase(found);
        } else if (writer == owner && owner) writer = 0;
        else return 1;
        condition.notify_all();
        return 0;
    }
    bool Idle() {
        const std::lock_guard lock{mutex};
        return !writer && !reader_count && !waiting_writers;
    }
};

std::mutex g_ps5_rwlock_registry_mutex;
std::unordered_map<std::uint64_t, std::shared_ptr<Ps5GuestRwlock>> g_ps5_rwlocks;
std::unordered_map<std::uint64_t, int> g_ps5_rwlock_attributes;

// Caller holds g_runtime.mutex; objects are opaque and session-owned. The
// monotonic pool prevents stale handles acquiring a newly recycled object.
std::uint64_t AllocatePs5RwlockHandleLocked() {
    if (!EnsureHleDataLocked() ||
        g_runtime.next_mutex_object_offset > Ps5HleDataSize - Ps5MutexObjectSize) return 0;
    auto* object = g_runtime.hle_data + g_runtime.next_mutex_object_offset;
    g_runtime.next_mutex_object_offset += Ps5MutexObjectSize;
    std::fill_n(object, Ps5MutexObjectSize, std::uint8_t{});
    return reinterpret_cast<std::uint64_t>(object);
}

void ResetGuestRwlocks() {
    // Only after all executions have drained, just like ResetGuestFonts.
    const std::lock_guard lock{g_ps5_rwlock_registry_mutex};
    g_ps5_rwlocks.clear();
    g_ps5_rwlock_attributes.clear();
}

bool TryGuestRwlockOperation(std::string_view symbol,
    const Lsx4::Translation::HleBridgeRequest& request, std::uint64_t& result) {
    enum class Op { None, Init, Destroy, Read, Write, TryRead, TryWrite, Unlock,
                    AttrInit, AttrDestroy, AttrType };
    Op op{Op::None}; bool posix{};
    // Only exports actually present in the pinned PS5 libKernel scopes.
    if (symbol == "6ULAa0fq4jA") op = Op::Init;
    else if (symbol == "BB+kb08Tl9A") op = Op::Destroy;
    else if (symbol == "Ox9i0c7L5w0") op = Op::Read;
    else if (symbol == "mqdNorrB+gI") op = Op::Write;
    else if (symbol == "bIHoZCTomsI") op = Op::TryWrite;
    else if (symbol == "+L98PIbGttk") op = Op::Unlock;
    else if (symbol == "yOfGg-I1ZII") op = Op::AttrInit;
    else if (symbol == "i2ifZ3fS2fo") op = Op::AttrDestroy;
    else if (symbol == "h-OifiouBd8") op = Op::AttrType;
    else {
        posix = true;
        if (symbol == "ytQULN-nhL4") op = Op::Init;
        else if (symbol == "1471ajPzxh0") op = Op::Destroy;
        else if (symbol == "iGjsr1WAtI0") op = Op::Read;
        else if (symbol == "sIlRvQqsN2Y") op = Op::Write;
        else if (symbol == "SFxTMOfuCkE") op = Op::TryRead;
        else if (symbol == "XhWHn6P5R7U") op = Op::TryWrite;
        else if (symbol == "EgmLo6EWgso") op = Op::Unlock;
        else if (symbol == "xFebsA4YsFI") op = Op::AttrInit;
        else if (symbol == "qsdmgXjqSgk") op = Op::AttrDestroy;
    }
    if (op == Op::None) return false;
    const auto finish = [&](int error) {
        result = error && !posix ? OrbisError(0x80020000u | static_cast<std::uint32_t>(error))
                                : static_cast<std::uint64_t>(error);
        return true;
    };
    const auto address = request.integer_arguments[0];
    if (!address) return finish(22);
    std::shared_ptr<Ps5GuestRwlock> rwlock;
    {
        // Complete-span validation and handle publication are atomic relative
        // to guest mapping changes. Never hold either registry during a wait.
        const std::lock_guard runtime_lock{g_runtime.mutex};
        const std::lock_guard registry_lock{g_ps5_rwlock_registry_mutex};
        if (!HasAccessLocked(address, sizeof(std::uint64_t), LSX4_PS5_GUEST_READ)) return finish(14);
        std::uint64_t handle{};
        std::memcpy(&handle, reinterpret_cast<void*>(address), sizeof(handle));
        const bool changes_slot = op == Op::Init || op == Op::Destroy ||
            op == Op::AttrInit || op == Op::AttrDestroy || handle == 0;
        if (changes_slot && !HasAccessLocked(address, sizeof(handle), LSX4_PS5_GUEST_WRITE)) return finish(14);
        const auto publish = [&](std::uint64_t value) {
            std::memcpy(reinterpret_cast<void*>(address), &value, sizeof(value));
        };
        if (op == Op::AttrInit) {
            if (g_ps5_rwlock_attributes.contains(handle)) return finish(16);
            const auto allocated = AllocatePs5RwlockHandleLocked();
            if (!allocated) return finish(12);
            g_ps5_rwlock_attributes.emplace(allocated, 1);
            publish(allocated);
            return finish(0);
        }
        if (op == Op::AttrDestroy || op == Op::AttrType) {
            const auto found = g_ps5_rwlock_attributes.find(handle);
            if (found == g_ps5_rwlock_attributes.end()) return finish(22);
            if (op == Op::AttrDestroy) {
                g_ps5_rwlock_attributes.erase(found); publish(0);
            } else {
                const auto type = static_cast<std::int32_t>(request.integer_arguments[1]);
                if (type < 0 || type > 2) return finish(22);
                found->second = type; // Native PS5 lock policy remains cooperative writer-first.
            }
            return finish(0);
        }
        if (op == Op::Init) {
            if (g_ps5_rwlocks.contains(handle)) return finish(16);
            const auto attr_address = request.integer_arguments[1];
            if (attr_address) {
                if (!HasAccessLocked(attr_address, sizeof(handle), LSX4_PS5_GUEST_READ)) return finish(14);
                std::uint64_t attr{};
                std::memcpy(&attr, reinterpret_cast<void*>(attr_address), sizeof(attr));
                if (!g_ps5_rwlock_attributes.contains(attr)) return finish(22);
            }
        }
        if (op == Op::Destroy) {
            if (!handle) return finish(0); // Static, never initialized.
            const auto found = g_ps5_rwlocks.find(handle);
            if (found == g_ps5_rwlocks.end()) return finish(22);
            // A shared_ptr is a lease acquired under this same registry lock.
            // Retirement cannot pass an admitted/in-flight operation.
            if (found->second.use_count() != 1 || !found->second->Idle()) return finish(16);
            g_ps5_rwlocks.erase(found); publish(1);
            return finish(0);
        }
        if (op == Op::Init || (!handle && op != Op::Unlock)) {
            const auto allocated = AllocatePs5RwlockHandleLocked();
            if (!allocated) return finish(12);
            rwlock = std::make_shared<Ps5GuestRwlock>();
            g_ps5_rwlocks.emplace(allocated, rwlock);
            publish(allocated);
            if (op == Op::Init) return finish(0);
        } else {
            const auto found = g_ps5_rwlocks.find(handle);
            if (found == g_ps5_rwlocks.end()) return finish(22);
            rwlock = found->second;
        }
    }
    auto owner = g_current_guest_thread_handle;
    if (!owner) {
        // Runtime startup can invoke HLE before a guest handle is registered.
        // Separate stable IDs from guest IDs, without altering PS4 ownership.
        static std::atomic<std::uint64_t> next{UINT64_C(0x8000000000000000)};
        thread_local const auto startup_owner = next.fetch_add(1, std::memory_order_relaxed);
        owner = startup_owner;
    }
    const auto error = op == Op::Unlock ? rwlock->Unlock(owner)
        : rwlock->Acquire(owner, op == Op::Write || op == Op::TryWrite,
                          op == Op::TryRead || op == Op::TryWrite);
    if (error == 85) (void)CompletePs5GuestExecution(0);
    return finish(error);
}

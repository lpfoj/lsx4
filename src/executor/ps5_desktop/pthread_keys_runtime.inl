// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
// PS5 pthread-specific values: exact pinned libKernel/Posix ABI, 256 keys,
// four destructor rounds. Guest callbacks never execute under a registry lock.
struct Ps5PthreadKey {
    bool used{};
    std::uint64_t generation{};
    std::uint64_t destructor{};
    std::unordered_map<std::uint64_t, std::uint64_t> values;
};
std::mutex g_ps5_pthread_keys_mutex;
std::array<Ps5PthreadKey, 256> g_ps5_pthread_keys;

std::uint64_t Ps5PthreadKeyOwner() {
    if (g_current_guest_thread_handle) return g_current_guest_thread_handle;
    static std::atomic<std::uint64_t> next{UINT64_C(0x8000000000000000)};
    thread_local const auto startup_owner = next.fetch_add(1, std::memory_order_relaxed);
    return startup_owner;
}

void ResetGuestPthreadKeys() {
    const std::lock_guard lock{g_ps5_pthread_keys_mutex};
    for (auto& key : g_ps5_pthread_keys) {
        key.used = false; ++key.generation; key.destructor = 0; key.values.clear();
    }
}

bool TryGuestPthreadKeyOperation(std::string_view symbol,
    const Lsx4::Translation::HleBridgeRequest& request, std::uint64_t& result) {
    const bool create = symbol == "geDaqgH9lTg" || symbol == "mqULNdimTn0";
    const bool destroy = symbol == "PrdHuuDekhY" || symbol == "6BpEZuDT7YI";
    const bool set = symbol == "+BzXYkqYeLE" || symbol == "WrOLvHU0yQM";
    const bool get = symbol == "eoht7mQOCmo" || symbol == "0-KXaS70xy4";
    if (!create && !destroy && !set && !get) return false;
    const bool posix = symbol == "mqULNdimTn0" || symbol == "6BpEZuDT7YI" ||
                       symbol == "WrOLvHU0yQM" || symbol == "0-KXaS70xy4";
    const auto finish = [&](int error) {
        result = error && !posix ? OrbisError(0x80020000u | static_cast<std::uint32_t>(error))
                                : static_cast<std::uint64_t>(error);
        return true;
    };
    if (create) {
        const auto output = request.integer_arguments[0];
        const auto destructor = request.integer_arguments[1];
        if (!output) return finish(22);
        const std::lock_guard runtime_lock{g_runtime.mutex};
        if (!HasAccessLocked(output, sizeof(std::uint32_t), LSX4_PS5_GUEST_WRITE)) return finish(14);
        if (destructor && !HasAccessLocked(destructor, 1, LSX4_PS5_GUEST_EXECUTE)) return finish(14);
        const std::lock_guard key_lock{g_ps5_pthread_keys_mutex};
        for (std::uint32_t index = 0; index < g_ps5_pthread_keys.size(); ++index) {
            auto& key = g_ps5_pthread_keys[index];
            if (key.used) continue;
            key.used = true; ++key.generation; key.destructor = destructor; key.values.clear();
            std::memcpy(reinterpret_cast<void*>(output), &index, sizeof(index));
            return finish(0);
        }
        return finish(35);
    }
    const auto index = request.integer_arguments[0];
    const std::lock_guard key_lock{g_ps5_pthread_keys_mutex};
    if (index >= g_ps5_pthread_keys.size() || !g_ps5_pthread_keys[index].used) {
        if (get) { result = 0; return true; }
        return finish(22);
    }
    auto& key = g_ps5_pthread_keys[index];
    if (destroy) {
        key.used = false; ++key.generation; key.destructor = 0; key.values.clear();
        return finish(0); // pthread_key_delete does not run destructors.
    }
    const auto owner = Ps5PthreadKeyOwner();
    if (set) {
        const auto value = request.integer_arguments[1];
        // Values are opaque: do not dereference/reject non-memory tokens.
        if (value) key.values[owner] = value;
        else key.values.erase(owner);
        return finish(0);
    }
    const auto found = key.values.find(owner);
    result = found == key.values.end() ? 0 : found->second;
    return true;
}

bool DrainGuestThreadKeys(std::uint64_t owner, const Lsx4Ps5GuestEntry& source,
                         bool run_destructors) {
    struct Callback {std::uint32_t index; std::uint64_t generation, address, value;};
    bool ok = true;
    for (unsigned round = 0; run_destructors && ok && round < 4; ++round) {
        std::vector<Callback> callbacks;
        {
            const std::lock_guard lock{g_ps5_pthread_keys_mutex};
            for (std::uint32_t index = 0; index < g_ps5_pthread_keys.size(); ++index) {
                auto& key = g_ps5_pthread_keys[index];
                const auto found = key.values.find(owner);
                if (!key.used || !key.destructor || found == key.values.end()) continue;
                callbacks.push_back({index, key.generation, key.destructor, found->second});
                key.values.erase(found); // Publish NULL before invoking/re-setting.
            }
        }
        if (callbacks.empty()) break;
        for (const auto& callback : callbacks) {
            if (g_runtime.shutdown_requested.load(std::memory_order_acquire)) break;
            {
                const std::lock_guard lock{g_ps5_pthread_keys_mutex};
                const auto& key = g_ps5_pthread_keys[callback.index];
                if (!key.used || key.generation != callback.generation) continue;
            }
            Lsx4Ps5GuestEntry entry{};
            entry.address = callback.address; entry.argument_count = 1;
            entry.arguments[0] = callback.value;
            entry.fs_base = source.fs_base; entry.stack_base = source.stack_base;
            entry.stack_size = source.stack_size;
            Lsx4Ps5GuestResult callback_result{};
            if (executor_lsx4_ps5_runtime_execute(&entry, &callback_result) != LSX4_PS5_EXECUTE_OK) {
                ok = false; break;
            }
        }
    }
    const std::lock_guard lock{g_ps5_pthread_keys_mutex};
    for (auto& key : g_ps5_pthread_keys) key.values.erase(owner);
    return ok;
}

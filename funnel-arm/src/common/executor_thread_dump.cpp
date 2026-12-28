// SPDX-License-Identifier: GPL-2.0-or-later
#include "common/executor_thread_dump.h"

#ifdef __ANDROID__

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
#include <vector>
#include <dirent.h>
#include <dlfcn.h>
#include <signal.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <unistd.h>
#include <unwind.h>
#include <android/log.h>

namespace Common {
namespace {

constexpr int DumpSignal = 36; // SIGRTMIN + 4 on bionic; unused by FEX and the emulator.
constexpr size_t MaxFrames = 48;

struct DumpSlot {
    std::atomic<int> state{0}; // 0 idle, 1 requested, 2 filled
    pid_t tid{0};
    size_t count{0};
    uintptr_t pcs[MaxFrames];
};

// One slot per signalled thread; indexed by the watcher, looked up by tid in the handler.
constexpr size_t MaxThreads = 256;
DumpSlot g_slots[MaxThreads];
std::atomic<size_t> g_slot_count{0};

struct UnwindState {
    uintptr_t* pcs;
    size_t count;
    size_t max;
};

_Unwind_Reason_Code UnwindCallback(_Unwind_Context* context, void* arg) {
    auto* state = static_cast<UnwindState*>(arg);
    const uintptr_t pc = _Unwind_GetIP(context);
    if (pc != 0) {
        if (state->count >= state->max) {
            return _URC_END_OF_STACK;
        }
        state->pcs[state->count++] = pc;
    }
    return _URC_NO_REASON;
}

void DumpSignalHandler(int, siginfo_t*, void*) {
    const pid_t tid = static_cast<pid_t>(syscall(__NR_gettid));
    const size_t n = g_slot_count.load(std::memory_order_acquire);
    for (size_t i = 0; i < n; ++i) {
        DumpSlot& slot = g_slots[i];
        if (slot.tid != tid || slot.state.load(std::memory_order_acquire) != 1) {
            continue;
        }
        UnwindState state{slot.pcs, 0, MaxFrames};
        _Unwind_Backtrace(UnwindCallback, &state);
        slot.count = state.count;
        slot.state.store(2, std::memory_order_release);
        return;
    }
}

std::string ThreadName(pid_t tid) {
    char path[64];
    std::snprintf(path, sizeof(path), "/proc/self/task/%d/comm", tid);
    FILE* f = std::fopen(path, "r");
    if (!f) {
        return "?";
    }
    char buf[64] = {};
    if (!std::fgets(buf, sizeof(buf), f)) {
        buf[0] = 0;
    }
    std::fclose(f);
    std::string name{buf};
    while (!name.empty() && (name.back() == '\n' || name.back() == '\r')) {
        name.pop_back();
    }
    return name;
}

std::string ThreadWait(pid_t tid) {
    char path[64];
    std::snprintf(path, sizeof(path), "/proc/self/task/%d/wchan", tid);
    FILE* f = std::fopen(path, "r");
    if (!f) {
        return "";
    }
    char buf[96] = {};
    if (!std::fgets(buf, sizeof(buf), f)) {
        buf[0] = 0;
    }
    std::fclose(f);
    return std::string{buf};
}

void DumpAllThreads() {
    std::vector<pid_t> tids;
    if (DIR* dir = opendir("/proc/self/task")) {
        while (dirent* entry = readdir(dir)) {
            if (entry->d_name[0] == '.') {
                continue;
            }
            tids.push_back(static_cast<pid_t>(std::atoi(entry->d_name)));
        }
        closedir(dir);
    }
    const pid_t self = static_cast<pid_t>(syscall(__NR_gettid));
    size_t n = 0;
    for (const pid_t tid : tids) {
        if (tid == self || n >= MaxThreads) {
            continue;
        }
        g_slots[n].tid = tid;
        g_slots[n].count = 0;
        g_slots[n].state.store(1, std::memory_order_release);
        ++n;
    }
    g_slot_count.store(n, std::memory_order_release);
    const pid_t pid = getpid();
    for (size_t i = 0; i < n; ++i) {
        syscall(__NR_tgkill, pid, g_slots[i].tid, DumpSignal);
    }
    // Give handlers up to two seconds.
    for (int spin = 0; spin < 200; ++spin) {
        bool all = true;
        for (size_t i = 0; i < n; ++i) {
            if (g_slots[i].state.load(std::memory_order_acquire) != 2) {
                all = false;
                break;
            }
        }
        if (all) {
            break;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    __android_log_print(ANDROID_LOG_INFO, "LSX4Native", "[EXECUTOR_THREAD_DUMP] begin threads=%zu", n);
    for (size_t i = 0; i < n; ++i) {
        DumpSlot& slot = g_slots[i];
        const std::string name = ThreadName(slot.tid);
        const std::string wait = ThreadWait(slot.tid);
        if (slot.state.load(std::memory_order_acquire) != 2) {
            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                "[EXECUTOR_THREAD_DUMP] tid=%d name=%s wchan=%s (no response)", slot.tid,
                                name.c_str(), wait.c_str());
            slot.state.store(0, std::memory_order_release);
            continue;
        }
        __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                            "[EXECUTOR_THREAD_DUMP] tid=%d name=%s wchan=%s frames=%zu", slot.tid,
                            name.c_str(), wait.c_str(), slot.count);
        // Skip the signal trampoline frames (handler + libc restorer) for readability.
        for (size_t f = 0; f < slot.count; ++f) {
            const uintptr_t pc = slot.pcs[f];
            Dl_info info{};
            const char* module = "?";
            uintptr_t offset = pc;
            const char* symbol = "";
            if (dladdr(reinterpret_cast<void*>(pc), &info) != 0) {
                if (info.dli_fname) {
                    module = std::strrchr(info.dli_fname, '/') ? std::strrchr(info.dli_fname, '/') + 1
                                                               : info.dli_fname;
                }
                offset = pc - reinterpret_cast<uintptr_t>(info.dli_fbase);
                if (info.dli_sname) {
                    symbol = info.dli_sname;
                }
            }
            __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                                "[EXECUTOR_THREAD_DUMP]   tid=%d #%02zu %s+0x%llx %s", slot.tid, f, module,
                                static_cast<unsigned long long>(offset), symbol);
        }
        slot.state.store(0, std::memory_order_release);
    }
    __android_log_print(ANDROID_LOG_INFO, "LSX4Native", "[EXECUTOR_THREAD_DUMP] end");
}

void WatcherLoop() {
    constexpr const char* trigger = "/data/data/app.lsx4.android/files/lsx4-home/run-dump-threads";
    while (true) {
        std::this_thread::sleep_for(std::chrono::milliseconds(500));
        if (::access(trigger, F_OK) != 0) {
            continue;
        }
        ::unlink(trigger);
        DumpAllThreads();
    }
}

} // namespace

void ExecutorThreadDumpStart() {
    static std::atomic<bool> started{false};
    if (started.exchange(true)) {
        return;
    }
    if (::access("/data/data/app.lsx4.android/files/lsx4-home/run-diag-thread-dump-watch", F_OK) != 0) {
        return;
    }
    struct sigaction action{};
    action.sa_sigaction = DumpSignalHandler;
    action.sa_flags = SA_SIGINFO | SA_RESTART | SA_ONSTACK;
    sigemptyset(&action.sa_mask);
    if (sigaction(DumpSignal, &action, nullptr) != 0) {
        __android_log_print(ANDROID_LOG_WARN, "LSX4Native",
                            "[EXECUTOR_THREAD_DUMP] sigaction failed errno=%d", errno);
        return;
    }
    std::thread(WatcherLoop).detach();
    __android_log_print(ANDROID_LOG_INFO, "LSX4Native",
                        "[EXECUTOR_THREAD_DUMP] watcher armed (touch files/lsx4-home/run-dump-threads)");
}

} // namespace Common

#else

namespace Common {
void ExecutorThreadDumpStart() {}
} // namespace Common

#endif

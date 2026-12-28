












#include <jni.h>

#include <atomic>
#include <csignal>
#include <cstdint>
#include <cstring>
#include <pthread.h>
#include <ucontext.h>
#include <unistd.h>

namespace {

struct Chain {
    struct sigaction slots[2]{};
    std::atomic<int> current{-1};
};

Chain g_chain;
std::atomic<std::uint64_t> g_emulated{0};
thread_local int t_depth = 0;

void Handler(int signal, siginfo_t* information, void* raw_context);

bool Emulate(siginfo_t* information, void* raw_context) {
    if (information == nullptr || raw_context == nullptr || information->si_code != BUS_ADRALN) {
        return false;
    }
    auto& machine = static_cast<ucontext_t*>(raw_context)->uc_mcontext;
    std::uint32_t instruction{};
    std::memcpy(&instruction, reinterpret_cast<const void*>(machine.pc), sizeof(instruction));
    const unsigned size = 1u << (instruction >> 30);
    const unsigned rt = instruction & 31u;
    const unsigned rn = (instruction >> 5) & 31u;
    std::int64_t offset = 0;
    bool store = false;
    bool sign_extend = false;
    bool to_w = false;
    if ((instruction & 0x3FFFFC00u) == 0x089FFC00u) {
        store = true;
    } else if ((instruction & 0x3FFFFC00u) == 0x08DFFC00u ||
               (instruction & 0x3FFFFC00u) == 0x38BFC000u) {
    } else if ((instruction & 0x3F200C00u) == 0x19000000u) {
        const unsigned opc = (instruction >> 22) & 3u;
        offset = static_cast<std::int32_t>(instruction << 11) >> 23;
        if (opc == 0) {
            store = true;
        } else if (opc >= 2) {
            if (size == 8 || (size == 4 && opc == 3)) return false;
            sign_extend = true;
            to_w = opc == 3;
        }
    } else {
        return false;
    }
    const std::uint64_t base = rn == 31 ? machine.sp : machine.regs[rn];
    auto* const address = reinterpret_cast<unsigned char*>(base + static_cast<std::uint64_t>(offset));
    if (address != information->si_addr) return false;
    std::atomic_thread_fence(std::memory_order_seq_cst);
    if (store) {
        const std::uint64_t value = rt == 31 ? 0 : machine.regs[rt];
        std::memcpy(address, &value, size);
    } else {
        std::uint64_t value = 0;
        std::memcpy(&value, address, size);
        if (sign_extend) {
            const unsigned shift = 64u - size * 8u;
            value = static_cast<std::uint64_t>(static_cast<std::int64_t>(value << shift) >> shift);
            if (to_w) value &= 0xFFFFFFFFull;
        }
        if (rt != 31) machine.regs[rt] = value;
    }
    std::atomic_thread_fence(std::memory_order_seq_cst);
    machine.pc += 4;
    g_emulated.fetch_add(1, std::memory_order_relaxed);
    return true;
}

void Forward(int signal, siginfo_t* information, void* raw_context, const struct sigaction& previous) {
    if ((previous.sa_flags & SA_SIGINFO) != 0 && previous.sa_sigaction != nullptr &&
        previous.sa_sigaction != &Handler) {
        previous.sa_sigaction(signal, information, raw_context);
        return;
    }
    if (previous.sa_handler == SIG_IGN) return;
    if (previous.sa_handler != SIG_DFL && previous.sa_handler != nullptr &&
        reinterpret_cast<void*>(previous.sa_handler) != reinterpret_cast<void*>(&Handler)) {
        previous.sa_handler(signal);
        return;
    }
    struct sigaction fallback{};
    fallback.sa_handler = SIG_DFL;
    sigaction(signal, &fallback, nullptr);
    raise(signal);
}

void Handler(int signal, siginfo_t* information, void* raw_context) {
    if (Emulate(information, raw_context)) return;
    const int slot = g_chain.current.load(std::memory_order_acquire);


    if (slot < 0 || t_depth > 0) {
        struct sigaction fallback{};
        fallback.sa_handler = SIG_DFL;
        Forward(signal, information, raw_context, fallback);
        return;
    }
    ++t_depth;
    Forward(signal, information, raw_context, g_chain.slots[slot]);
    --t_depth;
}

pthread_mutex_t g_install_lock = PTHREAD_MUTEX_INITIALIZER;

bool InstallFirst() {
    pthread_mutex_lock(&g_install_lock);
    struct sigaction current{};
    if (sigaction(SIGBUS, nullptr, &current) != 0 ||
        ((current.sa_flags & SA_SIGINFO) != 0 && current.sa_sigaction == &Handler)) {
        pthread_mutex_unlock(&g_install_lock);
        return true;
    }
    const int next = g_chain.current.load(std::memory_order_relaxed) == 0 ? 1 : 0;
    g_chain.slots[next] = current;
    g_chain.current.store(next, std::memory_order_release);
    struct sigaction action{};
    action.sa_sigaction = &Handler;
    sigemptyset(&action.sa_mask);
    action.sa_flags = SA_SIGINFO | SA_ONSTACK;
    const bool installed = sigaction(SIGBUS, &action, nullptr) == 0;
    pthread_mutex_unlock(&g_install_lock);
    return installed;
}

void* Watchdog(void*) {

    for (int tick = 0;; ++tick) {
        InstallFirst();
        usleep(tick < 1200 ? 100000 : 1000000);
    }
    return nullptr;
}

}

extern "C" JNIEXPORT jboolean JNICALL
Java_app_lsx4_android_UnalignedAccessGuard_install(JNIEnv*, jclass) {
    static std::atomic<bool> started{false};
    if (!InstallFirst()) return JNI_FALSE;
    if (!started.exchange(true)) {
        pthread_t thread;
        if (pthread_create(&thread, nullptr, &Watchdog, nullptr) == 0) pthread_detach(thread);
    }
    return JNI_TRUE;
}

extern "C" JNIEXPORT jlong JNICALL
Java_app_lsx4_android_UnalignedAccessGuard_emulated(JNIEnv*, jclass) {
    return static_cast<jlong>(g_emulated.load(std::memory_order_relaxed));
}

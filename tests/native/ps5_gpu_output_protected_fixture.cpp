// SPDX-License-Identifier: GPL-2.0-or-later





#define LSX4_PS5_DESKTOP_PATH 1
#include "executor/ps5_desktop/arm64_write_fault.h"
#include "executor/ps5_desktop/gen5_gpu_output_mailbox.h"
#include "executor/ps5_desktop/gen5_gpu_output_publication.h"
#include "executor/ps5_desktop/gen5_protected_canonical_io.h"
#include <cassert>
#include <cstdio>
#include <mutex>
#include <signal.h>
#include <thread>
#include <ucontext.h>
#include <vector>
using namespace Lsx4::Ps5Desktop;
using Gate = Gen5GpuOutputAuthority;
static Gate* active_gate;
static std::atomic<unsigned> reads{}, writes{};
static void Handler(int signal, siginfo_t* info, void* raw) {
    const int saved = errno;
    if (signal == SIGSEGV && info && raw && info->si_code == SEGV_ACCERR) {
        const auto kind = DecodeArm64DataFault(static_cast<ucontext_t*>(raw)->uc_mcontext.__reserved);
        if (kind != Arm64DataFault::Unknown && active_gate->HandleCpuFault(
                reinterpret_cast<std::uint64_t>(info->si_addr), kind == Arm64DataFault::Write)) {
            (kind == Arm64DataFault::Write ? writes : reads).fetch_add(1);
            errno = saved; return;
        }
    }
    _exit(80);
}
static bool Protect(void*, std::uint64_t address, std::size_t bytes, std::uint32_t rights) noexcept {
    return mprotect(reinterpret_cast<void*>(address), bytes, static_cast<int>(rights)) == 0;
}
int main() {
    alarm(15);
    const auto access = Gen5ProtectedCanonicalIo::OpenForCurrentProcess();
    if (!access) { std::puts("PRIVATE_PROTECTED_IO_UNAVAILABLE; canonical fallback required"); return 77; }
    const auto page = static_cast<std::size_t>(sysconf(_SC_PAGESIZE));
    void* p = mmap(nullptr, page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(p != MAP_FAILED);
    auto lease = std::shared_ptr<const void>(p, [page](const void* data) { assert(munmap(const_cast<void*>(data), page) == 0); });
    Gate::Range range{reinterpret_cast<std::uint64_t>(p), page, 0, 1};
    const auto io = Gen5ProtectedCanonicalIo::AdmitPrivate(access, range, lease); assert(io);
    assert(!Gen5ProtectedCanonicalIo::AdmitPrivate(access, range, {}));
    assert(!Gen5ProtectedCanonicalIo::AdmitPrivate(access, {UINT64_MAX, page, 0, 1}, lease));
    const std::array<Gate::View, 1> views{{{range.address, page, 0, 1, 3, false}}};
    const unsigned height = static_cast<unsigned>(page / 256);
    const auto plan = Gen5CanonicalImageUpdate::Create({0, 17, height, 4, page, 68u * height}); assert(plan);
    auto publication = Gen5GpuOutputPublication::Create(plan); assert(publication);
    std::vector<std::uint8_t> readback(68u * height);
    for (unsigned i = 0; i < readback.size(); ++i) readback[i] = static_cast<std::uint8_t>(i * 17u);
    Gate gate; active_gate = &gate; Gen5GpuOutputMailbox mailbox;
    assert(mailbox.Open(nullptr, Protect));
    struct sigaction action{}, previous{};
    action.sa_sigaction = Handler; action.sa_flags = SA_SIGINFO; sigemptyset(&action.sa_mask);
    assert(sigaction(SIGSEGV, &action, &previous) == 0);
    std::mutex observer_mutex;
    for (const bool write : {false, true}) {
        std::memset(p, 0xa7, page);
        assert(gate.Arm(range, views, page, mailbox.Backend()) == Gate::ArmResult::Ready);
        assert(gate.Commit());
        std::atomic<bool> finished{}; std::uint8_t observed{};
        std::thread publisher([&] {
            assert(mailbox.WaitRequest());
            assert(publication->Materialize(gate, readback,

                [&](auto) noexcept { assert(!finished); return true; },
                [&](auto destination) noexcept { return io->Read(destination); },
                [&](auto source) noexcept { return io->Write(source); }));
        });
        std::thread observer([&] {
            std::lock_guard lock{observer_mutex};
            volatile auto* bytes = static_cast<std::uint8_t*>(p);
            if (write) bytes[7] = 77; else observed = bytes[7];
            finished = true;
        });
        observer.join(); publisher.join(); assert(finished);
        assert(write ? static_cast<std::uint8_t*>(p)[7] == 77 : observed == readback[7]);
        for (unsigned y = 0; y < height; ++y) for (unsigned x = 0; x < 256; ++x) {
            const auto expected = write && y == 0 && x == 7 ? 77 : x < 68 ? readback[y * 68 + x] : 0xa7;
            assert(static_cast<std::uint8_t*>(p)[y * 256 + x] == expected);
        }
    }
    assert(reads == 1 && writes == 1 && gate.ResetAfterGuestQuiescence());



    for (unsigned iteration=0;iteration<20;++iteration) {
        std::memset(p,0xa7,page);
        const auto read_before=reads.load(),write_before=writes.load();
        assert(gate.Arm(range,views,page,mailbox.Backend(),true)==Gate::ArmResult::Ready);
        assert(gate.Commit());
        std::thread publisher([&] {
            assert(mailbox.WaitRequest());
            assert(publication->Materialize(gate,readback,
                [](auto)noexcept{return true;},
                [&](auto destination)noexcept{return io->Read(destination);},
                [&](auto source)noexcept{return io->Write(source);}));
            assert(mailbox.WaitRequest());
            assert(gate.ReleaseCpuReadable());
        });
        volatile auto* bytes=static_cast<std::uint8_t*>(p);
        assert(bytes[7]==readback[7]&&gate.State()==Gate::Phase::CpuReadable);
        assert(reads==read_before+1&&writes==write_before);
        for(unsigned n=0;n<100;++n)assert(bytes[7]==readback[7]);
        assert(reads==read_before+1);
        bytes[7]=77;publisher.join();
        assert(gate.State()==Gate::Phase::Released&&bytes[7]==77&&writes==write_before+1);
        for(unsigned y=0;y<height;++y)for(unsigned x=68;x<256;++x)assert(bytes[y*256+x]==0xa7);
        assert(gate.ResetAfterGuestQuiescence());
    }
    assert(sigaction(SIGSEGV, &previous, nullptr) == 0);
    mailbox.CloseAfterGuestQuiescence();
    std::printf("PASS page=%zu read_faults=%u write_faults=%u coherent_read_write_cycles=20 padding=exact observer_lock=held uid=%u\n",
        page, reads.load(), writes.load(), static_cast<unsigned>(getuid()));
}

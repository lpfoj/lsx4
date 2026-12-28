"""Execute production socket-option dispatch with observed native call arguments.

Both host timeout layouts are exercised without a device or network traffic.
The methods and enum diagnostics are extracted from production, not reimplemented.
"""

import os
import pathlib
import re
import subprocess
import tempfile
import unittest

from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = pathlib.Path(__file__).resolve().parents[1]
NETWORK = ROOT / "funnel-arm/src/core/libraries/network"


PREAMBLE = r'''
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <string_view>
#include "socket_timeout.h"
using u32 = std::uint32_t;
using s32 = std::int32_t;
using s64 = std::int64_t;
using TestWinsockUlong = std::uint32_t;
using TestSocklen = int;
struct TestTimeval { s64 tv_sec; s64 tv_usec; };
#define u_long TestWinsockUlong
#define socklen_t TestSocklen
#define timeval TestTimeval
struct linger { int l_onoff; int l_linger; };
struct OrbisNetLinger { s32 l_onoff; s32 l_linger; };
#define LOG_ERROR(...) do {} while(false)
#define UNREACHABLE_MSG(...) throw std::runtime_error("guest option reached host assert")
#define CHECK(x) do { if (!(x)) { std::fprintf(stderr,"line %d: %s\n",__LINE__,#x); return 1; } } while(false)
#if TEST_POSIX
#undef _WIN32
#else
#ifndef _WIN32
#define _WIN32 1
#endif
#endif
namespace Libraries::Kernel {
int guest_errno{};
int* __Error() { return &guest_errno; }
}
constexpr int SOL_SOCKET = 0x7123, IPPROTO_IP = 0x7211, IPPROTO_TCP = 0x7212, IPPROTO_IPV6 = 0x7213;
constexpr int FIONBIO = 0x7300;
int call_count{}, last_level{}, last_option{}, host_error{};
std::array<unsigned char, 32> last_value{};
int last_size{};
timeval native_read_value{2, 345000};
std::uint32_t native_read_milliseconds = 2345;
int setsockopt(int, int level, int option, const char* value, int size) {
    ++call_count; last_level = level; last_option = option; last_size = size;
    if (size > int(last_value.size())) throw std::runtime_error("unbounded host option");
    std::memcpy(last_value.data(), value, size);
    return host_error ? -1 : 0;
}
int getsockopt(int, int level, int option, char* value, socklen_t* size) {
    ++call_count; last_level = level; last_option = option;
    if (host_error) return -1;
#if TEST_POSIX
    const void* data = &native_read_value;
    const int available = sizeof(native_read_value);
#else
    const void* data = &native_read_milliseconds;
    const int available = sizeof(native_read_milliseconds);
#endif
    *size = std::min(*size, available);
    if (value) std::memcpy(value, data, *size);
    return 0;
}
int ioctl(int, int, void*) { return 0; }
int ioctlsocket(int, int, void*) { return 0; }
static int ConvertReturnErrorCode(int result) {
    if (result < 0) Libraries::Kernel::guest_errno = host_error;
    return result;
}
'''

CLASS = r'''
struct PosixSocket {
    std::mutex m_mutex;
    int sock = 12;
    int socket_type = ORBIS_NET_SOCK_STREAM;
    int sockopt_so_connecttimeo{}, sockopt_so_reuseport{}, sockopt_so_onesbcast{},
        sockopt_so_usecrypto{}, sockopt_so_usesignature{}, sockopt_so_nbio{},
        sockopt_ip_ttlchk{}, sockopt_ip_maxttl{}, sockopt_tcp_mss_to_advertise{};
    int SetSocketOptions(int, int, const void*, u32);
    int GetSocketOptions(int, int, void*, u32*);
};
struct UnixSocket {
    std::mutex m_mutex;
    int SetSocketOptions(int, int, const void*, u32);
    int GetSocketOptions(int, int, void*, u32*);
};
struct P2PSocket {
    int SetSocketOptions(int, int, const void*, u32);
    int GetSocketOptions(int, int, void*, u32*);
};
'''

HARNESS = r'''
int main() {
    using namespace Libraries::Net;
    using Libraries::Kernel::guest_errno;
    PosixSocket socket;
    CHECK(NameOf(OrbisNetSocketSoOption(0x1006)) == "ORBIS_NET_SO_RCVTIMEO_BSD");
    for (u32 unknown : {0u, 3u, 0x1004u, 0xdeadbeefu, 0xffffffffu}) {
        CHECK(NameOf(OrbisNetSocketSoOption(unknown)) == "unknown");
    }
    CHECK(NameOf(OrbisNetProtocol(0xdeadbeef)) == "unknown");
    // Non-timeout options retain their guest-to-native mapping.
    const s32 enabled = 1;
    CHECK(socket.SetSocketOptions(0xffff, ORBIS_NET_SO_KEEPALIVE, &enabled, 4) == 0);
    CHECK(last_option == SO_KEEPALIVE && last_level == SOL_SOCKET && last_size == 4);
    CHECK(socket.SetSocketOptions(ORBIS_NET_IPPROTO_TCP, ORBIS_NET_TCP_NODELAY, &enabled, 4) == 0);
    CHECK(last_option == TCP_NODELAY && last_level == IPPROTO_TCP);
    unsigned cases = 0;
    for (const int option : {0x1005, 0x1006, 0x1105, 0x1106}) {
        const bool bsd = option < 0x1100;
        const int expected_option = (option == 0x1005 || option == 0x1105) ? SO_SNDTIMEO : SO_RCVTIMEO;
        for (const s32 us : {0, 1, 999, 1000, 1001, 999999, 1000000, 1234567, 2000000000}) {
            SocketTimeoutValue timeval_value{us / 1000000, us % 1000000};
            // The input is deliberately unaligned and has poisoned trailing bytes.
            std::array<unsigned char, 25> input;
            input.fill(0xaa);
            std::memcpy(input.data()+1, bsd ? (const void*)&timeval_value : &us, bsd ? 16 : 4);
            CHECK(socket.SetSocketOptions(0xffff, option, input.data()+1, bsd ? 16 : 4) == 0);
            CHECK(last_option == expected_option && last_level == SOL_SOCKET);
#if TEST_POSIX
            timeval actual{};
            CHECK(last_size == 16);
            std::memcpy(&actual, last_value.data(), sizeof(actual));
            CHECK(actual.tv_sec == timeval_value.tv_sec && actual.tv_usec == timeval_value.tv_usec);
#else
            u32 actual{};
            CHECK(last_size == 4);
            std::memcpy(&actual, last_value.data(), sizeof(actual));
            CHECK(actual == (std::uint64_t(us)+999)/1000);
#endif
            // Extra bytes are ignored, never confused with another ABI.
            CHECK(socket.SetSocketOptions(0xffff, option, input.data()+1, 24) == 0);
            ++cases;
        }
        for (u32 length = 0; length <= 24; ++length) {
            std::array<unsigned char, 32> output;
            output.fill(0xa5);
            u32 copied = length;
            CHECK(socket.GetSocketOptions(0xffff, option, output.data()+1, &copied) == 0);
            CHECK(last_option == expected_option && last_level == SOL_SOCKET);
            CHECK(copied == std::min(length, bsd ? 16u : 4u));
            const SocketTimeoutValue tv{2, 345000};
            const s32 us = 2345000;
            CHECK(std::memcmp(output.data()+1, bsd ? (const void*)&tv : &us, copied) == 0);
            CHECK(output[0] == 0xa5);
            for (u32 index = copied+1; index < output.size(); ++index) CHECK(output[index] == 0xa5);
            ++cases;
        }
        int before = call_count;
        std::array<unsigned char, 16> zero{};
        CHECK(socket.SetSocketOptions(0xffff, option, zero.data(), bsd ? 15 : 3) == -1);
        CHECK(guest_errno == ORBIS_NET_EINVAL && call_count == before);
        CHECK(socket.SetSocketOptions(0xffff, option, nullptr, bsd ? 16 : 4) == -1);
        CHECK(guest_errno == ORBIS_NET_EFAULT && call_count == before);
        CHECK(socket.GetSocketOptions(0xffff, option, zero.data(), nullptr) == -1);
        CHECK(guest_errno == ORBIS_NET_EFAULT && call_count == before);
        u32 length = 16;
        CHECK(socket.GetSocketOptions(0xffff, option, nullptr, &length) == 0 && length == 0);
        host_error = ORBIS_NET_EBADF;
        CHECK(socket.SetSocketOptions(0xffff, option, zero.data(), bsd ? 16 : 4) == -1);
        CHECK(guest_errno == ORBIS_NET_EBADF);
        length = 16;
        CHECK(socket.GetSocketOptions(0xffff, option, zero.data(), &length) == -1);
        CHECK(guest_errno == ORBIS_NET_EBADF && length == 16);
        host_error = 0;
    }
    for (const SocketTimeoutValue invalid : {SocketTimeoutValue{-1,0}, {0,-1}, {0,1000000}}) {
        const int before = call_count;
        CHECK(socket.SetSocketOptions(0xffff, 0x1006, &invalid, 16) == -1);
        CHECK(guest_errno == ORBIS_NET_EDOM && call_count == before);
    }
    const s32 negative = -1000000;
    CHECK(socket.SetSocketOptions(0xffff, 0x1106, &negative, 4) == -1);
    CHECK(guest_errno == ORBIS_NET_EDOM);
    const SocketTimeoutValue high_seconds{std::int64_t(1) << 32, 123};
#if TEST_POSIX
    CHECK(socket.SetSocketOptions(0xffff, 0x1006, &high_seconds, 16) == 0);
    timeval actual{};
    std::memcpy(&actual, last_value.data(), 16);
    CHECK(actual.tv_sec == high_seconds.tv_sec && actual.tv_usec == 123);
#else
    CHECK(socket.SetSocketOptions(0xffff, 0x1006, &high_seconds, 16) == -1);
    CHECK(guest_errno == ORBIS_NET_EDOM);
#endif
    // A large BSD timeout cannot wrap to a negative SceNet integer on read.
    native_read_value = {5000, 0}; native_read_milliseconds = 5000000;
    s32 result = 123; u32 length = 4;
    CHECK(socket.GetSocketOptions(0xffff, 0x1106, &result, &length) == -1);
    CHECK(guest_errno == ORBIS_NET_EOVERFLOW && result == 123 && length == 4);
    // Unknown enums, including known-but-unsupported levels, are guest errors.
    for (const int level : {0xffff, 0, 6, 41, 123, -1}) {
        const int before = call_count;
        CHECK(socket.SetSocketOptions(level, 0x5a5a, &enabled, 4) == -1);
        CHECK(guest_errno == ORBIS_NET_ENOPROTOOPT && call_count == before);
        CHECK(socket.GetSocketOptions(level, 0x5a5a, &result, &length) == -1);
        CHECK(guest_errno == ORBIS_NET_ENOPROTOOPT && call_count == before);
    }
    // Unimplemented backends must neither reuse stale errno nor claim success.
    UnixSocket unix_socket;
    P2PSocket p2p_socket;
    const auto check_unsupported = [&](auto& backend) {
        guest_errno = ORBIS_NET_EACCES;
        if (backend.SetSocketOptions(0xffff, 0x5a5a, &enabled, 4) != -1 ||
            guest_errno != ORBIS_NET_ENOPROTOOPT) return false;
        guest_errno = ORBIS_NET_EACCES;
        result = 123; length = 4;
        return backend.GetSocketOptions(0xffff, 0x5a5a, &result, &length) == -1 &&
               guest_errno == ORBIS_NET_ENOPROTOOPT && result == 123 && length == 4;
    };
    CHECK(check_unsupported(unix_socket));
    CHECK(check_unsupported(p2p_socket));
    // Narrow host time_t and DWORD conversion limits are checked before narrowing.
    struct NarrowTimeval { std::int32_t tv_sec, tv_usec; } narrow{};
    CHECK(ToNativeSocketTimeval(high_seconds, narrow) == ORBIS_NET_EDOM);
    u32 milliseconds{};
    CHECK(ToSocketTimeoutMilliseconds({4294967, 295000}, milliseconds) == 0);
    CHECK(milliseconds == 0xffffffffu);
    CHECK(ToSocketTimeoutMilliseconds({4294967, 295001}, milliseconds) == ORBIS_NET_EDOM);
    std::printf("socket options host=%s roundtrip/bounds cases=%u PASS\n", TEST_POSIX ? "POSIX" : "Winsock", cases);
}
'''


def production_harness():
    net = (NETWORK / "net.h").read_text(encoding="utf-8")
    enums = net[net.index("enum OrbisNetFamily"):net.index("enum OrbisNetEpollFlag")]
    source = (NETWORK / "posix_sockets.cpp").read_text(encoding="utf-8")
    levels = source[source.index("static int ConvertLevels"):source.index("static void convertOrbisNetSockaddr")]
    methods = source[source.index("#define CASE_SETSOCKOPT("):source.index("int PosixSocket::GetPeerName")]

    names = sorted(set(re.findall(r"\b(?:SO|IP|TCP)_[A-Z_]+\b", methods)))
    constants = "\n".join(f"constexpr int {name} = {100+index};" for index, name in enumerate(names))
    backends = []
    for filename, backend in (("unix_sockets.cpp", "UnixSocket"), ("p2p_sockets.cpp", "P2PSocket")):
        text = (NETWORK / filename).read_text(encoding="utf-8")
        for method in ("SetSocketOptions", "GetSocketOptions"):
            start = text.index(f"int {backend}::{method}(")
            backends.append(text[start:text.index("\n}", start)+2])
    return (PREAMBLE + constants + "\nnamespace Libraries::Net {\n" + enums + CLASS +
            levels + methods + "\n".join(backends) + "\n}\n" + HARNESS)


class SocketOptionsExecutionTests(unittest.TestCase):
    def test_production_dispatch_and_abi_for_both_host_layouts(self):
        command, environment, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix="lsx4-socket-options-") as temporary:
            directory = pathlib.Path(temporary)
            cpp = directory / "socket_options.cpp"
            cpp.write_text(production_harness(), encoding="utf-8")
            for posix in (1, 0):
                with self.subTest(posix=posix):
                    exe = directory / (f"socket_options_{posix}" + (".exe" if os.name == "nt" else ""))
                    args = command + [str(cpp)]
                    args += ([f"/I{NETWORK}", f"/DTEST_POSIX={posix}", f"/Fe:{exe}"] if msvc else
                             ["-I", str(NETWORK), f"-DTEST_POSIX={posix}", "-o", str(exe)])
                    result = subprocess.run(args, cwd=directory, env=environment, text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    result = subprocess.run([str(exe)], text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn("PASS", result.stdout)
                    print(result.stdout.strip())


if __name__ == "__main__":
    unittest.main()

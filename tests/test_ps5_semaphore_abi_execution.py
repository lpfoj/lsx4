"""Execute PS5 semaphore publication/signal code with a bounded memory double.

ABI evidence: SharpEmu Unity fixes #1043, GPL-2.0-or-later,
https://github.com/sharpemu/sharpemu/commit/2df6f5b0a0fac5d9c718680fa0d3c963e913115b
"""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5SemaphoreAbi(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_guest_handle_width_and_zero_signal(self):
        text = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        state = execution.block(text, "struct GuestSemaphore {") + ";"
        find = execution.block(text, "std::shared_ptr<GuestSemaphore> FindGuestSemaphore(")
        operation = execution.block(text, "bool TryGuestSemaphoreOperation(")
        probe = (ROOT / "src/executor/ps5_desktop/wait_probe.inl").read_text(encoding="utf-8")
        self.execute(r'''
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <string_view>
#include <unordered_map>
namespace Lsx4::Translation {
 struct HleBridgeRequest { std::array<uint64_t,6> integer_arguments{}; };
}
''' + state + r'''
struct Runtime {
 std::mutex mutex;
 std::unordered_map<uint32_t,std::shared_ptr<GuestSemaphore>> guest_semaphores;
 uint32_t next_semaphore_handle=1;
 std::atomic<bool> shutdown_requested{};
} g_runtime;
std::array<unsigned char,32> guest_memory;
size_t writable_bytes=32;
uint64_t OrbisError(uint32_t error) { return error; }
bool TryWriteGuestBytes(uint64_t address,const void* source,size_t bytes) {
 if(address<0x1000 || address-0x1000>writable_bytes ||
    bytes>writable_bytes-(address-0x1000)) return false;
 std::memcpy(guest_memory.data()+(address-0x1000),source,bytes);return true;
}
bool TryReadGuestBytes(uint64_t address,void* destination,size_t bytes) {
 if(address<0x1000 || address-0x1000>guest_memory.size() ||
    bytes>guest_memory.size()-(address-0x1000)) return false;
 std::memcpy(destination,guest_memory.data()+(address-0x1000),bytes);return true;
}
int CompletePs5GuestExecution(uint64_t) { return 0; }
''' + find + '\n' + probe + '\n' + operation + r'''
int main() {
 using Lsx4::Translation::HleBridgeRequest;
 uint64_t result=99;
 HleBridgeRequest create{{0x1000,0x2000,0,1,3,0}};
 guest_memory.fill(0xa5);
 assert(TryGuestSemaphoreOperation("188x57JYp0g",create,result) && result==0);
 uint64_t handle=0;
 std::memcpy(&handle,guest_memory.data(),sizeof(handle));
 assert(handle==1); // Upper 32 bits must not retain dirty guest bytes.
 for(size_t i=8;i<guest_memory.size();++i) assert(guest_memory[i]==0xa5);
 HleBridgeRequest signal{{handle,0}};
 assert(TryGuestSemaphoreOperation("4czppHBiriw",signal,result) && result==0);
 auto semaphore=FindGuestSemaphore(1); assert(semaphore->count==1);
 signal.integer_arguments[1]=2;
 assert(TryGuestSemaphoreOperation("4czppHBiriw",signal,result) && result==0);
 assert(semaphore->count==3);
 signal.integer_arguments[1]=0; // zero at capacity is still valid
 assert(TryGuestSemaphoreOperation("4czppHBiriw",signal,result) && result==0);
 assert(semaphore->count==3);
 signal.integer_arguments[1]=1;
 assert(TryGuestSemaphoreOperation("4czppHBiriw",signal,result) && result==0x80020003u);
 signal.integer_arguments[1]=0xffffffffu;
 assert(TryGuestSemaphoreOperation("4czppHBiriw",signal,result) && result==0x80020003u);
 signal.integer_arguments[1]=0x7fffffffu;
 assert(TryGuestSemaphoreOperation("4czppHBiriw",signal,result) && result==0x80020003u);
 assert(semaphore->count==3);
 signal.integer_arguments[0]=99; signal.integer_arguments[1]=0;
 assert(TryGuestSemaphoreOperation("4czppHBiriw",signal,result) && result==0x80020002u);
 // Existing wait/poll consumption is unchanged; zero signal did not mint tokens.
 HleBridgeRequest wait{{handle,2,0}};
 assert(TryGuestSemaphoreOperation("Zxa0VhQVTsk",wait,result) && result==0);
 assert(semaphore->count==1);
 assert(TryGuestSemaphoreOperation("12wOHk8ywb0",wait,result) && result==0x80020010u);
 // A four-byte writable tail cannot hold the eight-byte guest handle.
 // Failed publication removes the internal object and leaves guest bytes intact.
 writable_bytes=4; guest_memory.fill(0xa5);
 auto size_before=g_runtime.guest_semaphores.size();
 assert(TryGuestSemaphoreOperation("188x57JYp0g",create,result) && result==0x80020101u);
 assert(g_runtime.guest_semaphores.size()==size_before);
 assert(!FindGuestSemaphore(2));
 for(auto byte:guest_memory) assert(byte==0xa5);
 // Exact eight-byte output boundary succeeds and does not write past the ABI slot.
 writable_bytes=8;
 assert(TryGuestSemaphoreOperation("188x57JYp0g",create,result) && result==0);
 std::memcpy(&handle,guest_memory.data(),sizeof(handle)); assert(handle==3);
 for(size_t i=8;i<guest_memory.size();++i) assert(guest_memory[i]==0xa5);
}
''')


if __name__ == "__main__":
    unittest.main()

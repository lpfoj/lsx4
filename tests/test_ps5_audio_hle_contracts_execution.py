"""Execute PS5 AudioOut HLE branches with bounded guest-memory/port doubles.

ABI evidence: SharpEmu AudioOutExports.cs (GPL-2.0-or-later),
https://github.com/sharpemu/sharpemu/blob/main/src/SharpEmu.Libs/Audio/AudioOutExports.cs
No upstream implementation is copied; these tests execute LSX4's own dispatch.
"""
from pathlib import Path
import unittest

from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/executor/ps5_desktop/runtime_api.cpp"


class Ps5AudioHleContracts(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_close_lifetime_and_selected_volume_spans(self):
        text = SOURCE.read_text(encoding="utf-8")
        close = execution.block(text, 'if (symbol == "s1--uE9mBFw")')
        volume = execution.block(text, 'if (symbol == "b+uAV89IlxE")')
        self.execute(r'''
#define __ANDROID__ 1
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <limits>
#include <memory>
#include <mutex>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>
struct Mutex {
 bool held{};
 void lock() { assert(!held); held=true; }
 void unlock() { assert(held); held=false; }
};
struct Lease { bool closing{}; };
struct GuestAudioOutPort { float volume=1.f; std::shared_ptr<Lease> lease; };
struct Runtime {
 Mutex mutex;
 std::unordered_map<int32_t,GuestAudioOutPort> guest_audio_out_ports;
} g_runtime;
struct Request { std::array<uint64_t,6> integer_arguments{}; };
uint64_t OrbisError(uint32_t error) { return error; }
uint64_t guest_base=0x1000, guest_bytes=32;
std::array<int32_t,8> guest_values{};
std::vector<uint64_t> reads;
bool TryReadGuestBytes(uint64_t address, void* destination, size_t bytes) {
 reads.push_back(address);
 assert(bytes==4);
 if(address<guest_base || address-guest_base>guest_bytes ||
    bytes>guest_bytes-(address-guest_base)) return false;
 std::memcpy(destination, reinterpret_cast<const char*>(guest_values.data())+
             (address-guest_base), bytes);
 return true;
}
int close_count=0;
void CloseGuestAudioOut(GuestAudioOutPort& port) {
 assert(!g_runtime.mutex.held);
 assert(!g_runtime.guest_audio_out_ports.contains(1));
 assert(port.lease);
 port.lease->closing=true;
 port.lease.reset();
 ++close_count;
}
bool Dispatch(std::string_view symbol,const Request& request,uint64_t& result) {
''' + close + '\n' + volume + r'''
 return false;
}
int main() {
 uint64_t result=999;
 auto lease=std::make_shared<Lease>();
 g_runtime.guest_audio_out_ports.emplace(1,GuestAudioOutPort{1.f,lease});
 Request request{{1,1,guest_base}};
 guest_values[0]=16384; guest_bytes=4;
 assert(Dispatch("b+uAV89IlxE",request,result) && result==0);
 assert(g_runtime.guest_audio_out_ports.at(1).volume==0.5f);
 assert(reads.size()==1 && reads[0]==guest_base); // exact mono span
 reads.clear(); guest_bytes=8; guest_values[1]=32768; request.integer_arguments[1]=3;
 assert(Dispatch("b+uAV89IlxE",request,result) && result==0);
 assert(reads.size()==2 && reads[1]==guest_base+4);
 assert(g_runtime.guest_audio_out_ports.at(1).volume==1.f);
 // Failure of a later selected channel is transactional.
 guest_values[0]=0; guest_bytes=4; reads.clear();
 assert(Dispatch("b+uAV89IlxE",request,result) && result==0x80020101u);
 assert(g_runtime.guest_audio_out_ports.at(1).volume==1.f);
 // Sparse selection retains channel offset, not a packed-array interpretation.
 guest_bytes=32; guest_values[7]=8192; request.integer_arguments[1]=128;
 reads.clear();
 assert(Dispatch("b+uAV89IlxE",request,result) && result==0);
 assert(reads.size()==1 && reads[0]==guest_base+28);
 assert(g_runtime.guest_audio_out_ports.at(1).volume==0.25f);
 // No flags never dereferences the pointer. Arithmetic overflow fails closed.
 request.integer_arguments[1]=0; request.integer_arguments[2]=UINT64_MAX;
 reads.clear();
 assert(Dispatch("b+uAV89IlxE",request,result) && result==0 && reads.empty());
 request.integer_arguments[1]=128;
 assert(Dispatch("b+uAV89IlxE",request,result) && result==0x80020101u && reads.empty());
 assert(g_runtime.guest_audio_out_ports.at(1).volume==0.25f);
 request.integer_arguments[0]=42; request.integer_arguments[1]=0;
 assert(Dispatch("b+uAV89IlxE",request,result) && result==0x80020003u);
 // Exact handle removed first; outstanding lease remains alive and sees closing.
 auto inflight=g_runtime.guest_audio_out_ports.at(1);
 request.integer_arguments[0]=1;
 assert(Dispatch("s1--uE9mBFw",request,result) && result==0);
 assert(close_count==1 && g_runtime.guest_audio_out_ports.empty());
 assert(inflight.lease && inflight.lease->closing && lease->closing);
 assert(Dispatch("s1--uE9mBFw",request,result) && result==0x80020003u);
 assert(close_count==1);
 request.integer_arguments[0]=42;
 assert(Dispatch("s1--uE9mBFw",request,result) && result==0x80020003u);
 assert(close_count==1);
}
''')

    def test_scheduler_close_retains_existing_drain_contract(self):
        text = (ROOT / "src/executor/ps5_desktop/ps5_audio_scheduler.cpp").read_text()
        close = execution.block(text, "void ClosePort(")
        self.assertLess(close.index("port->closing = true"), close.index("return port->IsIdle()"))
        self.assertLess(close.index("return port->IsIdle()"), close.index("port->backend.reset()"))
        queue = execution.block(text, "[[nodiscard]] bool QueueBuffer(")
        self.assertLess(queue.index("if (port->closing || !port->backend)"), queue.index("if (!read_guest("))


if __name__ == "__main__":
    unittest.main()

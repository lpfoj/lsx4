"""Production UserService delivery: failed writes do not consume the event."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5UserEventPublication(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_number_and_accessibility_outputs_validate_user_and_write_int32(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        branch = execution.block(runtime, 'if (symbol == "bwFjS+bX9mA" ||')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <string_view>
struct Request { std::array<uint64_t,6> integer_arguments{}; };
uint64_t OrbisError(uint32_t e) { return uint64_t(int64_t(int32_t(e))); }
std::array<uint8_t,12> guest;unsigned writes=0;
bool TryWriteGuestValue(uint64_t addr,int32_t value) {
 ++writes;if(addr!=0x1000)return false;
 std::memcpy(guest.data()+4,&value,4);return true;
}
bool Dispatch(std::string_view symbol,const Request& request,uint64_t& result) {
''' + branch + r'''
 return false;
}
int main() {
 std::array<std::string_view,8> nids{"bwFjS+bX9mA","qbwy0Ub8b3M","qWYHOFwqCxY",
  "-3Y5GO+-i78","rnEhHqG-4xo","ZKJtxdgvzwg","hD-H81EN9Vg","O6IW1-Dwm-w"};
 for(size_t i=0;i<nids.size();++i) {
  Request r;uint64_t result=99;r.integer_arguments[0]=0x10000000;
  r.integer_arguments[1]=0x1000;guest.fill(0xa5);
  assert(Dispatch(nids[i],r,result)&&result==0);
  int32_t output;std::memcpy(&output,guest.data()+4,4);assert(output==(i<4?1:0));
  for(size_t j=0;j<guest.size();++j)if(j<4||j>=8)assert(guest[j]==0xa5);
  for(auto user:{0,1000,-1,0x10000001}) {
   r.integer_arguments[0]=uint64_t(int64_t(user));auto before=writes;
   assert(Dispatch(nids[i],r,result)&&result==OrbisError(0x80960009)&&writes==before);
  }
  r.integer_arguments[1]=0;auto before=writes;
  assert(Dispatch(nids[i],r,result)&&result==OrbisError(0x80960005)&&writes==before);
  r.integer_arguments[0]=0x10000000;r.integer_arguments[1]=0xdead;
  assert(Dispatch(nids[i],r,result)&&result==OrbisError(0x80020101));
 }
}
''')

    def test_failure_retry_single_consumer_and_initialize_serialization(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        initialize = execution.block(runtime, 'if (symbol == "j3YMu1MVNNo")')
        event = execution.block(runtime, 'if (symbol == "yH17Q6NWtVg")')
        self.execute(r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <string_view>
#include <thread>
#include <vector>
struct Runtime {
 std::mutex guest_login_event_mutex;
 std::atomic<bool> guest_login_event_delivered{false};
} g_runtime;
struct Request { std::array<uint64_t,6> integer_arguments{}; };
uint64_t OrbisError(uint32_t e) { return uint64_t(int64_t(int32_t(e))); }
std::array<uint8_t,24> guest;
std::atomic<unsigned> writes{0};
std::atomic<bool> hold{false},entered{false},release_writer{false};
bool TryWriteGuestBytes(uint64_t addr,const void* data,size_t size) {
 ++writes;assert(size==8);
 if(addr!=0x1000)return false;
 if(hold.load()) {
  entered=true;while(!release_writer.load())std::this_thread::yield();
 }
 std::memcpy(guest.data()+8,data,size);return true;
}
bool Dispatch(std::string_view symbol,const Request& request,uint64_t& result) {
''' + initialize + event + r'''
 return false;
}
int main() {
 Request r;uint64_t result=99;
 guest.fill(0xa5);
 assert(Dispatch("yH17Q6NWtVg",r,result)&&result==OrbisError(0x80960005)&&writes==0);
 r.integer_arguments[0]=0xdead;
 assert(Dispatch("yH17Q6NWtVg",r,result)&&result==OrbisError(0x80020101));
 assert(!g_runtime.guest_login_event_delivered);
 r.integer_arguments[0]=0x1000;
 std::atomic<unsigned> successes{0},empty{0};std::vector<std::thread> workers;
 for(int i=0;i<16;++i)workers.emplace_back([&]{
  uint64_t value;assert(Dispatch("yH17Q6NWtVg",r,value));
  if(value==0)++successes;else {assert(value==OrbisError(0x80960007));++empty;}
 });
 for(auto& t:workers)t.join();
 assert(successes==1&&empty==15&&writes==2);
 int32_t type,user;
 std::memcpy(&type,guest.data()+8,4);std::memcpy(&user,guest.data()+12,4);
 assert(type==0&&user==0x10000000);
 for(size_t i=0;i<guest.size();++i)if(i<8||i>=16)assert(guest[i]==0xa5);
 assert(Dispatch("j3YMu1MVNNo",r,result)&&result==0);
 // Initialization must not reset the queue in the middle of publication.
 hold=true;
 std::thread writer([&]{uint64_t v;assert(Dispatch("yH17Q6NWtVg",r,v)&&v==0);});
 while(!entered.load())std::this_thread::yield();
 std::atomic<bool> resetting{false},reset_done{false};
 std::thread reset([&]{resetting=true;uint64_t v;
  assert(Dispatch("j3YMu1MVNNo",r,v)&&v==0);reset_done=true;});
 while(!resetting.load())std::this_thread::yield();
 assert(!reset_done.load());release_writer=true;
 writer.join();reset.join();hold=false;
 assert(!g_runtime.guest_login_event_delivered);
 assert(Dispatch("yH17Q6NWtVg",r,result)&&result==0);
 assert(g_runtime.guest_login_event_delivered);
}
''')


if __name__ == "__main__":
    unittest.main()

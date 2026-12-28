"""Execute the production PS5 pad output branch with a bounded guest buffer."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5PadExtendedInfo(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_output_extent_handle_null_and_unmapped_output(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        branch = execution.block(runtime, 'if (symbol == "AcslpN1jHR8")')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <string_view>
struct Request { std::array<uint64_t,6> integer_arguments{}; };
constexpr uint32_t MemoryFault=0x80020101;
uint64_t OrbisError(uint32_t error) { return uint64_t(int64_t(int32_t(error))); }
std::array<uint8_t,44> guest;
unsigned writes=0;
bool writable=true;
bool TryWriteGuestBytes(uint64_t address,const void* data,size_t size) {
 ++writes;
 if(!writable||address!=0x1000||size>20)return false;
 std::memcpy(guest.data()+8,data,size);return true;
}
bool Dispatch(std::string_view symbol,const Request& request,uint64_t& result) {
''' + branch + r'''
 return false;
}
int main() {
 Request request;uint64_t result=99;
 request.integer_arguments[0]=1;request.integer_arguments[1]=0x1000;
 guest.fill(0xa5);
 assert(Dispatch("AcslpN1jHR8",request,result)&&result==0&&writes==1);
 for(size_t i=0;i<guest.size();++i)
  assert(guest[i]==(i>=8&&i<28?0:0xa5));
 for(auto handle:{0,2,-1}) {
  request.integer_arguments[0]=uint64_t(int64_t(handle));
  assert(Dispatch("AcslpN1jHR8",request,result));
  assert(result==OrbisError(0x80920003)&&writes==1);
 }
 request.integer_arguments[0]=1;request.integer_arguments[1]=0;
 assert(Dispatch("AcslpN1jHR8",request,result));
 assert(result==OrbisError(0x80920001)&&writes==1);
 request.integer_arguments[1]=0x1000;writable=false;
 assert(Dispatch("AcslpN1jHR8",request,result));
 assert(result==OrbisError(MemoryFault)&&writes==2);
}
''')

    def test_read_capacity_state_abi_and_sample_layout(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        branch = execution.block(runtime, 'if (symbol == "YndgXqQVV7c" ||')
        self.execute(r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <string_view>
struct Request { std::array<uint64_t,6> integer_arguments{}; };
constexpr uint32_t MemoryFault=0x80020101;
uint64_t OrbisError(uint32_t e) { return uint64_t(int64_t(int32_t(e))); }
std::atomic<uint32_t> g_ps5_pad_buttons{0x1234};
std::array<std::atomic<uint8_t>,6> g_ps5_pad_axes{1,2,3,4,5,6};
std::atomic<uint64_t> g_ps5_pad_timestamp{0xabcdef};
std::array<uint8_t,256> guest;
unsigned writes=0;bool writable=true;
bool TryWriteGuestBytes(uint64_t address,const void* source,size_t size) {
 ++writes;
 if(!writable||address!=0x1000||size!=120)return false;
 std::memcpy(guest.data()+8,source,size);return true;
}
bool Dispatch(std::string_view symbol,const Request& request,uint64_t& result) {
''' + branch + r'''
 return false;
}
int main() {
 Request r;uint64_t result{};
 r.integer_arguments[0]=1;r.integer_arguments[1]=0x1000;
 for(auto symbol:{"q1cHNfGycLI","QjwkT2Ycmew"}) {
  for(int n:{0,-1,65,INT32_MAX,INT32_MIN}) {
   r.integer_arguments[2]=uint64_t(int64_t(n));
   unsigned before=writes;
   assert(Dispatch(symbol,r,result)&&result==OrbisError(0x80920001)&&writes==before);
  }
  for(int n:{1,2,64}) {
   r.integer_arguments[2]=n;guest.fill(0xa5);
   assert(Dispatch(symbol,r,result)&&result==1);
   for(size_t i=0;i<guest.size();++i)if(i<8||i>=128)assert(guest[i]==0xa5);
   uint32_t buttons;uint64_t stamp;float orientation;
   std::memcpy(&buttons,guest.data()+8,4);assert(buttons==0x1234);
   for(size_t i=0;i<6;++i)assert(guest[8+4+i]==i+1);
   std::memcpy(&orientation,guest.data()+8+0x18,4);assert(orientation==1.f);
   assert(guest[8+0x4c]==1&&guest[8+0x68]==1);
   std::memcpy(&stamp,guest.data()+8+0x50,8);assert(stamp==0xabcdef);
  }
 }
 for(auto symbol:{"YndgXqQVV7c","5Wf4q349s+Q"}) {
  for(uint64_t unused:{0ull,65ull,UINT64_MAX}) {
   r.integer_arguments[2]=unused;
   assert(Dispatch(symbol,r,result)&&result==0);
  }
 }
 for(auto symbol:{"YndgXqQVV7c","5Wf4q349s+Q","q1cHNfGycLI","QjwkT2Ycmew"}) {
  r.integer_arguments[2]=1;
  for(int handle:{0,2,-1}) {
   r.integer_arguments[0]=uint64_t(int64_t(handle));unsigned before=writes;
   assert(Dispatch(symbol,r,result)&&result==OrbisError(0x80920003)&&writes==before);
  }
  r.integer_arguments[0]=1;r.integer_arguments[1]=0;unsigned before=writes;
  assert(Dispatch(symbol,r,result)&&result==OrbisError(0x80920001)&&writes==before);
  r.integer_arguments[1]=0x1000;writable=false;
  assert(Dispatch(symbol,r,result)&&result==OrbisError(MemoryFault));writable=true;
 }
}
''')


if __name__ == "__main__":
    unittest.main()

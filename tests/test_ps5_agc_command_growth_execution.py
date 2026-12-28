"""Execute AGC reservation against the guest's three-argument grow callback ABI."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class AgcCommandGrowth(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_growth_return_state_and_failure_boundaries(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        function = execution.block(source, 'bool TryAllocateAgcCommandDwords(')
        self.execute(r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <limits>
constexpr uint64_t AgcCommandBufferCursorUpOffset=0x10;
constexpr uint64_t AgcCommandBufferCursorDownOffset=0x18;
constexpr uint64_t AgcCommandBufferReservedDwOffset=0x30;
constexpr int LSX4_PS5_EXECUTE_OK=0;
struct Lsx4Ps5GuestEntry { uint64_t address{},arguments[6]{},fs_base{};uint32_t argument_count{}; };
struct Lsx4Ps5GuestResult { int status{};uint64_t value{}; };
struct Runtime {std::atomic<bool> shutdown_requested{false};} g_runtime;
uint64_t g_current_guest_fs_base=0xbeef;
std::array<unsigned char,64> memory;
unsigned reads{},writes{},callbacks{};int callback_mode{};
bool readable=true,writable=true;uint64_t callback_return=1;uint32_t requested{};
template<class T> void Set(unsigned off,T value){std::memcpy(memory.data()+off,&value,sizeof(value));}
template<class T> T Get(unsigned off){T v{};std::memcpy(&v,memory.data()+off,sizeof(v));return v;}
template<class T> bool TryReadGuestValue(uint64_t at,T& value){
 ++reads;if(!readable||at<0x1000||at-0x1000>memory.size()-sizeof(T))return false;
 value=Get<T>(unsigned(at-0x1000));return true;
}
template<class T> bool TryWriteGuestValue(uint64_t at,T value){
 ++writes;if(!writable||at<0x1000||at-0x1000>memory.size()-sizeof(T))return false;
 Set(unsigned(at-0x1000),value);return true;
}
int executor_lsx4_ps5_runtime_execute(const Lsx4Ps5GuestEntry* e,Lsx4Ps5GuestResult* r){
 ++callbacks;assert(e->address==0x9000&&e->argument_count==3&&e->fs_base==0xbeef);
 assert(e->arguments[0]==0x1000&&e->arguments[1]==requested+Get<uint32_t>(0x30)&&e->arguments[2]==0x7777);
 assert(writes==0); // Guest growth precedes committing an allocation.
 r->value=callback_return;
 if(callback_mode==1)return -1;
 if(callback_mode==2){r->status=-1;return 0;}
 if(callback_mode==3)return 0; // success without added space must fail closed
 if(callback_mode==4){readable=false;return 0;}
 Set<uint64_t>(0x10,0x5000);Set<uint64_t>(0x18,0x6000);
 if(callback_mode==5)Set<uint64_t>(0x18,0x4ffc); // broken bounds after callback
 if(callback_mode==6)Set<uint32_t>(0x30,0x400); // changed reservation consumes all
 return 0;
}
void Reset(){
 memory.fill(0xa5);Set<uint64_t>(0x10,0x2000);Set<uint64_t>(0x18,0x2080);
 Set<uint64_t>(0x20,0x9000);Set<uint64_t>(0x28,0x7777);Set<uint32_t>(0x30,4);
 reads=writes=callbacks=0;callback_mode=0;readable=writable=true;callback_return=1;
 g_runtime.shutdown_requested=false;requested=32;
}
''' + function + r'''
int main(){
 uint64_t out{};
 // Enough space: original allocation path, no guest callback or extra writes.
 Reset();assert(TryAllocateAgcCommandDwords(0x1000,28,out)&&out==0x2000);
 assert(Get<uint64_t>(0x10)==0x2070&&callbacks==0&&writes==1);
 // Full buffer: callback receives requested + reserved DWORDS, not byte count.
 Reset();assert(TryAllocateAgcCommandDwords(0x1000,32,out)&&out==0x5000);
 assert(callbacks==1&&Get<uint64_t>(0x10)==0x5080&&writes==1);
 // All failure cases leave no synthetic pointer or allocator cursor commit.
 for(int mode:{1,2,3,4,5,6}){
  Reset();callback_mode=mode;out=99;assert(!TryAllocateAgcCommandDwords(0x1000,32,out));
  assert(out==0&&callbacks==1&&writes==0);
 }
 for(uint64_t ret:{0ull,0x100ull}){
  Reset();callback_return=ret;assert(!TryAllocateAgcCommandDwords(0x1000,32,out));
  assert(!out&&callbacks==1&&writes==0); // SysV bool lives in AL only.
 }
 Reset();callback_return=0x101;assert(TryAllocateAgcCommandDwords(0x1000,32,out)&&out==0x5000);
 Reset();Set<uint64_t>(0x20,0);assert(!TryAllocateAgcCommandDwords(0x1000,32,out)&&!out&&!callbacks&&!writes);
 Reset();requested=UINT32_MAX;assert(!TryAllocateAgcCommandDwords(0x1000,requested,out)&&!out&&!callbacks&&!writes);
 Reset();Set<uint64_t>(0x18,0x1ffc);assert(!TryAllocateAgcCommandDwords(0x1000,32,out)&&!out&&!callbacks&&!writes);
 Reset();Set<uint64_t>(0x10,0);Set<uint64_t>(0x18,0);assert(TryAllocateAgcCommandDwords(0x1000,32,out)&&out==0x5000);
 Reset();g_runtime.shutdown_requested=true;assert(!TryAllocateAgcCommandDwords(0x1000,32,out)&&!out&&!callbacks&&!writes);
 Reset();readable=false;assert(!TryAllocateAgcCommandDwords(0x1000,32,out)&&!out&&!callbacks&&!writes);
 Reset();writable=false;assert(!TryAllocateAgcCommandDwords(0x1000,28,out)&&!out&&!callbacks);
 Reset();assert(!TryAllocateAgcCommandDwords(0x1000,0,out)&&!out&&!callbacks&&!writes);
 assert(!TryAllocateAgcCommandDwords(0,32,out)&&!out&&!callbacks&&!writes);
 assert(!TryAllocateAgcCommandDwords(UINT64_MAX-8,32,out)&&!out&&!callbacks&&!writes);
}
''')


if __name__ == '__main__':
    unittest.main()

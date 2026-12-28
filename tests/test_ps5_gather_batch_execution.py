"""Execute PS5 gather batching with the real mapping registry/copy lease."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5GatherBatch(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_lanes_permissions_generation_and_concurrent_unmap(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        policy = (ROOT/'src/executor/dynamic_translation/guest_mapping_policy.cpp').read_text()
        registry = execution.block(source, 'struct RegisteredMapping {') + ';\n'
        registry += execution.block(source, 'class GuestMappingRegistry {') + ';\n'
        batch = execution.block(source, 'bool TryLeasedGuestGather(')
        self.execute(r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <limits>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
namespace Lsx4::Translation {
''' + execution.block(policy, 'bool IsGuestAddressRange(') + '\n}\n' + registry + r'''
struct {std::mutex mutex;GuestMappingRegistry mappings;}g_runtime;
thread_local uint64_t cached_generation=0,cache_first=0,cache_size=0;
thread_local unsigned cache_protection=0;
bool lease_enabled=true;
bool GuestCopyLeaseEnabled(){return lease_enabled;}
bool HasFastCachedAccess(uint64_t a,uint64_t n,unsigned access){
 return cached_generation && cached_generation==g_runtime.mappings.Generation() &&
  (cache_protection&access)==access && a>=cache_first && n<=cache_size &&
  a-cache_first<=cache_size-n;
}
void cache(uint64_t a,size_t n,unsigned protection=1){
 cached_generation=g_runtime.mappings.Generation();cache_first=a;cache_size=n;cache_protection=protection;
}
''' + batch + r'''
int main(){
 alignas(64) std::array<uint64_t,32> memory{};
 auto base=reinterpret_cast<uint64_t>(memory.data());
 for(unsigned i=0;i<memory.size();++i)memory[i]=0xfedcba9876543200ull+i;
 g_runtime.mappings.Insert({base,sizeof(memory),3,"gather",true});cache(base,sizeof(memory));
 std::array<uint64_t,4> addresses{base+24,base+8,base+24,base+200};
 std::array<uint64_t,6> out{};out.fill(0xa5);
 assert(TryLeasedGuestGather(addresses.data(),4,8,out.data()+1));
 assert(out[0]==0xa5&&out[5]==0xa5&&out[1]==memory[3]&&out[2]==memory[1]&&
        out[3]==memory[3]&&out[4]==memory[25]);
 auto before=out;
 auto refuse=[&](const uint64_t* a,unsigned count,unsigned bytes,void* p){
  assert(!TryLeasedGuestGather(a,count,bytes,p)&&out==before);
 };
 refuse(nullptr,4,8,out.data());refuse(addresses.data(),4,8,nullptr);
 for(unsigned count:{0u,1u,9u})refuse(addresses.data(),count,4,out.data());
 for(unsigned bytes:{0u,1u,2u,16u})refuse(addresses.data(),4,bytes,out.data());
 refuse(addresses.data(),5,8,out.data());
 lease_enabled=false;refuse(addresses.data(),4,8,out.data());lease_enabled=true;
 cache(base,sizeof(memory),2);refuse(addresses.data(),4,8,out.data());
 cache(base,sizeof(memory));auto bad=addresses;
 bad[2]=UINT64_MAX-2;refuse(bad.data(),4,8,out.data());
 bad[2]=16;refuse(bad.data(),4,8,out.data());
 bad[2]=base+65536;refuse(bad.data(),4,8,out.data());
 bad[2]=base+sizeof(memory)-4;refuse(bad.data(),4,8,out.data());
 assert(g_runtime.mappings.EraseExact(base,sizeof(memory),true)==1);
 refuse(addresses.data(),4,8,out.data()); // Stale generation, no reads.
 g_runtime.mappings.Insert({base,sizeof(memory),3,"replacement",true});
 refuse(addresses.data(),4,8,out.data()); // Same VA is not same ownership.
 cache(base,sizeof(memory));assert(TryLeasedGuestGather(addresses.data(),4,8,out.data()+1));
 // A real registry mutation drains all active batches before poisoning/unmap.
 constexpr uint64_t poison=0xdeadbeefdeadbeefull;
 std::atomic<bool> start=false,done=false;std::atomic<unsigned> copied=0;
 std::thread remapper([&]{while(!start.load())std::this_thread::yield();
  for(unsigned i=1;i<4000;++i){std::lock_guard lock(g_runtime.mutex);
   assert(g_runtime.mappings.EraseExact(base,sizeof(memory),true)==1);
   memory.fill(poison);memory.fill(i);
   g_runtime.mappings.Insert({base,sizeof(memory),3,"replacement",true});
  }done=true;
 });
 auto reader=[&]{while(!start.load())std::this_thread::yield();
  for(unsigned i=0;i<1000||!done.load();++i){
   {std::lock_guard lock(g_runtime.mutex);cache(base,sizeof(memory));}
   std::array<uint64_t,4> values{};
   if(TryLeasedGuestGather(addresses.data(),4,8,values.data())){
    assert(values[0]!=poison&&values[0]==values[1]&&values[0]==values[2]&&values[0]==values[3]);++copied;
   }
  }
 };
 memory.fill(7);std::thread first(reader),second(reader);start=true;
 remapper.join();first.join();second.join();assert(copied>0);
}
''')

    def test_ps4_cannot_call_the_ps5_batch_bridge(self):
        core = (ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text()
        for token in ('extern "C" bool executor_lsx4_ps5_runtime_try_read_gather(',
                      'bool TryReadPs5GatherBytes('):
            at = core.index(token)
            self.assertGreater(core.rfind('#if defined(LSX4_PS5_DESKTOP_PATH)', 0, at),
                               core.rfind('#endif', 0, at))
        body = execution.block(core, 'bool TryReadPs5GatherBytes(')
        self.assertIn('#ifdef __ANDROID__', body)
        self.assertIn('return false;', body)


if __name__ == '__main__':
    unittest.main()

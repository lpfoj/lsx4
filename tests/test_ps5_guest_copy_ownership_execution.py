"""Execute PS5 copy/read-span paths against concurrent mapping invalidation."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5GuestCopyOwnership(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_cached_copy_and_span_lease_excludes_unmap_until_access_finishes(self):





        text = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        functions = '\n'.join(execution.block(text, sig) for sig in (
            'bool GuestCopyLeaseEnabled(', 'bool TryLeasedGuestCopy(',
            'bool CopyGuestBytes(', 'bool TryReadGuestBytes('))
        self.execute(r'''
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <limits>
#include <mutex>
#include <thread>
#define F_OK 0
std::atomic<bool> lease_disabled=false;
int access(const char*,int){return lease_disabled.load()?0:-1;}
thread_local bool owns_lock=false;
thread_local bool announced=false;
struct Mutex {std::mutex m;void lock(){assert(!owns_lock);m.lock();owns_lock=true;}
 void unlock(){assert(owns_lock);owns_lock=false;m.unlock();}};
std::atomic<unsigned> in_flight=0,leased_reads=0;
struct GuestMappingRegistry {
 static void BeginCopy(){assert(!announced&&!owns_lock);announced=true;in_flight.fetch_add(1);}
 static void EndCopy(){assert(announced);announced=false;in_flight.fetch_sub(1);}
};
struct Mappings {std::atomic<uint64_t> generation=1;bool readable=true;
 uint64_t Generation(){assert(owns_lock||announced);return generation.load();}
 void Advance(){assert(owns_lock);generation.fetch_add(1);while(in_flight.load()!=0)std::this_thread::yield();}};
struct {Mutex mutex;Mappings mappings;}g_runtime;
constexpr uint32_t LSX4_PS5_GUEST_READ=1;
constexpr uint64_t Poison=0xdeadbeefdeadbeefull;
alignas(16) volatile uint64_t memory=7;
uint64_t addr(){return reinterpret_cast<uint64_t>(&memory);}
std::atomic<unsigned> accesses=0,fast=0,slow=0;
thread_local uint64_t cached_generation=0;
thread_local bool cached_readable=false;
bool valid(uint64_t a,size_t n){assert(owns_lock);return g_runtime.mappings.readable&&a==addr()&&n==8;}
bool HasFastCachedAccess(uint64_t a,size_t n,uint32_t){
 assert(owns_lock||announced);++fast;if(announced)++leased_reads;
 return cached_generation==g_runtime.mappings.generation.load()&&cached_readable&&a==addr()&&n==8;}
bool CacheGuestAccessLocked(uint64_t a,size_t n,uint32_t){
 assert(owns_lock);++slow;if(!valid(a,n))return false;
 cached_generation=g_runtime.mappings.generation.load();cached_readable=true;return true;}
struct Span {uint64_t generation=0,address=0,byte_count=0;};
thread_local Span g_active_guest_read_span;
struct Snapshot {bool available=false;uint64_t value=99;
 bool ReadCaptured(uint64_t a,void* p,size_t n)const{
  if(!available||a!=addr()||n!=8)return false;std::memcpy(p,&value,8);return true;}};
thread_local Snapshot* g_active_submit_resource_snapshot=nullptr;
namespace Lsx4::Ps5Desktop {struct Ps5Accounting {enum Slot {GuestReadBytes,GuestWriteBytes};};
 inline void Ps5AccountBytes(Ps5Accounting::Slot,uint64_t){}}
void unmap(){std::lock_guard lock(g_runtime.mutex);g_runtime.mappings.readable=false;g_runtime.mappings.Advance();memory=Poison;}
void remap(uint64_t value){std::lock_guard lock(g_runtime.mutex);memory=value;g_runtime.mappings.readable=true;g_runtime.mappings.Advance();}
''' + functions + r'''
int main(){
 uint64_t output=0;cached_generation=1;cached_readable=true;g_active_guest_read_span={1,addr(),8};
 assert(CopyGuestBytes(addr(),&output,(const void*)&memory,8,1)&&output==7&&fast==1&&slow==0&&leased_reads==1);
 assert(TryReadGuestBytes(addr(),&output,8)&&output==7);
 unmap();
 assert(!CopyGuestBytes(addr(),&output,(const void*)&memory,8,1));
 assert(!TryReadGuestBytes(addr(),&output,8));
 // Host-owned capture is safe even after the guest range has disappeared.
 Snapshot snapshot{true};g_active_submit_resource_snapshot=&snapshot;
 assert(TryReadGuestBytes(addr(),&output,8)&&output==99);
 g_active_submit_resource_snapshot=nullptr;
 assert(TryReadGuestBytes(0,nullptr,0)&&!TryReadGuestBytes(addr(),nullptr,8));
 remap(7);
 // The A/B marker restores the fully locked route.
 lease_disabled=true;{const auto before=leased_reads.load();
  std::this_thread::sleep_for(std::chrono::milliseconds(2100));
  assert(CopyGuestBytes(addr(),&output,(const void*)&memory,8,1)&&output==7&&leased_reads==before);}
 lease_disabled=false;std::this_thread::sleep_for(std::chrono::milliseconds(2100));
 std::atomic<bool> begin=false,done=false;
 std::thread remapper([&]{while(!begin.load())std::this_thread::yield();
  for(unsigned i=1;i<20000;++i){if(i%3==0)unmap();else remap(i);}done=true;});
 auto copier=[&]{unsigned copies=0;while(!begin.load())std::this_thread::yield();
  while(!done.load()){uint64_t value=0;
   {std::lock_guard lock(g_runtime.mutex);
    if(g_runtime.mappings.readable){g_active_guest_read_span={g_runtime.mappings.generation.load(),addr(),8};
     if(cached_generation!=g_runtime.mappings.generation.load())(void)CacheGuestAccessLocked(addr(),8,1);}
    else g_active_guest_read_span={};}
   if(TryReadGuestBytes(addr(),&value,8)){assert(value!=Poison);++copies;}
   if(CopyGuestBytes(addr(),&value,(const void*)&memory,8,1)){assert(value!=Poison);++copies;}}
  assert(copies>0);};
 std::thread first(copier),second(copier);
 begin=true;remapper.join();first.join();second.join();
 assert(!owns_lock&&!announced&&in_flight==0&&slow>0&&leased_reads>2);
}
''')

    def test_locked_cache_helper_does_not_recursively_acquire_runtime_mutex(self):
        text = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        helper = execution.block(text, 'bool CacheGuestAccessLocked(')
        public = execution.block(text, 'bool CacheGuestAccess(')
        copy = execution.block(text, 'bool CopyGuestBytes(')
        self.assertNotIn('lock{g_runtime.mutex}', helper)
        self.assertIn('lock{g_runtime.mutex}', public)
        self.assertIn('CacheGuestAccessLocked(', public)
        self.assertLess(copy.index('lock{g_runtime.mutex}'), copy.index('HasFastCachedAccess('))
        self.assertLess(copy.index('CacheGuestAccessLocked('), copy.index('std::memcpy('))
        self.assertNotIn('!CacheGuestAccess(', copy)

    def test_real_mapping_registry_and_gpu_context_reject_aba_not_unrelated_maps(self):
        text = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        registry = execution.block(text, 'struct RegisteredMapping {') + ';\n'
        registry += execution.block(text, 'class GuestMappingRegistry {') + ';\n'
        context = execution.block(text, 'bool Ps5GpuCopyLeaseSelected(') + '\n'
        context += execution.block(text, 'class GpuGuestMemoryContext {') + ';\n'
        header = (ROOT / 'src/executor/ps5_desktop/agc_color_metadata.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <atomic>
#include <array>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <limits>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#define F_OK 0
int access(const char*,int){return -1;}
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
''' + registry + r'''
struct {std::mutex mutex;GuestMappingRegistry mappings;std::atomic<bool> shutdown_requested=false;
 size_t active_gpu_memory_contexts=0;}g_runtime;
struct Snapshot {bool ReadCaptured(uint64_t,void*,size_t){return false;}};
thread_local Snapshot* g_active_submit_resource_snapshot=nullptr;
unsigned observed=0;
void ObserveActiveSubmitWrite(uint64_t,const void*,size_t){++observed;}
bool TransferGpuOnlyAmmLocked(uint64_t,void*,size_t,bool){return false;}
bool preserve_clear=false;
bool Ps5DirectClearDiagnosticPreserved(){return preserve_clear;}
''' + context + r'''
int main(){
 uint64_t memory=7,other=10,output=0,input=88;
 auto a=reinterpret_cast<uint64_t>(&memory),b=reinterpret_cast<uint64_t>(&other);
 g_runtime.mappings.Insert({a,8,3,"first",true});
 GpuGuestMemoryContext before;
 assert(GpuGuestMemoryContext::Read(&before,a,&output,8)&&output==7);
 g_runtime.mappings.Insert({b,8,3,"unrelated",true});
 assert(GpuGuestMemoryContext::Read(&before,a,&output,8));
 assert(GpuGuestMemoryContext::Write(&before,a,&input,8)&&memory==88&&observed==1);
 assert(!GpuGuestMemoryContext::Read(&before,b,&output,8));
 assert(!GpuGuestMemoryContext::Write(&before,b,&input,8)&&other==10);
 assert(g_runtime.mappings.EraseExact(a,8,true)==1);
 g_runtime.mappings.Insert({a,8,3,"replacement, same VA/size",true});memory=99;
 assert(!GpuGuestMemoryContext::Read(&before,a,&output,8));
 assert(!GpuGuestMemoryContext::Write(&before,a,&input,8)&&memory==99&&observed==1);
 GpuGuestMemoryContext after;
 assert(GpuGuestMemoryContext::Read(&after,a,&output,8)&&output==99);
 assert(GpuGuestMemoryContext::Write(&after,a,&input,8)&&memory==88&&observed==2);
 assert(!GpuGuestMemoryContext::Write(&after,a,&input,9));
 assert(!GpuGuestMemoryContext::Read(nullptr,a,&output,8));
 assert(!GpuGuestMemoryContext::Write(nullptr,a,&input,8));
 g_runtime.shutdown_requested=true;
 assert(!GpuGuestMemoryContext::Write(&after,a,&input,8));
 GpuGuestMemoryContext stopped;g_runtime.shutdown_requested=false;
 assert(!GpuGuestMemoryContext::Read(&stopped,a,&output,8));
 g_runtime.mappings.Clear();g_runtime.mappings.Insert({a,8,1,"read-only replacement",true});
 GpuGuestMemoryContext readonly;
 assert(GpuGuestMemoryContext::Read(&readonly,a,&output,8));
 assert(!GpuGuestMemoryContext::Write(&readonly,a,&input,8));
 // Full-span fill has the same generation/RW/shutdown checks, including the
 // old READ requirement even though the old bytes are dead under a full clear.
 const uint16_t seed=0xABCD;auto unchanged=memory;
 assert(!GpuGuestMemoryContext::Fill(&readonly,a,&seed,2,8)&&memory==unchanged);
 g_runtime.mappings.Clear();g_runtime.mappings.Insert({a,8,2,"write-only",true});
 GpuGuestMemoryContext writeonly;
 assert(!GpuGuestMemoryContext::Fill(&writeonly,a,&seed,2,8)&&memory==unchanged);
 g_runtime.mappings.Clear();g_runtime.mappings.Insert({a,8,0,"gpu-only",true});
 GpuGuestMemoryContext gpuonly;
 assert(!GpuGuestMemoryContext::Fill(&gpuonly,a,&seed,2,8)&&memory==unchanged);
 g_runtime.mappings.Clear();g_runtime.mappings.Insert({a,8,3,"RW",true});
 GpuGuestMemoryContext fill;
 assert(!GpuGuestMemoryContext::Fill(&before,a,&seed,2,8)&&memory==unchanged);
 auto count=observed;
 assert(GpuGuestMemoryContext::Fill(&fill,a,&seed,2,8));
 assert(memory==UINT64_C(0xABCDABCDABCDABCD)&&observed==count+1);
 preserve_clear=true;unchanged=memory;count=observed;
 assert(!GpuGuestMemoryContext::Fill(&fill,a,&input,8,8)&&memory==unchanged&&observed==count);
 preserve_clear=false;
 // The seed may alias output; it must be captured before the first store.
 memory=0x1234;assert(GpuGuestMemoryContext::Fill(&fill,a,&memory,2,8));
 assert(memory==UINT64_C(0x1234123412341234));unchanged=memory;count=observed;
 for(auto n:{0u,7u,9u})assert(!GpuGuestMemoryContext::Fill(&fill,a,&seed,2,n));
 assert(!GpuGuestMemoryContext::Fill(&fill,a,nullptr,2,8));
 assert(!GpuGuestMemoryContext::Fill(nullptr,a,&seed,2,8));
 assert(!GpuGuestMemoryContext::Fill(&fill,UINT64_MAX-1,&seed,2,8));
 assert(!GpuGuestMemoryContext::Fill(&fill,a,&seed,17,8));
 g_runtime.shutdown_requested=true;
 assert(!GpuGuestMemoryContext::Fill(&fill,a,&seed,2,8));
 assert(memory==unchanged&&observed==count);
}
''')
        submit = execution.block(text, 'bool TryAgcDriverSubmitDcb(')


        self.assertEqual(submit.count('&GpuGuestMemoryContext::Read,'), 4)
        self.assertEqual(submit.count('&GpuGuestMemoryContext::Write'), 4)
        gds = execution.block(submit, 'if (source_selection == 1u || destination_selection == 1u)')
        self.assertIn('GpuGuestMemoryContext gpu_memory;', gds)
        self.assertIn('&GpuGuestMemoryContext::Read', gds)
        self.assertIn('&GpuGuestMemoryContext::Write', gds)


if __name__ == '__main__':
    unittest.main()

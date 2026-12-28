"""Execute the real GPU copy domain and registry under concurrent invalidation."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class GpuCopyLeaseExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_bulk_copy_lease_serialization_drain_and_rollback(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        registry = execution.block(source, 'struct RegisteredMapping {') + ';\n'
        registry += execution.block(source, 'class GuestMappingRegistry {') + ';\n'
        context = execution.block(source, 'bool Ps5GpuCopyLeaseSelected(') + '\n'
        context += execution.block(source, 'class GpuGuestMemoryContext {') + ';\n'

        context = context.replace('std::memcpy(', 'TrackedMemcpy(')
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
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>
#define F_OK 0
std::atomic<bool> candidate=true;
int access(const char*,int){return candidate.load()?0:-1;}
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
''' + registry + r'''
struct {std::mutex mutex;GuestMappingRegistry mappings;std::atomic<bool> shutdown_requested=false;
 size_t active_gpu_memory_contexts=0;}g_runtime;
std::atomic<bool> hold_copy=false,entered=false,release_copy=false,throw_copy=false;
std::atomic<unsigned> bulk_active=0,bulk_calls=0;
void* TrackedMemcpy(void* dst,const void* src,size_t size){
 if(size>=4096){
  assert(bulk_active.fetch_add(1)==0);++bulk_calls;
  struct Exit {~Exit(){--bulk_active;}} exit;
  entered=true;
  while(hold_copy.load()&&!release_copy.load())std::this_thread::yield();
  if(throw_copy.load())throw std::runtime_error("injected transfer unwind");
  return std::memcpy(dst,src,size);
 }
 return std::memcpy(dst,src,size);
}
struct Snapshot {bool ReadCaptured(uint64_t,void*,size_t){return false;}};
thread_local Snapshot* g_active_submit_resource_snapshot=nullptr;
std::atomic<unsigned> publications=0;
void ObserveActiveSubmitWrite(uint64_t a,const void* bytes,size_t size){
 assert(bytes&&size);++publications;
 if(size>=4096)assert(static_cast<const uint8_t*>(bytes)[size-1]==0x71);
}
bool TransferGpuOnlyAmmLocked(uint64_t,void*,size_t,bool){return false;}
bool Ps5DirectClearDiagnosticPreserved(){return false;}
''' + context + r'''
int main(){
 std::array<uint8_t,65536> memory{},output{},input{};
 memory.fill(0x37);input.fill(0x71);auto a=reinterpret_cast<uint64_t>(memory.data());
 g_runtime.mappings.Insert({a,memory.size(),3,"initial",true});
 GpuGuestMemoryContext first;
 hold_copy=true;entered=false;release_copy=false;
 bool read_ok=false,write_ok=true;
 std::thread reader([&]{read_ok=GpuGuestMemoryContext::Read(&first,a,output.data(),output.size());});
 while(!entered.load())std::this_thread::yield();
 // The bulk copy no longer holds the global metadata lock.
 assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock();
 std::atomic<bool> mutation_entered=false,mutation_done=false;
 std::thread unmapper([&]{std::lock_guard lock(g_runtime.mutex);mutation_entered=true;
  assert(g_runtime.mappings.EraseExact(a,memory.size(),true)==1);
  memory.fill(0xDD);mutation_done=true;});
 while(!mutation_entered.load())std::this_thread::yield();
 std::thread writer([&]{write_ok=GpuGuestMemoryContext::Write(&first,a,input.data(),input.size());});
 std::this_thread::sleep_for(std::chrono::milliseconds(20));
 assert(!mutation_done.load()&&bulk_calls==1&&publications==0);
 release_copy=true;reader.join();unmapper.join();writer.join();hold_copy=false;
 assert(read_ok&&!write_ok&&mutation_done&&publications==0);
 for(auto b:output)assert(b==0x37);for(auto b:memory)assert(b==0xDD);
 // Same VA/size is not the old owner, with or without the optional lease.
 {std::lock_guard lock(g_runtime.mutex);g_runtime.mappings.Insert({a,memory.size(),3,"replacement",true});}
 assert(!GpuGuestMemoryContext::Write(&first,a,input.data(),input.size()));
 GpuGuestMemoryContext next;
 assert(GpuGuestMemoryContext::Write(&next,a,input.data(),input.size())&&publications==1);
 assert(GpuGuestMemoryContext::Read(&next,a,output.data(),output.size()));
 assert(output==input);
 uint8_t seed=0x71;
 assert(GpuGuestMemoryContext::Fill(&next,a,&seed,1,memory.size())&&publications==2);
 assert(memory==input);
 // Exception unwinding must release both the announced lease and GPU domain.
 throw_copy=true;
 try{GpuGuestMemoryContext::Read(&next,a,output.data(),output.size());assert(false);}
 catch(const std::runtime_error&){}
 throw_copy=false;
 {std::lock_guard lock(g_runtime.mutex);g_runtime.mappings.Clear();
  g_runtime.mappings.Insert({a,memory.size(),3,"post-unwind",true});}
 GpuGuestMemoryContext locked;
 candidate=false;std::this_thread::sleep_for(std::chrono::milliseconds(2100));
 hold_copy=true;entered=false;release_copy=false;
 std::thread old_route([&]{assert(GpuGuestMemoryContext::Read(&locked,a,output.data(),output.size()));});
 while(!entered.load())std::this_thread::yield();
 assert(!g_runtime.mutex.try_lock());release_copy=true;old_route.join();hold_copy=false;
 // Toggle transitions retain the one GPU copy domain; no stale owner is admitted.
 assert(!GpuGuestMemoryContext::Read(&first,a,output.data(),output.size()));
 g_runtime.shutdown_requested=true;
 assert(!GpuGuestMemoryContext::Write(&locked,a,input.data(),input.size()));
 assert(bulk_active==0&&g_runtime.active_gpu_memory_contexts==3);
}
''')


if __name__ == '__main__':
    unittest.main()

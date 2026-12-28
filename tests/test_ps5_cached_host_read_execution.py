"""Execute the production cached-read adapter and full-generation registry."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]


class CachedHostRead(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def fixture(self, with_epoch=False):
        src = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        registry = '\n'.join(support.block(src, n) + ';' for n in (
            'struct RegisteredMapping {', 'class GuestMappingRegistry {'))
        cache = src[src.index('struct GuestAccessCacheEntry {'):src.index(
            'bool CacheGuestAccess(', src.index('struct GuestAccessCacheEntry {'))]
        methods = '\n'.join(support.block(src, n) + (';' if n.endswith('{') else '') for n in (
            '    static bool Read(void* opaque,', '    static bool ReadCachedHost(',
            '    class CopyLease {', '    bool Owns(const RegisteredMapping* mapping) const'))
        if with_epoch:
            methods += support.block(src, '    class ShaderReadEpoch {') + ';\n'
            methods += 'static inline thread_local ShaderReadEpoch* active_shader_read_epoch_{};\n'
            methods += support.block(src, '    static std::optional<bool> ReadShaderEpochWord(')
            methods += support.block(src, '    static bool ReadDword(')
        header = ROOT / 'src/executor/ps5_desktop/gen5_command_job.h'
        return '#define __ANDROID__ 1\n#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + header.as_posix() + '"\n' + r'''
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <map>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
using namespace Lsx4::Ps5Desktop;
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
constexpr unsigned ANDROID_LOG_INFO=1;
template<class...T>void __android_log_print(T...){}
''' + registry + r'''
struct {std::mutex mutex;GuestMappingRegistry mappings;std::atomic<bool>shutdown_requested{};
 size_t active_gpu_memory_contexts{};}g_runtime;
''' + support.block(src, 'bool RangeIsRepresentable(') + cache + r'''
struct Snapshot {
 bool selected{};unsigned calls{};
 bool ReadCaptured(uint64_t,void* out,size_t bytes){
  ++calls;if(!selected)return false;std::memset(out,0xB3,bytes);return true;}
};
thread_local Snapshot* g_active_submit_resource_snapshot{};
bool selected=true;unsigned gpu_transfers{};
bool TransferGpuOnlyAmmLocked(uint64_t,void*,size_t,bool){++gpu_transfers;return false;}
std::atomic<bool>pause_copy{},entered{},release_copy{},throw_copy{};
void* TrackedCopy(void* out,const void* in,size_t bytes){
 if(throw_copy.exchange(false))throw std::runtime_error("copy unwind");
 if(pause_copy){entered=true;while(!release_copy)std::this_thread::yield();}
 return std::memcpy(out,in,bytes);
}
#define memcpy TrackedCopy
struct GpuGuestMemoryContext {
 static inline std::mutex copy_mutex_;
 uint64_t admitted_generation_=g_runtime.mappings.Generation();
 static bool CachedHostReadSelected(){return selected;}
 static bool CopyLeaseEnabled(){return true;}
''' + support.block(src, '    GpuGuestMemoryContext()') + methods.replace('std::memcpy', '::memcpy') + r'''
};
#undef memcpy
alignas(4096) std::array<uint8_t,16384> memory{};
const auto base=reinterpret_cast<uint64_t>(memory.data());
void start(){std::lock_guard lock(g_runtime.mutex);
 g_runtime.mappings.Insert({base,memory.size(),3,"original",true});memory.fill(0x31);}
'''

    def test_fresh_bytes_snapshot_owner_rights_and_command_admission(self):
        self.execute(self.fixture() + r'''
int main(){start();GpuGuestMemoryContext c;std::array<uint8_t,16>out{};
 assert(c.Read(&c,base,out.data(),out.size())&&out[0]==0x31);
 // No immutable content shortcut: an unregistered guest store is read afresh.
 memory[0]=0x82;assert(c.Read(&c,base,out.data(),out.size())&&out[0]==0x82);
 Snapshot snapshot;snapshot.selected=true;g_active_submit_resource_snapshot=&snapshot;
 assert(c.Read(&c,base,out.data(),out.size())&&out[0]==0xB3&&snapshot.calls==1);
 g_active_submit_resource_snapshot=nullptr;
 out.fill(0xA7);assert(!c.Read(&c,base+memory.size()-8,out.data(),16)&&out[0]==0xA7);
 {std::lock_guard lock(g_runtime.mutex);
  assert(g_runtime.mappings.EraseExact(base,memory.size(),true)==1);
  g_runtime.mappings.Insert({base,memory.size(),3,"replacement",true});}
 assert(!c.Read(&c,base,out.data(),out.size())&&out[0]==0xA7);
 GpuGuestMemoryContext replacement;
 assert(replacement.Read(&replacement,base,out.data(),out.size())&&out[0]==0x82);
 Gen5CommandJob old_job;old_job.admission_generation=c.admitted_generation_;
 {Gen5CommandJobScope scope(old_job);GpuGuestMemoryContext under_old_command;out.fill(0xA7);
  assert(!under_old_command.Read(&under_old_command,base,out.data(),out.size())&&out[0]==0xA7);}
 {std::lock_guard lock(g_runtime.mutex);
  assert(g_runtime.mappings.EraseExact(base,memory.size(),true)==1);
  g_runtime.mappings.Insert({base,memory.size(),0,"gpu-only",true});}
 GpuGuestMemoryContext gpu;
 assert(!gpu.Read(&gpu,base,out.data(),out.size())&&gpu_transfers==1&&out[0]==0xA7);
 {std::lock_guard lock(g_runtime.mutex);g_runtime.mappings.Clear();
  g_runtime.mappings.Insert({base,memory.size(),1,"read-only",true});}
 GpuGuestMemoryContext ro;assert(ro.Read(&ro,base,out.data(),out.size()));
 g_runtime.shutdown_requested=true;out.fill(0xA7);
 assert(!ro.Read(&ro,base,out.data(),out.size())&&out[0]==0xA7);
}
''')

    def test_cached_read_skips_metadata_lock_but_unmap_drains_before_reuse(self):
        self.execute(self.fixture() + r'''
int main(){start();GpuGuestMemoryContext c;std::array<uint8_t,16>out{};
 std::atomic<bool>warm{},go{},done{};
 std::thread reader([&]{assert(c.Read(&c,base,out.data(),out.size()));warm=true;
  while(!go)std::this_thread::yield();
  assert(c.Read(&c,base,out.data(),out.size()));done=true;});
 while(!warm)std::this_thread::yield();
 {std::lock_guard lock(g_runtime.mutex);go=true;
  auto until=std::chrono::steady_clock::now()+std::chrono::seconds(2);
  while(!done&&std::chrono::steady_clock::now()<until)std::this_thread::yield();assert(done);}
 reader.join();warm=false;go=false;done=false;
 // Warm this reader's thread-owned metadata, then stop inside the actual copy.
 std::thread leased([&]{assert(c.Read(&c,base,out.data(),out.size()));warm=true;
  while(!go)std::this_thread::yield();assert(c.Read(&c,base,out.data(),out.size()));done=true;});
 while(!warm)std::this_thread::yield();pause_copy=true;go=true;
 while(!entered)std::this_thread::yield();
 std::atomic<bool>mutating{},mutated{};
 std::thread unmapper([&]{std::lock_guard lock(g_runtime.mutex);mutating=true;
  assert(g_runtime.mappings.EraseExact(base,memory.size(),true)==1);
  memory.fill(0xDD);mutated=true;});
 while(!mutating)std::this_thread::yield();
 std::this_thread::sleep_for(std::chrono::milliseconds(20));assert(!mutated&&!done);
 release_copy=true;leased.join();unmapper.join();pause_copy=false;
 assert(out[0]==0x31&&mutated&&memory[0]==0xDD);
 // Exception unwinding cannot leave an announced read blocking mutations.
 {std::lock_guard lock(g_runtime.mutex);g_runtime.mappings.Insert({base,memory.size(),3,"new",true});}
 GpuGuestMemoryContext next;assert(next.Read(&next,base,out.data(),out.size()));
 throw_copy=true;try{next.Read(&next,base,out.data(),out.size());assert(false);}
 catch(const std::runtime_error&){}
 {std::lock_guard lock(g_runtime.mutex);g_runtime.mappings.Clear();}
}
''')

    def test_default_off_retains_original_lock_and_cache_miss_ends_announcement(self):
        self.execute(self.fixture() + r'''
int main(){start();GpuGuestMemoryContext c;std::array<uint8_t,16>out{};
 assert(c.Read(&c,base,out.data(),out.size()));selected=false;
 pause_copy=true;std::thread reader([&]{assert(c.Read(&c,base,out.data(),out.size()));});
 while(!entered)std::this_thread::yield();assert(!g_runtime.mutex.try_lock());
 release_copy=true;reader.join();pause_copy=false;selected=true;
 // Revoking the mapping invalidates the cache even though VA is unchanged.
 {std::lock_guard lock(g_runtime.mutex);g_runtime.mappings.Clear();}
 out.fill(0xA7);assert(!c.Read(&c,base,out.data(),out.size())&&out[0]==0xA7);
}
''')

    def test_real_shader_epoch_fast_words_keep_fresh_snapshot_and_64_word_cutoff(self):
        self.execute(self.fixture(with_epoch=True) + r'''
int main(){start();GpuGuestMemoryContext c;uint32_t out{};
 assert(c.ReadDword(&c,base,&out));
 {GpuGuestMemoryContext::ShaderReadEpoch epoch{c};assert(decltype(epoch)::Begin(&epoch));
  memory[0]=0xC7;assert(c.ReadDword(&c,base,&out)&&(out&255)==0xC7);
  // Warm mapped words no longer hold the global metadata lock until epoch end.
  assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock();
  Snapshot snapshot;snapshot.selected=true;g_active_submit_resource_snapshot=&snapshot;
  assert(c.ReadDword(&c,base+4,&out)&&out==0xB3B3B3B3&&snapshot.calls==1);
  g_active_submit_resource_snapshot=nullptr;
  for(unsigned i=2;i<64;++i)assert(c.ReadDword(&c,base,&out));
  assert(epoch.words==64&&epoch.active);
  assert(c.ReadDword(&c,base,&out)&&!epoch.active);
 }
 assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock();
}
''')


if __name__ == '__main__':
    unittest.main()

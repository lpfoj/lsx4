"""Execute local HLE admission with the real registry, page watch and escape ledger."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'src/executor/ps5_desktop'


class LocalGuestAccess(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def fixture(self):
        src = (BASE / 'runtime_api.cpp').read_text()
        includes = ''.join('#include "' + (BASE / name).as_posix() + '"\n' for name in (
            'gen5_command_job.h', 'amm_immutable_page_watch.h', 'gen5_private_output_mappings.h'))
        registry = '\n'.join(support.block(src, name) + ';' for name in (
            'struct RegisteredMapping {', 'class GuestMappingRegistry {'))
        cache = src[src.index('struct GuestAccessCacheEntry {'):src.index(
            'bool CacheGuestAccess(', src.index('struct GuestAccessCacheEntry {'))]
        functions = '\n'.join(support.block(src, name) for name in (
            'bool RangeIsRepresentable(', 'bool RangeContains(',
            'bool Ps5OutputBeforeHostExposureLocked(', 'bool HasAccessLocked('))
        local = '\n'.join(support.block(src, name) for name in (
            'bool HasLocalGuestAccessLocked(', 'bool GuestReadU64Locked(', 'bool GuestWriteU64Locked('))
        return '#define LSX4_PS5_DESKTOP_PATH 1\n#define __ANDROID__ 1\n' + includes + r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstdio>
#include <cerrno>
#include <cstring>
#include <limits>
#include <map>
#include <mutex>
#include <string>
using namespace Lsx4::Ps5Desktop;
constexpr unsigned LSX4_PS5_GUEST_READ=1, LSX4_PS5_GUEST_WRITE=2, LSX4_PS5_GUEST_EXECUTE=4;
''' + registry + r'''
struct GuestKernelFile{int handle;FILE*stream;};
struct GuestStdioFile{uint64_t guest_handle;FILE*stream;};
struct {std::mutex mutex;GuestMappingRegistry mappings;std::vector<GuestKernelFile>kernel_files;
 std::vector<GuestStdioFile>stdio_files;}g_runtime;
AmmImmutablePageWatch g_ps5_immutable_pages;
Gen5PrivateOutputMappings g_ps5_output_mappings;
std::atomic<bool>g_ps5_outputs_started{true};
struct {unsigned observations{};bool ObserveVirtual(uint64_t,size_t){++observations;return true;}}g_ps5_gpu_outputs;
alignas(4096) std::array<uint8_t,65536> memory{};
uint64_t base=reinterpret_cast<uint64_t>(memory.data());
unsigned protects{};
AmmImmutablePageWatch::Protect extra_protect{};
bool Protect(void*,uint64_t address,size_t bytes,uint32_t rights)noexcept{
 ++protects;return !extra_protect||extra_protect(nullptr,address,bytes,rights);}
void start(){
 g_runtime.mappings.Insert({base,memory.size(),3,"private",true});
 const auto owner=g_runtime.mappings.Find(base,memory.size(),3)->owner_token;
 assert(g_ps5_output_mappings.AddNewPrivate(base,memory.size(),owner,4096));
 assert(g_ps5_immutable_pages.Enable(memory.size(),4096,Protect,nullptr));
 AmmImmutablePageWatch::View view{base,memory.size(),0,3};
 assert(g_ps5_immutable_pages.ReplaceViews({&view,1}));
}
auto pin(uint64_t address,size_t bytes){
 auto*m=g_runtime.mappings.Find(address,bytes,3);assert(m);
 return g_ps5_output_mappings.Find(address,bytes,m->owner_token);
}
''' + functions + cache + local

    def test_local_scalar_copies_do_not_exhaust_whole_heap_gpu_admission(self):
        self.execute(self.fixture() + r'''
int main(){start();std::lock_guard lock{g_runtime.mutex};
 uint64_t value{};
 // Independent HLE objects in a large allocation: hundreds of disjoint accesses
 // must not be entered into the bounded external-pointer escape ledger.
 for(unsigned i=0;i<192;++i){auto address=base+i*64;
  assert(GuestWriteU64Locked(address,i+7));
  assert(GuestReadU64Locked(address,value)&&value==i+7);
 }
 assert(!g_ps5_gpu_outputs.observations&&pin(base+49152,4096));
 assert(pin(base+49152,4096)->exposed.empty());
 assert(!GuestWriteU64Locked(base+memory.size()-4,5));
 value=99;assert(!GuestReadU64Locked(UINT64_MAX-3,value)&&value==99);
 // The ordinary permission cache is not content authority: a real owner/rights
 // replacement must invalidate even warmed local-access cache entries.
 Gen5CommandJob job;job.admission_generation=g_runtime.mappings.Generation();
 assert(g_runtime.mappings.EraseExact(base,memory.size(),true)==1);
 g_runtime.mappings.Insert({base,memory.size(),1,"replacement",true});
 assert(!GuestWriteU64Locked(base,8));
 assert(GuestReadU64Locked(base,value));
 {Gen5CommandJobScope scope(job);
  value=99;assert(!GuestReadU64Locked(base,value)&&value==99);
  assert(!HasLocalGuestAccessLocked(base,8,1));}
 assert(!g_ps5_gpu_outputs.observations);
 // Positive control: an actual escaped pointer still excludes its range. More
 // than128 disjoint real escapes still take the original whole-owner fallback.
 assert(g_runtime.mappings.EraseExact(base,memory.size(),true)==1);
 g_runtime.mappings.Insert({base,memory.size(),3,"external",true});
 g_ps5_output_mappings.Erase(base,memory.size());
 const auto external_owner=g_runtime.mappings.Find(base,memory.size(),3)->owner_token;
 assert(g_ps5_output_mappings.AddNewPrivate(base,memory.size(),external_owner,4096));
 assert(pin(base+49152,4096));
 for(unsigned i=0;i<129;++i)assert(HasAccessLocked(base+i*64,8,1));
 assert(g_ps5_gpu_outputs.observations==129);
 assert(!pin(base+49152,4096));
 assert(g_ps5_immutable_pages.Disable());
}
''')

    def test_pread_load_preserves_static_content_authority_and_revalidates_write(self):
        src = (BASE / 'runtime_api.cpp').read_text()
        self.execute(self.fixture() + r'''
#define off_t int64_t
#define ssize_t int64_t
unsigned calls{},writes{};bool revoke{},interrupted{},fail_write{};int io_error{};
uint64_t OrbisError(uint32_t x){return uint64_t(int64_t(int32_t(x)));}
bool TryWriteGuestBytes(uint64_t address,const void*source,size_t bytes){
 ++writes;std::lock_guard lock{g_runtime.mutex};
 if(revoke){assert(g_runtime.mappings.EraseExact(base,memory.size(),true)==1);revoke=false;}
 if(fail_write||!HasLocalGuestAccessLocked(address,bytes,2))return false;
 std::memcpy(reinterpret_cast<void*>(address),source,bytes);return true;
}
int TestFileno(FILE*f){assert(f==g_runtime.kernel_files[0].stream);return 42;}
int64_t TestPread(int fd,void*destination,size_t bytes,int64_t offset){
 ++calls;assert(fd==42);
 const auto pointer=reinterpret_cast<uint64_t>(destination);
 assert(pointer<base||pointer>=base+memory.size()); // Host buffer, never guest VA.
 if(interrupted){interrupted=false;errno=EINTR;return -1;}
 if(io_error){errno=io_error;return -1;}
 if(offset>=4096)return 0;auto count=std::min<size_t>(bytes,4096-offset);
 std::memset(destination,0x39,count);return static_cast<int64_t>(count);
}
bool Ps5DiagnosticFaultProbeEnabled(){return false;}
constexpr unsigned ANDROID_LOG_INFO=1;
template<class...T>void __android_log_print(T...){}
#define pread TestPread
#define fileno TestFileno
''' + support.block(src, 'bool TryGuestKernelPread(') + r'''
int main(){start();FILE*file=std::tmpfile();assert(file);
 g_runtime.kernel_files.push_back({7,file});uint64_t result{};
 const auto address=base+49152;
 assert(TryGuestKernelPread(7,address,4096,0,result)&&result==4096&&calls==1&&writes==1);
 assert(!g_ps5_gpu_outputs.observations&&pin(address,4096));
 std::array<uint8_t,4096> expected;expected.fill(0x39);Gen5MemoryContentProof proof;
 assert(g_ps5_immutable_pages.Compare(address,expected,proof)==true);
 const auto comparisons=g_ps5_immutable_pages.stats.comparisons.load();
 for(unsigned i=0;i<200;++i)assert(g_ps5_immutable_pages.Compare(address,expected,proof)==true);
 assert(g_ps5_immutable_pages.stats.comparisons==comparisons);
 assert(g_ps5_immutable_pages.stats.certified==200);
 // Existing true writes/faults and external pointer escapes remain irreversible.
 assert(g_ps5_immutable_pages.HandleWriteFault(address));
 assert(!g_ps5_immutable_pages.Compare(address,expected,proof).has_value());
 {std::lock_guard lock{g_runtime.mutex};assert(HasAccessLocked(address+4096,4096,2));}
 assert(!g_ps5_immutable_pages.Compare(address+4096,expected,proof).has_value());
 auto count=writes;assert(TryGuestKernelPread(7,address,4096,4096,result)&&result==0&&writes==count);
 auto checks=calls;
 assert(TryGuestKernelPread(7,base+memory.size()-8,16,0,result)&&result==OrbisError(0x8002000e)&&calls==checks);
 interrupted=true;assert(TryGuestKernelPread(7,address,4096,0,result)&&result==4096);
 assert(calls==checks+2);
 io_error=EIO;assert(TryGuestKernelPread(7,address,4096,0,result)&&result==OrbisError(0x80020005));io_error=0;
 revoke=true;assert(TryGuestKernelPread(7,address,4096,0,result)&&result==OrbisError(0x8002000e));
 assert(!HasLocalGuestAccessLocked(address,8,1));
 assert(g_ps5_immutable_pages.Disable());std::fclose(file);
}
''')

    def test_local_scalar_copy_takes_real_write_fault_without_escaping_or_deadlocking(self):
        self.execute(self.fixture() + r'''
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
LONG CALLBACK Fault(EXCEPTION_POINTERS*e){
 if(e->ExceptionRecord->ExceptionCode==EXCEPTION_ACCESS_VIOLATION&&
    e->ExceptionRecord->ExceptionInformation[0]==1&&
    g_ps5_immutable_pages.HandleWriteFault(e->ExceptionRecord->ExceptionInformation[1]))
  return EXCEPTION_CONTINUE_EXECUTION;
 return EXCEPTION_CONTINUE_SEARCH;
}
bool RealProtect(void*,uint64_t address,size_t bytes,uint32_t rights)noexcept{
 DWORD old;return VirtualProtect(reinterpret_cast<void*>(address),bytes,
  (rights&2)?PAGE_READWRITE:PAGE_READONLY,&old)!=0;
}
int main(){
 auto*allocation=VirtualAlloc(nullptr,memory.size(),MEM_COMMIT|MEM_RESERVE,PAGE_READWRITE);assert(allocation);
 base=reinterpret_cast<uint64_t>(allocation);extra_protect=RealProtect;
 auto handler=AddVectoredExceptionHandler(1,Fault);assert(handler);start();
 const auto address=base+49152;std::array<uint8_t,4096>expected{};Gen5MemoryContentProof proof;
 assert(g_ps5_immutable_pages.Compare(address,expected,proof)==true);
 {std::lock_guard lock{g_runtime.mutex};uint64_t value=99;
  assert(GuestReadU64Locked(address,value)&&value==0);
  assert(g_ps5_immutable_pages.Compare(address,expected,proof)==true);
  assert(GuestWriteU64Locked(address,0x12345678));
  assert(GuestReadU64Locked(address,value)&&value==0x12345678);
 }
 assert(g_ps5_immutable_pages.stats.faults==1);
 assert(!g_ps5_immutable_pages.Compare(address,expected,proof).has_value());
 assert(pin(address,4096)&&!g_ps5_gpu_outputs.observations);
 assert(g_ps5_immutable_pages.Disable());RemoveVectoredExceptionHandler(handler);
 assert(VirtualFree(allocation,0,MEM_RELEASE));
}
#else
int main(){start();std::lock_guard lock{g_runtime.mutex};uint64_t value;
 assert(GuestWriteU64Locked(base,19)&&GuestReadU64Locked(base,value)&&value==19);
 assert(g_ps5_immutable_pages.Disable());}
#endif
''')


if __name__ == '__main__':
    unittest.main()

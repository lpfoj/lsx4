"""Execute production host-mmap transactions and FEX lease admission on protected pages."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command
from tests.test_pthread_lifetime_execution import function

ROOT = Path(os.environ.get('LSX4_TEST_ROOT', Path(__file__).resolve().parents[1]))
CANDIDATE = os.environ.get('LSX4_HOST_MMAP_CANDIDATE')

PREAMBLE = r'''
#define NOMINMAX
#include <algorithm>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <future>
#include <functional>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <thread>
#include <vector>
#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#endif
using u64=std::uint64_t;using u32=std::uint32_t;using s32=std::int32_t;using VAddr=std::uintptr_t;
constexpr u64 operator""_KB(unsigned long long v){return v*1024;}
static void require(bool b,const char* why){if(!b)throw std::runtime_error(why);}
namespace Common{template<class T,class U> T AlignUp(T n,U a){return (n+a-1)&~T(a-1);}}
namespace Core{
enum class MemoryProt:u32{NoAccess=0,CpuRead=1,CpuWrite=2,CpuReadWrite=3,CpuExec=4};
static MemoryProt operator&(MemoryProt a,MemoryProt b){return MemoryProt(u32(a)&u32(b));}
struct MemoryManager{
 std::mutex mutex;bool gpu=false;int acquired=0,released=0;
 struct SnapshotReadGuard{
  MemoryManager* owner;std::unique_lock<std::mutex> lock;
  explicit SnapshotReadGuard(MemoryManager* m):owner(m),lock(m->mutex){++owner->acquired;}
  SnapshotReadGuard(SnapshotReadGuard&& x):owner(x.owner),lock(std::move(x.lock)){x.owner=nullptr;}
  ~SnapshotReadGuard(){if(owner)++owner->released;}
 };
 SnapshotReadGuard AcquireSnapshotReadGuard(){return SnapshotReadGuard(this);}
 bool SnapshotGpuTrackingActive(const SnapshotReadGuard& g){require(g.owner==this,"wrong snapshot");return gpu;}
};}
static bool True(Core::MemoryProt p){return u32(p)!=0;}
#if defined(_MSC_VER) && !defined(__clang__)
#define __attribute__(x)
#endif
#ifndef PROT_READ
#define PROT_READ 1
#define PROT_WRITE 2
#define PROT_EXEC 4
#define PROT_NONE 0
#define MAP_PRIVATE 2
#define MAP_ANONYMOUS 32
#define MAP_FIXED 16
#define MAP_FAILED ((void*)-1)
#endif
constexpr int ORBIS_OK=0,ORBIS_KERNEL_ERROR_EINVAL=-22,ORBIS_KERNEL_ERROR_EIO=-5,ORBIS_KERNEL_ERROR_EOVERFLOW=-75;
constexpr int ANDROID_LOG_ERROR=6,ANDROID_LOG_INFO=4;
static int __android_log_print(int,const char*,const char*,...){return 0;}
static int guest_errno=0;static int* __Error(){return &guest_errno;}
static int (*executor_lsx4_android_fault_signal_owner)()=nullptr;
static int (*executor_lsx4_android_fex_signal_api_active)()=nullptr;
static int (*executor_lsx4_android_fex_publish_dynamic_executable_range)(u64,u64,u64,u32,u32)=nullptr;
static int (*executor_lsx4_android_fex_invalidate_dynamic_executable_range)(u64,u64,u64,u32)=nullptr;
static std::mutex dynamic_mutex;
static int publish(u64,u64,u64,u32,u32){std::lock_guard lock(dynamic_mutex);return 0;}
static int invalidate(u64,u64,u64,u32){std::lock_guard lock(dynamic_mutex);return 0;}

struct HostCall{VAddr address;u64 size;int protection;};
static std::vector<HostCall> unmaps;
static unsigned char* arena=nullptr;static VAddr next_raw=0;
static int fail_unmap_call=0,unmap_calls=0;static bool fail_map=false,fail_protect=false;
static u64 last_reservation=0;
static void HostProtect(void* address,u64 size,int prot){
#ifdef _WIN32
 DWORD mode=(prot&4)?((prot&2)?PAGE_EXECUTE_READWRITE:PAGE_EXECUTE_READ):((prot&2)?PAGE_READWRITE:((prot&1)?PAGE_READONLY:PAGE_NOACCESS));
 DWORD old;require(VirtualProtect(address,size,mode,&old)!=0,"VirtualProtect");
#else
 require(::mprotect(address,size,prot)==0,"mprotect");
#endif
}
static void* test_mmap(void* wanted,u64 size,int prot,int flags,int,long){
 if(fail_map){errno=ENOMEM;return MAP_FAILED;}
 VAddr result=(flags&MAP_FIXED)?VAddr(wanted):next_raw;
 require(result>=VAddr(arena)&&result+size<=VAddr(arena)+2*1024*1024,"mapping outside test arena");
 last_reservation=size;HostProtect(reinterpret_cast<void*>(result),size,prot);
 return reinterpret_cast<void*>(result);
}
static int test_munmap(void* address,u64 size){
 unmaps.push_back({VAddr(address),size,0});
 if(++unmap_calls==fail_unmap_call){errno=EIO;return -1;}
 HostProtect(address,size,0);return 0;
}
static int test_mprotect(void* address,u64 size,int prot){
 if(fail_protect){errno=EACCES;return -1;}HostProtect(address,size,prot);return 0;
}
#define mmap test_mmap
#define munmap test_munmap
#define mprotect test_mprotect
namespace Libraries::Kernel{
static int ExecutorToHostProt(Core::MemoryProt);
std::unique_lock<std::mutex> AcquireHostMmapLease(VAddr,u64,bool,bool,bool* = nullptr,bool = false);
__KERNEL__
}
#undef mmap
#undef munmap
#undef mprotect

constexpr int LSX4_FEX_STATUS_OK=0,LSX4_FEX_STATUS_NOT_FOUND=-2,LSX4_FEX_STATUS_BACKEND_FAILURE=-4;
constexpr u32 LSX4_FEX_GUEST_MEMORY_ACCESS_READ=1,LSX4_FEX_GUEST_MEMORY_ACCESS_WRITE=2,LSX4_FEX_GUEST_MEMORY_ACCESS_NO_HOST_REENTRY=4;
constexpr u32 LSX4_FEX_GUEST_MEMORY_ACCESS_NO_EXECUTABLE_REGISTRY_PIN=8;
static bool ExecutorFexLeaseAllowsDeferredWrite(u32 flags){return (flags&4)!=0;}
namespace VideoCore{
static int begins=0,ends=0,leaves=0,prepares=0,enters=0,read_prepares=0,attempts=0;
static bool deferred=true,ready=true,fast=false;static int ready_after=0;
struct PageManager{
 static bool FexDeferredWriteEpochEnabled(){return deferred;}
 static bool TryBeginFexDeferredBulkGuestWrite(VAddr,u64,bool read){require(read,"helper lost read-modify access");return ++attempts>ready_after&&ready;}
 static bool IsFexGuestMemoryReadReady(VAddr,u64){return ++attempts>ready_after&&ready;}
 static void PrepareBulkGuestRead(VAddr,u64){++read_prepares;}
 static bool TryBeginFastBulkGuestWrite(VAddr,u64){return fast;}
 static void PrepareBulkGuestWrite(VAddr,u64){++prepares;}
 static void EnterBulkGuestWrite(VAddr,u64){++enters;}
 static void LeaveBulkGuestWrite(VAddr,u64){++leaves;}
};
static void BeginBulkGuestWrite(VAddr,u64){++begins;}
static void EndBulkGuestWrite(){++ends;}
}
__LEASE__
'''

HARNESS = r'''
static void reset(){
 using namespace Libraries::Kernel;
 g_host_mmap_ranges.clear();unmaps.clear();unmap_calls=0;fail_unmap_call=0;fail_map=false;fail_protect=false;
 executor_lsx4_android_fault_signal_owner=nullptr;
 HostProtect(arena,2*1024*1024,3);next_raw=VAddr(arena)+0x1000;
 VideoCore::begins=VideoCore::ends=VideoCore::leaves=VideoCore::prepares=VideoCore::enters=VideoCore::read_prepares=VideoCore::attempts=0;
 VideoCore::deferred=true;VideoCore::ready=true;VideoCore::ready_after=0;VideoCore::fast=false;
}
int main(){try{
#ifdef _WIN32
 arena=static_cast<unsigned char*>(VirtualAlloc(nullptr,2*1024*1024,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));
#else
 arena=static_cast<unsigned char*>(::mmap(nullptr,2*1024*1024,3,MAP_PRIVATE|MAP_ANONYMOUS,-1,0));
#endif
 require(arena&&arena!=MAP_FAILED,"arena allocation");
 using namespace Libraries::Kernel;using Core::MemoryProt;
 // Force every 4 KiB host-base residue, including the fresh POCO failure.
 for(u64 offset:{0x1000,0x2000,0x3000,0x4000}){
  reset();next_raw=VAddr(arena)+offset;
  void* p=ExecutorHostMmap(0,0x1c000,MemoryProt::CpuReadWrite,false);
  require(p!=MAP_FAILED&&VAddr(p)%0x4000==0,"PS4 mmap base lost 16KiB alignment");
  require(g_host_mmap_ranges.size()==1&&g_host_mmap_ranges.at(VAddr(p)).size==0x1c000,"trimmed extent registry incorrect");
  auto lease=AcquireHostMmapLease(VAddr(p)+0x1be9c,8,true,true);
  require(lease.owns_lock(),"historical valid helper rejected");
  std::uint32_t value=0x1234abcd;std::memcpy(static_cast<unsigned char*>(p)+0x1be9d,&value,4);
  std::uint32_t actual=0;std::memcpy(&actual,static_cast<unsigned char*>(p)+0x1be9d,4);require(actual==value,"unaligned store bytes changed");
  lease.unlock();
  require(!AcquireHostMmapLease(VAddr(p)+0x1c050,4,true,true).owns_lock(),"past-end fault incorrectly admitted");
  auto next64=Common::AlignUp(VAddr(p),u64(0x10000));
  require(VAddr(p)+0x1c000-next64>=0x10000,"guest allocator alignment budget lost");
 }
 // If trailing trim fails after freeing the prefix, rollback must never
 // touch that already-freed prefix (which another allocator can reuse).
 reset();fail_unmap_call=2;VAddr raw=next_raw;
 require(ExecutorHostMmap(0,0x1c000,MemoryProt::CpuReadWrite,false)==MAP_FAILED,"trim failure ignored");
 require(unmaps.size()==3&&unmaps[2].address==Common::AlignUp(raw,u64(0x4000)),"rollback unmapped released prefix");
 require(g_host_mmap_ranges.empty(),"failed map registered");
 reset();fail_unmap_call=1;require(ExecutorHostMmap(0,0x1c000,MemoryProt::CpuReadWrite,false)==MAP_FAILED,"prefix trim failure ignored");
 require(unmaps.size()==2&&unmaps[1].address==next_raw,"prefix failure rollback wrong");
 reset();fail_map=true;require(ExecutorHostMmap(0,0x1c000,MemoryProt::CpuReadWrite,false)==MAP_FAILED&&g_host_mmap_ranges.empty(),"failed OS mmap published");

 reset();const VAddr base=VAddr(arena)+0x40000;
 require(ExecutorHostMmap(base,0xc000,MemoryProt::CpuReadWrite,true)==reinterpret_cast<void*>(base),"MAP_FIXED lost exact address");
 require(last_reservation==0xc000&&unmaps.empty(),"fixed map reserved padding");
 require(ExecutorHostMprotect(base+0x4000,0x4000,MemoryProt::CpuRead)==0,"mprotect split failed");
 require(AcquireHostMmapLease(base+0x3ffc,8,true,false).owns_lock(),"adjacent readable intervals rejected");
 require(!AcquireHostMmapLease(base+0x3ffc,8,true,true).owns_lock(),"cross-interval readonly write admitted");
 require(!AcquireHostMmapLease(base,0,false,false).owns_lock(),"empty access accepted");
 require(!AcquireHostMmapLease(UINT64_MAX-2,8,true,true).owns_lock(),"overflow accepted");
 require(!AcquireHostMmapLease(base+0xc000,1,true,true).owns_lock(),"half-open end accepted");
 require(!AcquireHostMmapLease(base-1,2,true,true).owns_lock(),"unknown prefix accepted");
 require(ExecutorHostMprotect(base+0x4000,0x4000,MemoryProt::CpuWrite)==0,"RW alias failed");
 require(AcquireHostMmapLease(base+0x4000,8,true,true).owns_lock(),"PS4 write bit lost implicit read");
 require(ExecutorHostMunmap(base+0x4000,0x4000)==0,"partial unmap failed");
 require(!AcquireHostMmapLease(base+0x3ffc,0x4008,true,false).owns_lock(),"hole accepted");
 require(AcquireHostMmapLease(base+0x8000,8,true,true).owns_lock(),"surviving interval lost");
 require(ExecutorHostMmap(base+0x4000,0x4000,MemoryProt::NoAccess,true)==reinterpret_cast<void*>(base+0x4000),"reuse failed");
 require(!AcquireHostMmapLease(base+0x4000,8,true,true).owns_lock(),"old generation permissions reused");

 // Real production transactions cannot revoke/replace a leased range.
 for(int op=0;op<3;++op){
  reset();ExecutorHostMmap(base,0x4000,MemoryProt::CpuReadWrite,true);
  auto lease=AcquireHostMmapLease(base+5,8,true,true);require(lease.owns_lock(),"lease missing");
  std::promise<void> started;auto started_future=started.get_future();
  auto mutation=std::async(std::launch::async,[&]{started.set_value();
   if(op==0)return ExecutorHostMprotect(base,0x4000,MemoryProt::CpuRead);
   if(op==1)return ExecutorHostMunmap(base,0x4000);
   return ExecutorHostMmap(base,0x4000,MemoryProt::NoAccess,true)==MAP_FAILED?-1:0;
  });
  started_future.wait();require(mutation.wait_for(std::chrono::milliseconds(15))==std::future_status::timeout,"revocation passed live lease");
  lease.unlock();require(mutation.get()==0,"revocation failed after release");
  require(!AcquireHostMmapLease(base+5,8,true,true).owns_lock(),"revoked write still admitted");
 }
 // Executable mutation exercises the existing host -> publication order;
 // ownership probing never attempts to take the publication mutex itself.
 reset();ExecutorHostMmap(base,0x4000,MemoryProt::CpuReadWrite,true);
 executor_lsx4_android_fault_signal_owner=+[]{return 2;};executor_lsx4_android_fex_signal_api_active=+[]{return 1;};
 executor_lsx4_android_fex_publish_dynamic_executable_range=publish;executor_lsx4_android_fex_invalidate_dynamic_executable_range=invalidate;
 require(ExecutorHostMprotect(base,0x4000,MemoryProt(7))==0,"RX publication failed");
 {std::lock_guard held(dynamic_mutex);require(AcquireHostMmapLease(base,8,true,true).owns_lock(),"lease required inverse publication lock");}
 require(ExecutorHostMprotect(base,0x4000,MemoryProt::CpuReadWrite)==0,"RX retirement failed");

 reset();ExecutorHostMmap(base,0x4000,MemoryProt::CpuReadWrite,true);
 Core::MemoryManager memory;u64 token=0;
 require(ExecutorFexAcquireHostMmapLease(memory,base+5,8,3,&token)==LSX4_FEX_STATUS_NOT_FOUND&&token==0&&memory.acquired==0,"reentrant lease accepted");
 require(ExecutorFexAcquireHostMmapLease(memory,base+5,8,7,&token)==0&&token,"CPU-only lease failed");
 delete reinterpret_cast<ExecutorFexGuestMemoryLease*>(token);token=0;
 require(memory.acquired==memory.released&&VideoCore::begins==0,"CPU lease leaked GPU state");
 // A deferred JIT pin must never wait forever behind executable retirement.
 std::promise<void> mutex_held,release_mutex;auto release_future=release_mutex.get_future();
 auto holder=std::async(std::launch::async,[&]{std::lock_guard held(g_host_mmap_mutex);mutex_held.set_value();release_future.wait();});
 mutex_held.get_future().wait();bool contended=false;
 require(!AcquireHostMmapLease(base+5,8,true,true,&contended).owns_lock()&&contended,"contended lease blocked or misclassified");
 auto bounded=std::async(std::launch::async,[&]{return ExecutorFexAcquireHostMmapLease(memory,base+5,8,7,&token);});
 bool completed=bounded.wait_for(std::chrono::seconds(2))==std::future_status::ready;
 release_mutex.set_value();holder.get();
 require(completed&&bounded.get()==LSX4_FEX_STATUS_BACKEND_FAILURE&&token==0,"retirement contention was not bounded");
 require(memory.acquired==memory.released,"contention retained snapshot lock");
 // The independently-owned SharedJIT route may wait through ordinary long
 // mutex contention; exhausting 64 scheduling turns must not kill the guest.
 std::promise<void> long_held,long_release;auto long_future=long_release.get_future();
 auto long_holder=std::async(std::launch::async,[&]{std::lock_guard held(g_host_mmap_mutex);long_held.set_value();long_future.wait();});
 long_held.get_future().wait();
 auto waiter=std::async(std::launch::async,[&]{u64 own_token=0;
  int status=ExecutorFexAcquireHostMmapLease(memory,base+5,8,15,&own_token);
  if(status==0&&own_token){delete reinterpret_cast<ExecutorFexGuestMemoryLease*>(own_token);return 0;}return status;
 });
 for(int i=0;i<1024;++i)std::this_thread::yield();
 bool still_waiting=waiter.wait_for(std::chrono::milliseconds(40))==std::future_status::timeout;
 long_release.set_value();long_holder.get();
 require(still_waiting&&waiter.get()==0,"ordinary mutex contention terminated pinless guest");
 require(memory.acquired==memory.released,"pinless waiting leaked guards");
 memory.gpu=true;
 require(ExecutorFexAcquireHostMmapLease(memory,base+5,8,7,&token)==0&&token,"tracked host lease failed");
 require(VideoCore::begins==1&&VideoCore::leaves==0,"L60 writer admission bypassed");
 delete reinterpret_cast<ExecutorFexGuestMemoryLease*>(token);token=0;
 require(VideoCore::begins==VideoCore::ends&&VideoCore::ends==VideoCore::leaves,"GPU lease release unbalanced");
 VideoCore::ready=false;VideoCore::attempts=0;
 require(ExecutorFexAcquireHostMmapLease(memory,base+5,8,7,&token)==LSX4_FEX_STATUS_BACKEND_FAILURE&&token==0,"GPU hazard ignored");
 require(VideoCore::attempts==64&&memory.acquired==memory.released,"retry retained topology guard");
 require(AcquireHostMmapLease(base+5,8,true,true).owns_lock(),"failed admission retained host lock");
 VideoCore::ready=true;VideoCore::attempts=0;VideoCore::ready_after=2;
 require(ExecutorFexAcquireHostMmapLease(memory,base+5,8,7,&token)==0&&VideoCore::attempts==3,"transient admission did not retry");
 delete reinterpret_cast<ExecutorFexGuestMemoryLease*>(token);token=0;VideoCore::ready_after=0;
 VideoCore::deferred=false;
 require(ExecutorFexAcquireHostMmapLease(memory,base+5,8,7,&token)==0,"legacy tracked lease failed");
 delete reinterpret_cast<ExecutorFexGuestMemoryLease*>(token);token=0;
 require(VideoCore::read_prepares==1&&VideoCore::prepares==1&&VideoCore::enters==1,"legacy GPU preparation bypassed");
 require(memory.acquired==memory.released&&VideoCore::begins==VideoCore::ends&&VideoCore::ends==VideoCore::leaves,"final guards unbalanced");
 std::cout<<"PASS alignment/rollback, permissions/holes, revoke/reuse, lock order, L60/legacy admission\n";
 return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
'''


class HostMmapLeaseExecution(unittest.TestCase):
    def test_production_mapping_and_lease(self):
        if CANDIDATE:
            suffix = '.pinless.candidate' if (Path(CANDIDATE) / 'memory.cpp.pinless.candidate').exists() else '.candidate'
            kernel = (Path(CANDIDATE) / ('memory.cpp' + suffix)).read_text()
            outer = (Path(CANDIDATE) / ('native_runtime_api.cpp' + suffix)).read_text()
        else:
            kernel = (ROOT / 'funnel-arm/src/core/libraries/kernel/memory.cpp').read_text()
            outer = (ROOT / 'src/executor/native_runtime_api.cpp').read_text()
        start = kernel.index('namespace {\n\nconstexpr std::uint32_t ExecutorFexRangeExecutable')
        end = kernel.index('\n#endif\n\nvoid* PS4_SYSV_ABI posix_mmap', start)
        kernel = kernel[start:end]
        lease = function(outer, 'struct ExecutorFexGuestMemoryLease final') + ';\n'
        lease += function(outer, 'static int32_t ExecutorFexAcquireHostMmapLease(')
        source = PREAMBLE.replace('__KERNEL__', kernel).replace('__LEASE__', lease) + HARNESS
        command, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-host-mmap-') as directory:
            directory = Path(directory)
            cpp = directory / 'test.cpp'; cpp.write_text(source)
            binary = directory / ('test.exe' if os.name == 'nt' else 'test')
            args = command + ([str(cpp), '/Fe:' + str(binary)] if msvc else [str(cpp), '-pthread', '-o', str(binary)])
            compile_result = subprocess.run(args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(compile_result.returncode, 0, compile_result.stdout + compile_result.stderr)
            result = subprocess.run([str(binary)], cwd=directory, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())


if __name__ == '__main__':
    unittest.main()

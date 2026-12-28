"""Execute actual backing-write methods with a protected guest view.

The harness supplies only mapping metadata and a separate writable backing alias.
It exercises cross-span writes, preflight failure, canaries and dirty publication.
Any observational guest read faults, as it can in a GPU retirement callback.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command
from tests.test_guest_inline_signal_poll_execution import function

ROOT=Path(__file__).resolve().parents[1]
MEMORY=ROOT/'funnel-arm/src/core/memory.cpp'
HEADER=ROOT/'funnel-arm/src/common/executor_pattern_diag.h'
TEMPLATE=r'''
#define NOMINMAX
#ifdef _WIN32
#include <windows.h>
#include <intrin.h>
#define __builtin_return_address(x) _ReturnAddress()
#else
#include <sys/mman.h>
#endif
#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <future>
#include <limits>
#include <map>
#include <mutex>
#include <shared_mutex>
#include <stdexcept>
#include <vector>
using u8=uint8_t;using u64=uint64_t;using VAddr=u64;
@DIAGNOSTICS@
static void require(bool v,const char* why){if(!v)throw std::runtime_error(why);}
namespace VideoCore {static unsigned dirty_calls=0;static VAddr dirty_addr;static u64 dirty_size;
static void MarkGuestDirtyRange(VAddr a,u64 s){++dirty_calls;dirty_addr=a;dirty_size=s;}}
enum class VMAType{Mapped,ExecutorHeap};
struct Physical {u64 base,size;};
struct VMA {VAddr base;u64 size;VMAType type=VMAType::Mapped;std::map<u64,Physical>phys_areas;
bool Contains(VAddr a,u64 s)const{return a>=base&&a-base<=size&&s<=size-(a-base);}};
namespace Core {
class MemoryManager {public:
std::shared_mutex mutex;std::mutex unmap_mutex;std::map<VAddr,VMA>vma_map;
struct SnapshotReadGuard {
 MemoryManager* owner;
 std::unique_lock<std::mutex> topology_lock;
 std::shared_lock<std::shared_mutex> lock;
 explicit SnapshotReadGuard(MemoryManager& m):owner(&m),topology_lock(m.unmap_mutex),lock(m.mutex){}
 SnapshotReadGuard(SnapshotReadGuard&&)=default;
};
struct Impl{std::array<u8,16384>bytes;u8*BackingBase(){return bytes.data();}}impl;
auto FindVMA(VAddr a){auto i=vma_map.upper_bound(a);if(i==vma_map.begin())return vma_map.end();--i;return i->second.Contains(a,1)?i:vma_map.end();}
bool IsValidMapping(VAddr a,u64 s){auto i=FindVMA(a);return i!=vma_map.end();}
bool HasPhysicalBacking(const VMA&v){return !v.phys_areas.empty();}
bool TryWriteBacking(void*,const void*,u64);bool TryWriteBackingImpl(void*,const void*,u64);
bool TryWriteBacking(const SnapshotReadGuard&,void*,const void*,u64);
bool TryWriteBackingLocked(void*,const void*,u64,bool);
};
@WRITE@
@IMPL@
@LOCKED@
@GUARDED@
}
int main(){try{
constexpr VAddr base=0x239400000ULL; constexpr size_t reserved=65536;
#ifdef _WIN32
SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOGPFAULTERRORBOX);
void*view=VirtualAlloc(reinterpret_cast<void*>(base),reserved,MEM_COMMIT|MEM_RESERVE,PAGE_NOACCESS);
require(view==reinterpret_cast<void*>(base),"reserve protected guest view");
#else
void*view=mmap(reinterpret_cast<void*>(base),reserved,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED_NOREPLACE,-1,0);
require(view==reinterpret_cast<void*>(base),"reserve protected guest view");
#endif
Core::MemoryManager m;m.impl.bytes.fill(0x7e);
m.vma_map.emplace(base,VMA{base,8192,VMAType::Mapped,{{0,{0,4096}},{4096,{8192,4096}}}});
m.vma_map.emplace(base+8192,VMA{base+8192,4096,VMAType::Mapped,{{0,{4096,4096}}}});
std::array<u8,12288>source;for(size_t i=0;i<source.size();++i)source[i]=u8(i*17+3);
unsigned checks=0;
// Execute on a separate publisher, as retirement callbacks do. The protected
// guest address deliberately overlaps the former pool diagnostics' interval.
auto publish=[&](u64 off,u64 n){return std::async(std::launch::async,[&]{return m.TryWriteBacking(reinterpret_cast<void*>(base+off),source.data(),n);}).get();};
for(auto spec:std::array<std::array<u64,2>,5>{{{0xfc0,128},{64,16},{4090,4108},{0,12288},{12280,8}}}){
 m.impl.bytes.fill(0x7e);auto before=m.impl.bytes;auto calls=VideoCore::dirty_calls;
 require(publish(spec[0],spec[1]),"valid landing rejected");
 for(u64 i=0;i<spec[1];++i){u64 a=spec[0]+i;u64 physical=a<4096?a:a<8192?a+4096:a-4096;before[physical]=source[i];}
 require(m.impl.bytes==before,"copy bytes or boundary canary changed");
 require(VideoCore::dirty_calls==calls+1&&VideoCore::dirty_addr==base+spec[0]&&VideoCore::dirty_size==spec[1],"dirty publication differs");++checks;
}
auto unchanged=m.impl.bytes;auto calls=VideoCore::dirty_calls;
require(!publish(12280,16),"hole accepted");require(m.impl.bytes==unchanged,"partial write before complete mapping preflight");++checks;
m.vma_map.at(base).phys_areas.at(4096).size=8;
require(!publish(4090,32),"physical hole accepted");require(m.impl.bytes==unchanged,"physical hole partially wrote");++checks;
require(!m.TryWriteBacking(nullptr,source.data(),8),"null destination accepted");
require(!m.TryWriteBacking(reinterpret_cast<void*>(base),nullptr,8),"null source accepted");
require(!m.TryWriteBacking(reinterpret_cast<void*>(~u64{3}),source.data(),8),"overflow accepted");
require(m.TryWriteBacking(nullptr,nullptr,0),"zero size rejected");
require(VideoCore::dirty_calls==calls,"failed/zero write marked dirty");checks+=4;
std::array<u8,32>heap{};auto a=reinterpret_cast<VAddr>(heap.data());m.vma_map.emplace(a,VMA{a,heap.size(),VMAType::ExecutorHeap,{}});
require(m.TryWriteBacking(heap.data(),source.data(),heap.size()),"executor heap failed");require(std::memcmp(heap.data(),source.data(),heap.size())==0,"heap bytes differ");++checks;
// Same-thread GPU publication while a mapping snapshot read lease is held.
// A lock upgrade would hang here and hit the harness execution deadline.
{
 Core::MemoryManager::SnapshotReadGuard guard(m);
 auto dirty_before=VideoCore::dirty_calls;
 require(m.TryWriteBacking(guard,reinterpret_cast<void*>(base+64),source.data(),16),"guarded write failed");
 require(VideoCore::dirty_calls==dirty_before+1,"guarded dirty publication missing");
 require(std::memcmp(m.impl.bytes.data()+64,source.data(),16)==0,"guarded bytes differ");
 auto can_take_writer=std::async(std::launch::async,[&]{if(m.mutex.try_lock()){m.mutex.unlock();return true;}return false;}).get();
 require(!can_take_writer && guard.lock.owns_lock() && guard.topology_lock.owns_lock(),"snapshot lease was dropped");
 auto stable=m.impl.bytes; auto stable_heap=heap;
 require(!m.TryWriteBacking(guard,reinterpret_cast<void*>(base+12280),source.data(),16),"guarded hole accepted");
 require(m.impl.bytes==stable,"guarded hole partially published");
 require(!m.TryWriteBacking(guard,heap.data(),source.data(),16),"guarded guest-view fallback allowed");
 require(heap==stable_heap,"guarded heap changed");
 Core::MemoryManager other;
 require(!other.TryWriteBacking(guard,reinterpret_cast<void*>(base),source.data(),16),"foreign guard accepted");
 auto moved=std::move(guard);
 require(!m.TryWriteBacking(guard,reinterpret_cast<void*>(base),source.data(),16),"moved guard accepted");
 require(m.TryWriteBacking(moved,nullptr,nullptr,0),"valid guard zero write failed");
 require(VideoCore::dirty_calls==dirty_before+1,"guarded failures marked dirty");
}
std::printf("PASS guarded backing publication: no upgrade, lease retained, fail closed\n");
#ifdef _WIN32
VirtualFree(view,0,MEM_RELEASE);
#else
munmap(view,reserved);
#endif
std::printf("PASS backing write protection: %u cases\n",checks);return 0;
}catch(const std::exception&e){std::fprintf(stderr,"%s\n",e.what());return 2;}}
'''

def render(memory, header):
    diagnostics=''
    if 'common/executor_pattern_diag.h' in memory:


        for include in ('#include <android/log.h>', '#include <sys/prctl.h>', '#include <unistd.h>'):
            header=header.replace(include,'')
        diagnostics='#define __ANDROID__ 1\n#define ANDROID_LOG_WARN 5\n#define PR_GET_NAME 16\nstatic int prctl(int,...){return 0;}\nstatic int gettid(){return 1;}\nstatic int __android_log_print(int,const char*,const char*,...){return 0;}\n'+header
    return (TEMPLATE.replace('@DIAGNOSTICS@',diagnostics)
        .replace('@WRITE@',function(memory,'bool MemoryManager::TryWriteBacking(void*'))
        .replace('@IMPL@',function(memory,'bool MemoryManager::TryWriteBackingImpl('))
        .replace('@LOCKED@',function(memory,'bool MemoryManager::TryWriteBackingLocked('))
        .replace('@GUARDED@',function(memory,'bool MemoryManager::TryWriteBacking(const SnapshotReadGuard&')))

def execute(memory, header, work):
    command,env,msvc=compiler_command(); source=work/'test.cpp';exe=work/('test.exe' if os.name=='nt' else 'test')
    source.write_text(render(memory,header))
    flags=([str(source),f'/Fe:{exe}',f'/Fo:{work}/test.obj'] if msvc else [str(source),'-pthread','-o',str(exe)])
    build=subprocess.run(command+flags,cwd=work,env=env,capture_output=True,text=True,timeout=90)
    if build.returncode:raise AssertionError(build.stdout+build.stderr)
    return subprocess.run([str(exe)],cwd=work,capture_output=True,text=True,timeout=15)

class BackingWriteProtectionExecutionTests(unittest.TestCase):
    def test_retirement_write_uses_backing_without_reading_protected_view(self):
        with tempfile.TemporaryDirectory(prefix='lsx4-backing-write-') as directory:
            result=execute(MEMORY.read_text(),HEADER.read_text() if HEADER.exists() else '',Path(directory))
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('PASS backing write protection: 12 cases',result.stdout)
        self.assertIn('PASS guarded backing publication:',result.stdout)

if __name__=='__main__':unittest.main()

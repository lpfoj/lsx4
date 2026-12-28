"""Execute the exact idle callback bytes and the production bounded HLE backoff."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT/'funnel-arm/src/common/order_idle_yield_patch.h'


class OrderIdleYield(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_patch_identity_and_real_callback(self):
        self.execute(HEADER.read_text().replace('#pragma once', '') + r'''
#define NOMINMAX
#include <cassert>
#include <cstring>
#include <vector>
#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#endif
int main() {
 using namespace MemoryPatcher;
 constexpr size_t size=0x1670000;
 std::vector<uint8_t> image(size);
 std::copy(OrderIdleOriginal.begin(),OrderIdleOriginal.end(),image.begin()+OrderIdleOffset);
 std::copy(OrderIdleLoopOriginal.begin(),OrderIdleLoopOriginal.end(),image.begin()+OrderIdleLoopOffset);
 const auto original=image;
 auto make=[&](){return PrepareOrderIdleYieldPatch("CUSA00785","01.00","01.00",image);};
 auto patch=make(); assert(patch && original==image);
 for(size_t i=0;i<patch->size();++i)
   if((*patch)[i]!=OrderIdleOriginal[i]) assert(i>=12 && i<16);
 assert((*patch)[12]==16 && (*patch)[13]==0);
 for(size_t i=0;i<OrderIdleOriginal.size();++i) {
   image[OrderIdleOffset+i]^=0x80; assert(!make()); image[OrderIdleOffset+i]^=0x80;
 }
 for(size_t i=0;i<OrderIdleLoopOriginal.size();++i) {
   image[OrderIdleLoopOffset+i]^=0x80; assert(!make()); image[OrderIdleLoopOffset+i]^=0x80;
 }
 assert(!PrepareOrderIdleYieldPatch("CUSA01715","01.00","01.00",image));
 assert(!PrepareOrderIdleYieldPatch("CUSA00785","01.02","01.00",image));
 assert(!PrepareOrderIdleYieldPatch("CUSA00785","01.00","",image));
 assert(!PrepareOrderIdleYieldPatch("CUSA00785","01.00","01.00",{}));
 assert(!PrepareOrderIdleYieldPatch("CUSA00785","01.00","01.00",
        {image.data(),OrderIdleOffset+OrderIdleOriginal.size()-1}));
 std::copy(patch->begin(),patch->end(),image.begin()+OrderIdleOffset); assert(make());
#ifdef _WIN32
 auto* code=static_cast<uint8_t*>(VirtualAlloc(nullptr,size,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE));
 assert(code);
#else
 auto* code=static_cast<uint8_t*>(mmap(nullptr,size,PROT_READ|PROT_WRITE|PROT_EXEC,MAP_PRIVATE|MAP_ANONYMOUS,-1,0));
 assert(code!=MAP_FAILED);
#endif
 std::memcpy(code,image.data(),size);
 uint64_t current=7, calls=0;
 auto emit_abs=[&](size_t at,uint64_t value){std::memcpy(code+at,&value,8);};
 // Actual callback's two PLT destinations replaced by bounded in-process
 // oracles: pthread_self returns current; pthread_yield records one call.
 const uint8_t self[]={0x48,0xb8,0,0,0,0,0,0,0,0,0x48,0x8b,0x00,0xc3};
 std::memcpy(code+0xee1100,self,sizeof(self)); emit_abs(0xee1102,uint64_t(&current));
 const uint8_t yield[]={0x48,0xb8,0,0,0,0,0,0,0,0,0x48,0xff,0x00,0xc3};
 std::memcpy(code+0xee0f90,yield,sizeof(yield)); emit_abs(0xee0f92,uint64_t(&calls));
 emit_abs(0x166e9a8,99); // original RIP-relative main-thread exclusion
 uint8_t* entry=code+OrderIdleOffset;
#ifdef _WIN32
 const uint8_t wrapper[]={0x57,0x48,0x89,0xcf,0x48,0xb8,0,0,0,0,0,0,0,0,0xff,0xd0,0x5f,0xc3};
 std::memcpy(code,wrapper,sizeof(wrapper)); emit_abs(6,uint64_t(entry)); entry=code;
#endif
 auto callback=reinterpret_cast<void(*)(uint64_t*)>(entry);
 for(uint64_t n : {0ULL,1ULL,15ULL,16ULL,17ULL,1800ULL,1801ULL,UINT64_MAX}) {
   uint64_t counter=n; calls=0; callback(&counter);
   assert(calls==(n>=16)); assert(counter==(n>=16?0:n));
 }
 current=99;
 for(uint64_t n : {16ULL,1801ULL,UINT64_MAX}) {
   uint64_t counter=n; calls=0; callback(&counter);
   assert(calls==0 && counter==n); // main thread never sleeps/yields here
 }
 current=7;
 std::memcpy(code+OrderIdleOffset,OrderIdleOriginal.data(),OrderIdleOriginal.size());
 uint64_t counter=1800; calls=0; callback(&counter); assert(calls==0 && counter==1800);
 counter=1801; callback(&counter); assert(calls==1 && counter==0);
}
''')

    def test_actual_hle_only_verified_idle_context(self):
        source=(ROOT/'funnel-arm/src/core/libraries/kernel/threads/pthread.cpp').read_text()
        body=execution.block(source,'void PS4_SYSV_ABI posix_pthread_yield()')
        self.execute(HEADER.read_text().replace('#pragma once', '') + r'''
#include <cassert>
#include <cerrno>
#include <cstring>
#include <thread>
#include <time.h>
#define __ANDROID__ 1
#define PS4_SYSV_ABI
struct Thread {std::string_view name;};
Thread thread{"Task Kernel"}; Thread* g_curthread=&thread;
uint64_t actual=0x800890918; int rc=0; const char* context="<current-hle-boundary>";
int api(uint64_t* out,uint64_t*,uint64_t*,char*,size_t,char* name,size_t size) {
 *out=actual; std::strncpy(name,context,size-1); return rc;
}
auto executor_live_get_current_hle_call_site=&api;
unsigned sleeps=0;
int fake_sleep(const timespec* value,timespec* remain) {
 assert(value->tv_sec==0 && value->tv_nsec==100000 && !remain);
 ++sleeps; errno=EINTR; return -1;
}
#define nanosleep fake_sleep
''' + body + r'''
int main() {
 auto& verified=MemoryPatcher::order_idle_yield_verified_return;
 auto rejected=[&](){unsigned n=sleeps;posix_pthread_yield();assert(sleeps==n);};
 rejected(); verified.store(actual);
 errno=EDOM; posix_pthread_yield(); assert(sleeps==1 && errno==EDOM); // no EINTR retry
 actual++; rejected(); actual--;
 rc=-1; rejected(); rc=0;
 context="history"; rejected(); context="<current-hle-boundary>";
 thread.name="Main"; rejected(); thread.name="Task Kernel";
 g_curthread=nullptr; rejected(); g_curthread=&thread;
 executor_live_get_current_hle_call_site=nullptr; rejected(); executor_live_get_current_hle_call_site=&api;
 verified.store(0); rejected();
}
''')

    def test_opt_in_ps4_and_no_queue_or_default_change(self):
        source=(ROOT/'funnel-arm/src/common/memory_patcher.cpp').read_text()
        area=source.split('order_idle_yield_verified_return.store(0',1)[1].split('const bool order_720',1)[0]
        self.assertIn('run-enable-order-idle-yield-backoff',area)
        self.assertIn('patch && ExecutorWriteSimplePatch',area)
        self.assertIn('if (applied)',area)
        self.assertEqual(area.count('ExecutorWriteSimplePatch('),1)
        prefix=source.split('order_idle_yield_verified_return.store(0',1)[0]
        self.assertTrue(prefix.rstrip().endswith('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)'))
        body=execution.block((ROOT/'funnel-arm/src/core/libraries/kernel/threads/pthread.cpp').read_text(),
                             'void PS4_SYSV_ABI posix_pthread_yield()')
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)',body)
        self.assertIn('#endif\n    std::this_thread::yield();',body)
        self.assertNotIn('run-enable-order-idle-yield-backoff',
                         (ROOT/'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text())


if __name__=='__main__': unittest.main()

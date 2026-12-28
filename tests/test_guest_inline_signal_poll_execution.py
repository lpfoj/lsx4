"""Execute production x86 inline HLE prefixes against a deferred-signal witness.

The canonical pending-set writers are extracted unchanged. The HLE body records
original ABI arguments; only page constants and the host-call wrapper are synthetic.
"""
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
STUBS = ROOT / 'funnel-arm/src/core/aerolib/stubs.cpp'
MUTEX = ROOT / 'funnel-arm/src/core/libraries/kernel/threads/mutex.cpp'

def function(source, signature):
    start = source.index(signature)
    cursor = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[cursor] == '{') - (source[cursor] == '}')
        cursor += 1
    return source[start:cursor]

TEMPLATE = r'''

#define NOMINMAX
#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#endif
#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
#include <string_view>
#include <stdexcept>
#include <unordered_set>
#include <vector>
#include "core/libraries/kernel/guest_time_page.h"
using u8=std::uint8_t;using u32=std::uint32_t;using u64=std::uint64_t;
#define ANDROID_LOG_INFO 4
static int __android_log_print(int,const char*,const char*,...){return 0;}
static void require(bool ok,const char* why){if(!ok)throw std::runtime_error(why);}
@ENUM@
struct Pthread{std::atomic<u32>fex_hle_atomic_flags{0};bool fex_hle_sigusr1_pending{};};
static std::unordered_set<Pthread*>g_mono_suspend_pending_sigusr1;
static bool atomic_mode=false;
static bool ExecutorFexHleAtomicStateEnabled(){return atomic_mode;}
static constexpr u32 FexHleSigusr1PendingBit=1;
alignas(64) static std::atomic<u32> g_guest_inline_hle_poll_required{0};
extern "C" u64 executor_live_guest_inline_hle_poll_address(){return reinterpret_cast<u64>(&g_guest_inline_hle_poll_required);}
@SET@
@CLEAR@
namespace Libraries::Kernel::Dev{
static GuestTimePage::Page page{};
static u64 GetGuestTimePageAddress(){return reinterpret_cast<u64>(&page);}
static bool ArchitecturalTscEnabled(){return false;}
}
namespace MemoryPatcher { static std::string_view g_game_serial{}; }
namespace Common {
static bool small_copy=false;
static bool TitleScopedOptimizationMarkerEnabled(std::string_view marker){
 require(marker=="run-enable-native-small-memcpy","unexpected optimization marker");
 return small_copy;
}
}
static std::atomic<u32>g_guest_inline_time_stub_logs{0};
@COPY_LIMIT@
@EMITTER@
struct Capture{u64 rdi,rsi,rdx,count;};
static Capture capture{};
constexpr u64 sentinel=0x5afec0de9b113355;
static u8* code{};static u8* wrapper{};
static void init_code(){
#ifdef _WIN32
 code=static_cast<u8*>(VirtualAlloc(nullptr,8192,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE));
 require(code!=nullptr,"VirtualAlloc");wrapper=code+4096;
#else
 code=static_cast<u8*>(mmap(nullptr,8192,PROT_READ|PROT_WRITE|PROT_EXEC,MAP_PRIVATE|MAP_ANONYMOUS,-1,0));
 require(code!=MAP_FAILED,"mmap");wrapper=code+4096;
#endif
 // Windows x64 call -> SysV guest argument registers. Preserve Windows nonvolatiles.
 std::vector<u8>w={0x57,0x56,0x48,0x89,0xcf,0x48,0x89,0xd6,0x4c,0x89,0xc2,0x48,0x83,0xec,0x28,0x48,0xb8};
 u64 target=reinterpret_cast<u64>(code);for(int b=0;b<8;++b)w.push_back(u8(target>>(b*8)));
 for(u8 x:{0xff,0xd0,0x48,0x83,0xc4,0x28,0x5e,0x5f,0xc3})w.push_back(x);
#ifdef _WIN32
 std::memcpy(wrapper,w.data(),w.size());
#else
 wrapper=code; // Host already uses the guest SysV register convention.
#endif
}
static void emit(GuestInlineTimeKind kind){
 std::memset(code,0xcc,4096);std::size_t cursor=0;std::vector<std::size_t> rel;
 EmitGuestInlineTimePrefix(code,cursor,kind,rel,"test",0);
 auto body=cursor;auto byte=[&](u8 v){code[cursor++]=v;};auto q=[&](u64 v){for(int i=0;i<8;++i)byte(u8(v>>(i*8)));};
 // A side-effecting ordinary-body witness records every original SysV argument.
 byte(0x49);byte(0xba);q(reinterpret_cast<u64>(&capture));
 for(u8 v:{0x49,0x89,0x3a,0x49,0x89,0x72,0x08,0x49,0x89,0x52,0x10,0x49,0xff,0x42,0x18,0x48,0xb8})byte(v);
 q(sentinel);byte(0xc3);
 for(auto pos:rel){std::int32_t delta=std::int32_t(body-(pos+4));std::memcpy(code+pos,&delta,4);}
#ifdef _WIN32
 FlushInstructionCache(GetCurrentProcess(),code,8192);
#else
 __builtin___clear_cache(reinterpret_cast<char*>(code),reinterpret_cast<char*>(code+8192));
#endif
}
static u64 call(u64 a,u64 b,u64 n){return reinterpret_cast<u64(*)(u64,u64,u64)>(wrapper)(a,b,n);}
static void mark(Pthread*p){g_mono_suspend_pending_sigusr1.insert(p);SetFexHleSigusr1PendingLocked(p);}
static void consume(Pthread*p){g_mono_suspend_pending_sigusr1.erase(p);ClearFexHleSigusr1PendingLocked(p);}
int main(){try{
 Common::small_copy=std::getenv("LSX4_TEST_SMALL_MEMCPY")!=nullptr;
 require(GuestInlineMemcpyLimit()==4096,"pre-title default must not cache experiment off");
 MemoryPatcher::g_game_serial="CUSA00785";
 const u64 copy_limit=GuestInlineMemcpyLimit();
 require(copy_limit==(Common::small_copy?64u:4096u),"title opt-in threshold");
 init_code();Libraries::Kernel::Dev::page.tsc_frequency=19200000;
 Pthread first,second;
 // Negative witness: the previous small memset never crosses the HLE boundary.
 std::array<u8,4100>dst{},src{};for(size_t i=0;i<src.size();++i)src[i]=u8(i*13+1);
 g_guest_inline_hle_poll_required.store(1);emit(GuestInlineTimeKind::Memset);
 if(call(reinterpret_cast<u64>(dst.data()+2),0xa5,64)!=sentinel){std::puts("NEGATIVE: pending signal bypassed by emitted memset");return 23;}
 unsigned checks=1;
 for(unsigned k=1;k<=8;++k){emit(static_cast<GuestInlineTimeKind>(k));capture={};
  require(call(1,2,64)==sentinel,"pending did not enter ordinary HLE body");
  require(capture.rdi==1&&capture.rsi==2&&capture.rdx==64&&capture.count==1,"fallback argument or delivery witness changed");++checks;
 }
 // Canonical-set coalescing, peer retention, consume, and follow-up publication.
 for(bool mode:{false,true}){atomic_mode=mode;g_guest_inline_hle_poll_required.store(0);
  mark(&first);mark(&first);mark(&second);require(g_guest_inline_hle_poll_required.load()==1,"mark hint");
  consume(&first);require(g_guest_inline_hle_poll_required.load()==1,"peer hidden");
  consume(&second);require(g_guest_inline_hle_poll_required.load()==0,"hint stuck after cohort drain");
  mark(&first);consume(&first);mark(&first);require(g_guest_inline_hle_poll_required.load()==1,"requeue hidden");consume(&first);checks+=4;
 }
 // Zero hint retains the exact operations, canaries, original destination result,
 // and large-copy fallback. No time/TLS or signal dispatch is mocked here.
 for(auto kind:{GuestInlineTimeKind::Memcpy,GuestInlineTimeKind::Memset}){
  emit(kind);for(u64 n:{0ull,1ull,64ull,65ull,4096ull,4097ull}){
   dst.fill(0x7e);capture={};auto a=reinterpret_cast<u64>(dst.data()+2);auto b=kind==GuestInlineTimeKind::Memcpy?reinterpret_cast<u64>(src.data()+2):0xa5;
   auto result=call(a,b,n);
   const u64 limit=kind==GuestInlineTimeKind::Memcpy?copy_limit:4096;
   if(n>limit){require(result==sentinel&&capture.rdi==a&&capture.rsi==b&&capture.rdx==n&&capture.count==1,"large fallback args");require(dst[2]==0x7e,"large copied before fallback");}
   else{require(result==a&&capture.count==0,"fast path disabled without pending signal");for(u64 i=0;i<n;++i)require(dst[2+i]==(kind==GuestInlineTimeKind::Memcpy?src[2+i]:0xa5),"memory byte mismatch");require(dst[0]==0x7e&&dst[1]==0x7e&&dst[2+n]==0x7e,"memory boundary");}++checks;
  }
 }
 std::printf("PASS actual emitted x86 poll: %u cases; eight families drain; zero-hint memory fast paths retained\n",checks);return 0;
}catch(const std::exception&e){std::fprintf(stderr,"FAIL %s\n",e.what());return 1;}}

'''

class GuestInlineSignalPollExecutionTests(unittest.TestCase):
    def test_pending_signal_admission_and_memory_fast_paths(self):
        if platform.machine().lower() not in ('amd64', 'x86_64'):
            self.skipTest('Generated x86-64 code requires an x86-64 host')
        stubs, mutex = STUBS.read_text(), MUTEX.read_text()
        enum = stubs[stubs.index('enum class GuestInlineTimeKind :'):
                     stubs.index('static GuestInlineTimeKind GuestInlineTimeKindFromCode')]
        cpp = TEMPLATE.replace('@ENUM@', enum)
        for token, source, signature in (
            ('@COPY_LIMIT@', stubs, 'static u32 GuestInlineMemcpyLimit()'),
            ('@EMITTER@', stubs, 'static void EmitGuestInlineTimePrefix('),
            ('@SET@', mutex, 'static void SetFexHleSigusr1PendingLocked('),
            ('@CLEAR@', mutex, 'static void ClearFexHleSigusr1PendingLocked('),
        ):
            cpp = cpp.replace(token, function(source, signature))
        command, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-inline-poll-') as directory:
            work = Path(directory)
            source, exe = work / 'test.cpp', work / ('test.exe' if os.name == 'nt' else 'test')
            source.write_text(cpp)
            include = ROOT / 'funnel-arm/src'
            flags = ([f'/I{include}', str(source), f'/Fe:{exe}', f'/Fo:{work}/test.obj'] if msvc
                     else ['-I' + str(include), str(source), '-o', str(exe)])
            build = subprocess.run(command + flags, env=env, cwd=work, capture_output=True,
                                   text=True, timeout=90)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            for small_copy in (False, True):
                run_env = os.environ.copy()
                run_env.pop('LSX4_TEST_SMALL_MEMCPY', None)
                if small_copy:
                    run_env['LSX4_TEST_SMALL_MEMCPY'] = '1'
                run = subprocess.run([str(exe)], cwd=work, env=run_env,
                                     capture_output=True, text=True, timeout=15)
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertIn('PASS actual emitted x86 poll: 29 cases', run.stdout)

    def test_small_copy_route_keeps_memory_contract_and_ps5_default(self):
        source = STUBS.read_text()
        self.assertIn('#if !defined(LSX4_PS5_DESKTOP_PATH)\nstatic u32 GuestInlineMemcpyLimit()', source)
        policy = function(source, 'static u32 GuestInlineMemcpyLimit()')
        self.assertIn('TitleScopedOptimizationMarkerEnabled(', policy)
        self.assertNotIn('CUSA00785', policy)
        body = function(source, 'u64 ExecutorLibcMemcpy(')
        calls = ('PrepareBulkGuestRead(src, size)', 'PrepareBulkGuestWrite(dest, size)',
                 'EnterBulkGuestWrite(dest, size)', 'BeginBulkGuestWrite(bulk_write_state, dest, size)',
                 'std::memcpy(', 'LeaveBulkGuestWrite(dest, size)', 'EndBulkGuestWrite(bulk_write_state)')
        positions = [body.index(call) for call in calls]
        self.assertEqual(positions, sorted(positions))
        memcpy = function(source, 'static void EmitGuestInlineTimePrefix(').split(
            'case GuestInlineTimeKind::Memcpy:', 1)[1].split('case GuestInlineTimeKind::Memset:', 1)[0]
        self.assertIn('#else\n        emit({0x48, 0x81, 0xfa, 0x00, 0x10, 0x00, 0x00})', memcpy)

    def test_every_canonical_pending_mutation_updates_the_hint(self):
        source = MUTEX.read_text()
        mutations = list(re.finditer(r'g_mono_suspend_pending_sigusr1[.](insert|erase)\([^;]+;', source))
        self.assertTrue(mutations)
        for mutation in mutations:
            publisher = 'SetFexHleSigusr1PendingLocked' if mutation[1] == 'insert' else 'ClearFexHleSigusr1PendingLocked'
            self.assertIn(publisher, source[mutation.end():mutation.end() + 100])
        self.assertNotRegex(source, r'g_mono_suspend_pending_sigusr1[.](clear|swap|extract)\(')

if __name__ == '__main__':
    unittest.main()

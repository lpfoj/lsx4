"""Execute current callback scratch read authority and the full optional extension chain.

The guest ABI decoder, invoker, native reader, bridge scope/read function and
adapter/loader forwarding execute actual production source. Only VMA/range,
thread-record binding and lifecycle publication boundaries are instrumented.
"""
from pathlib import Path
import subprocess,tempfile,unittest
from tests.test_pthread_cond_deadline_execution import compiler_command
ROOT=Path(__file__).resolve().parents[1]

def function(text,signature):
    begin=text.index(signature);i=text.index('{',begin)+1;depth=1
    while depth:
        depth+=(text[i]=='{')-(text[i]=='}');i+=1
    return text[begin:i]

TEMPLATE = r'''
#include <array>
#include <atomic>
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <thread>
#if defined(_MSC_VER) && !defined(__clang__)
#define __attribute__(x)
#define __PRETTY_FUNCTION__ __FUNCSIG__
#endif
#define __ANDROID__ 1
#include "core/aerolib/hle_abi.h"
#include "executor/fex_backend_abi_v3.h"
#include "deferred_signal_protocol.h"
static void require(bool v,const char* why) { if(!v) throw std::runtime_error(why); }
struct Span {uint64_t begin{},size{};};
static Span vma{},registered{},active_slot{},pool{};
@@RANGE@@
static bool contains(Span s,uint64_t a,size_t n) {return JitRangeContained(a,n,s.begin,s.size);}
uint64_t JitCanonicalHostPointer(uint64_t a) {return a;}
namespace Core::Memory {
struct Model {bool IsReadableMapping(uint64_t a,size_t n){return contains(vma,a,n);}};
Model* TryInstance(){static Model model;return &model;}
}
namespace Lsx4::Translation {
bool ReadProcessGuestMemory(uint64_t a,void* d,size_t n){std::memmove(d,reinterpret_cast<void*>(a),n);return true;}
bool ReadProcessGuestMemoryWithFaultDispatch(uint64_t a,void* d,size_t n){return ReadProcessGuestMemory(a,d,n);}
}
bool TryReadActiveHleGuestStackLease(uint64_t a,void* d,size_t n){return contains(active_slot,a,n)&&Lsx4::Translation::ReadProcessGuestMemory(a,d,n);}
bool TryReadExternalGuestMutableRange(uint64_t a,void* d,size_t n){return contains(pool,a,n)&&Lsx4::Translation::ReadProcessGuestMemory(a,d,n);}
bool IsJitRegisteredGuestRange(uint64_t a,size_t n){return contains(registered,a,n);}
struct Runtime {};
struct ThreadRecord {
 void* thread{this};std::atomic<bool> active{true},finalized{false};
 std::atomic<uint64_t> bound_tid{13},context_epoch{1};bool controlled_failure{},nonlocal_pending{};
 void* scratch_allocation{};size_t scratch_allocation_size{};uint64_t scratch_base{},scratch_size{};
};
struct ThreadBinding {Runtime* runtime{};ThreadRecord* record{};uint32_t thunk_depth{1};};
thread_local ThreadBinding g_thread_binding{};
constexpr int OK=0,INVALID_ARGUMENT=-1,INVALID_STATE=-2;
thread_local uint64_t current_tid=13;
uint64_t CurrentTid(){return current_tid;}
ThreadRecord* CurrentRecord(Runtime* runtime,const void*,bool require_thread){
 auto* r=g_thread_binding.runtime==runtime?g_thread_binding.record:nullptr;
 return r!=nullptr&&(!require_thread||r->thread!=nullptr)?r:nullptr;
}
static Runtime runtime{};



// Candidate only. No new persistent registrations or outward raw scratch pointer.
@@SCOPE@@

// Instrument only publication/lifecycle boundaries; forwarding functions below
// are unchanged production source. Atomics model the acquire reads used on ARM64.
using BridgeReadFn=int32_t(*)(void*,uint64_t,void*,uint64_t);
struct AdapterState {
 void* runtime{&::runtime};
 BridgeReadFn read_callback_scratch{&ReadCurrentCallbackScratchMemory};
};
static AdapterState g_state{};
static std::atomic<uint32_t> lifecycle{LSX4_FEX_LIFECYCLE_ACTIVE};
uint32_t LoadLifecycle(){return lifecycle.load(std::memory_order_acquire);}
#if defined(_MSC_VER) && !defined(__clang__)
constexpr int __ATOMIC_ACQUIRE=2;
template<typename T>T __atomic_load_n(const T* value,int){return std::atomic_ref<T>(*const_cast<T*>(value)).load(std::memory_order_acquire);}
#endif
@@ADAPTER@@
namespace Executor::Fex {
using ReadCallbackScratchFn=std::int32_t(*)(std::uint64_t,void*,std::uint64_t) noexcept;
std::atomic<void*> g_signal_safe_active_api{&::runtime};
std::atomic<ReadCallbackScratchFn> g_read_callback_scratch{&lsx4_fex_backend_read_callback_scratch_v1};
@@LOADER@@
}
@@READER@@
extern "C" bool ExecutorJitReadGuestBytes(uint64_t a,void* d,size_t n){
 return CandidateReadGuestBytes(a,d,n);
}

extern "C" bool ExecutorJitWriteGuestBytes(uint64_t, const void*,size_t){return false;}

namespace Core::AeroLib {
@@INVOKER@@
}

using namespace Core::AeroLib;
static int calls{};
static const char kName[]="bootstrap-test";
static int Target(void** out,uint64_t len,int prot,int flags,int64_t phys,uint64_t align,const char* name){
 ++calls;require(*out==nullptr,"output pointer decoded");require(len==0x1c000000,"length decoded");
 require(prot==2&&flags==0&&phys==0&&align==0x200000,"GPRs exact");require(name==kName,"argument7 exact");
 *out=reinterpret_cast<void*>(0x400000000ull);return -123;
}
static int SixTarget(uint64_t a,uint64_t b,uint64_t c,uint64_t d,uint64_t e,uint64_t f){
 require(a+b+c+d+e+f==21,"six regs");return 7;
}
int main(){
 alignas(4096) static std::array<uint8_t,0x42000> allocation{};
 ThreadRecord owner{};owner.scratch_allocation=allocation.data();owner.scratch_allocation_size=allocation.size();
 owner.scratch_base=reinterpret_cast<uint64_t>(allocation.data()+4096);owner.scratch_size=0x40000;
 g_thread_binding={&runtime,&owner,1};
 // Actual bridge standalone layout, with enough frame space for arguments.
 uint64_t rsp=(owner.scratch_base+owner.scratch_size-8)-0x140;
 uint64_t name=reinterpret_cast<uint64_t>(kName);std::memcpy(reinterpret_cast<void*>(rsp+8),&name,8);
 void* output=nullptr;AndroidX64HleRawCall call{};call.native_function=reinterpret_cast<uint64_t>(&Target);
 call.guest_rsp=rsp;call.gpr={reinterpret_cast<uint64_t>(&output),0x1c000000,2,0,0,0x200000};
 constexpr auto descriptor=HleAbiDetail::MakeDescriptor<decltype(&Target)>();
 static_assert(descriptor.supported&&descriptor.argument_count==7&&descriptor.gpr_argument_count==6&&descriptor.stack_argument_bytes==8);
 AndroidX64HleRawResult result{};
 require(!InvokeAndroidX64HleTypedTargetResolved(descriptor,call,&result)&&calls==0,"unscoped callback storage rejected before native target");
 std::cout<<"NO AUTHORITY: owned private callback stack rejected; native target calls=0\n";
 // Existing guest VMA path is a positive control using identical ABI bytes.
 vma={owner.scratch_base,owner.scratch_size};
 require(InvokeAndroidX64HleTypedTargetResolved(descriptor,call,&result)&&calls==1&&static_cast<int32_t>(result.rax)==-123,"guest VMA success and native error preserved");
 vma={};output=nullptr;
 require(!InvokeAndroidX64HleTypedTargetResolved(descriptor,call,&result)&&calls==1,"HLE depth without live callback grants no scratch authority");
 {
 ScopedCallbackScratchReadAuthority callback_scope(&runtime,&owner,rsp);
 require(InvokeAndroidX64HleTypedTargetResolved(descriptor,call,&result)&&calls==2&&static_cast<int32_t>(result.rax)==-123,"candidate copies owned argument7");
 // Bound current callback storage remains stable; no memory authority is granted
 // for another record, a completed callback, an unbound record or either guard.
 uint64_t dest=0xaabbccdd;
 auto reject=[&](uint64_t a,uint64_t n){require(ReadCurrentCallbackScratchMemory(&runtime,a,&dest,n)!=OK&&dest==0xaabbccdd,"negative ownership or range preserves destination");};
 reject(owner.scratch_base-1,1);reject(owner.scratch_base+owner.scratch_size,1);
 reject(owner.scratch_base+owner.scratch_size-4,8);reject(UINT64_MAX-3,8);reject(owner.scratch_base,0);
 owner.active=false;reject(rsp+8,8);owner.active=true;
 owner.bound_tid=14;reject(rsp+8,8);owner.bound_tid=13;
 owner.finalized=true;reject(rsp+8,8);owner.finalized=false;
 owner.controlled_failure=true;reject(rsp+8,8);owner.controlled_failure=false;
 owner.nonlocal_pending=true;reject(rsp+8,8);owner.nonlocal_pending=false;
 g_thread_binding.thunk_depth=0;reject(rsp+8,8);g_thread_binding.thunk_depth=1;
 Runtime other{};g_thread_binding.runtime=&other;reject(rsp+8,8);g_thread_binding.runtime=&runtime;
 auto saved=owner.scratch_allocation;owner.scratch_allocation=nullptr;reject(rsp+8,8);owner.scratch_allocation=saved;
 auto oldsize=owner.scratch_allocation_size;owner.scratch_allocation_size=1;reject(rsp+8,8);owner.scratch_allocation_size=oldsize;
 auto oldbase=owner.scratch_base;owner.scratch_base=UINT64_MAX-1;reject(rsp+8,8);owner.scratch_base=oldbase;
 ThreadRecord other_owner{};g_thread_binding.record=&other_owner;reject(rsp+8,8);g_thread_binding.record=&owner;
 auto oldepoch=owner.context_epoch.load();owner.context_epoch=oldepoch+1;reject(rsp+8,8);owner.context_epoch=oldepoch;
 require(ReadCurrentCallbackScratchMemory(&runtime,rsp+8,nullptr,8)!=OK,"null destination");
 // Unregistered unrelated host memory is rejected; no catch-all host-stack rule.
 uint64_t unrelated=1;reject(reinterpret_cast<uint64_t>(&unrelated),8);
 // Expired/rebound authority cannot be reused: every read revalidates current record.
 g_thread_binding.record=nullptr;reject(rsp+8,8);g_thread_binding.record=&owner;
 // Nested callbacks retain suspended outer stack ownership and restore it.
 require(g_callback_scratch_read_authority.depth==1,"outer callback authority");
 {
   ScopedCallbackScratchReadAuthority nested(&runtime,&owner,rsp-256);
   require(g_callback_scratch_read_authority.depth==2,"nested callback depth");
   require(ReadCurrentCallbackScratchMemory(&runtime,rsp+8,&dest,8)==OK&&dest==name,"nested can read live outer argument");dest=0xaabbccdd;
   {
     ScopedCallbackScratchReadAuthority foreign(&other,&other_owner,rsp);
     reject(rsp+8,8);
   }
   require(g_callback_scratch_read_authority.depth==2,"foreign nested revokes then restores");
 }
 require(g_callback_scratch_read_authority.depth==1,"nested restores outer callback");
 // Another OS thread never inherits thread-local authority, even with a copied binding.
 std::thread worker([&]{current_tid=14;g_thread_binding={&runtime,&owner,1};uint64_t d=0;
   require(ReadCurrentCallbackScratchMemory(&runtime,rsp+8,&d,8)!=OK&&d==0,"foreign thread rejected");});worker.join();
 // No stale scope can be restored after a non-local guest context replacement.
 {
   ScopedCallbackScratchReadAuthority nested(&runtime,&owner,rsp-256);
   owner.context_epoch.fetch_add(1);
   reject(rsp+8,8);
 }
 reject(rsp+8,8);
 }
 require(g_callback_scratch_read_authority.depth==0,"callback return revokes authority");
 uint64_t stale_dest=0;
 require(ReadCurrentCallbackScratchMemory(&runtime,rsp+8,&stale_dest,8)!=OK,"subsequent ordinary HLE cannot read old callback stack");
 {
   // New callback/epoch can obtain its own authority, not reuse the old cookie.
   ScopedCallbackScratchReadAuthority new_callback(&runtime,&owner,rsp);
   require(ReadCurrentCallbackScratchMemory(&runtime,rsp+8,&stale_dest,8)==OK&&stale_dest==name,"new callback gets new authority");
 }
 // Existing 6-register calls need no stack read at all, even with invalid RSP.
 call={};call.native_function=reinterpret_cast<uint64_t>(&SixTarget);call.gpr={1,2,3,4,5,6};
 constexpr auto six=HleAbiDetail::MakeDescriptor<decltype(&SixTarget)>();
 require(InvokeAndroidX64HleTypedTargetResolved(six,call,&result)&&result.rax==7,"six register ABI unchanged");
 // Overflow and unavailable read fail before native target, exactly as before.
 call.native_function=reinterpret_cast<uint64_t>(&Target);call.guest_rsp=UINT64_MAX-3;
 require(!InvokeAndroidX64HleTypedTargetResolved(descriptor,call,&result)&&calls==2,"overflow fails closed");

 {
   ScopedCallbackScratchReadAuthority current(&runtime,&owner,rsp);
   uint64_t d=0;
   auto blocked=[&]{d=0;require(!CandidateReadGuestBytes(rsp+8,&d,8)&&d==0,"unavailable layer fails closed");};
   Executor::Fex::g_signal_safe_active_api=nullptr;blocked();Executor::Fex::g_signal_safe_active_api=&runtime;
   Executor::Fex::g_read_callback_scratch=nullptr;blocked();Executor::Fex::g_read_callback_scratch=&lsx4_fex_backend_read_callback_scratch_v1;
   lifecycle=0;blocked();lifecycle=LSX4_FEX_LIFECYCLE_ACTIVE;
   g_state.runtime=nullptr;blocked();g_state.runtime=&runtime;
   g_state.read_callback_scratch=nullptr;blocked();g_state.read_callback_scratch=&ReadCurrentCallbackScratchMemory;
   require(CandidateReadGuestBytes(rsp+8,&d,8)&&d==name,"complete extension chain copies exact bytes");
   require(!CandidateReadGuestBytes(rsp+8,nullptr,8),"chain null output");
 }
 try {
   ScopedCallbackScratchReadAuthority unwind(&runtime,&owner,rsp);
   throw std::runtime_error("controlled host unwind");
 } catch(const std::runtime_error&) {}
 require(g_callback_scratch_read_authority.depth==0,"exception unwinds authority");
 auto terminal_callback=[&](bool nonlocal){
   ScopedCallbackScratchReadAuthority terminal(&runtime,&owner,rsp);
   if(nonlocal)owner.nonlocal_pending=true;else owner.controlled_failure=true;
   // The actual RunGuestCallback terminal checks return while scope is live.
   if(owner.controlled_failure)return LSX4_FEX_STATUS_BACKEND_FAILURE;
   if(owner.nonlocal_pending)return LSX4_FEX_STATUS_INVALID_STATE;
   return LSX4_FEX_STATUS_OK;
 };
 require(terminal_callback(false)==LSX4_FEX_STATUS_BACKEND_FAILURE,"fatal controlled return");
 require(g_callback_scratch_read_authority.depth==0,"fatal controlled return revokes scope");
 owner.controlled_failure=false;
 require(terminal_callback(true)==LSX4_FEX_STATUS_INVALID_STATE,"nonlocal return");
 require(g_callback_scratch_read_authority.depth==0,"nonlocal return revokes scope");
 owner.nonlocal_pending=false;
 {
   ScopedCallbackScratchReadAuthority ordinary(&runtime,&owner,reinterpret_cast<uint64_t>(&stale_dest));
   require(g_callback_scratch_read_authority.depth==0,"ordinary guest callback stack cannot mint scratch authority");
 }
 std::cout<<"FORWARDING PASS: exact candidate native -> loader -> adapter -> owned scratch, both absent exports, inactive host/adapter, absent runtime, exception unwind, no mint from ordinary callback\n";
 std::cout<<"CALLBACK SCOPE PASS: 7-arg return/error, 6-GPR control, exact owned range, guards, foreign/inactive/finalized/nonlocal/stale authority, nested scope, epoch revocation, real foreign OS thread and overflow negatives\n";
}
'''

def run_execution(source_root):
    native=(source_root/'src/executor/native_runtime_api.cpp').read_text()

    stubs=(ROOT/'funnel-arm/src/core/aerolib/stubs.cpp').read_text()
    bridge=(source_root/'build/l65/adapter-source/src/fex_context_bridge.cpp').read_text()
    adapter=(source_root/'build/l65/adapter-source/src/adapter.cpp').read_text()
    loader=(source_root/'src/executor/fex_backend_loader.cpp').read_text()
    scope=bridge.split('struct CallbackScratchReadAuthority {',1)[1].split('void ResetCallRetShadowStack(ThreadRecord *record);',1)[0]
    scope='struct CallbackScratchReadAuthority {'+scope
    callback=function(bridge,'int32_t RunGuestCallback(')
    assert callback.index('} activity_guard')<callback.index('ScopedCallbackScratchReadAuthority scratch_read_scope')<callback.index('ExecuteGuestCallbackWithSignalResume(')
    assert callback.index('state.gregs[FEXCore::X86State::REG_RSP] = rsp;')<callback.index('ScopedCallbackScratchReadAuthority scratch_read_scope')
    assert 'if (record->controlled_failure)' in callback and 'record->nonlocal_pending ||' in callback
    cpp=TEMPLATE
    replacements={
        '@@SCOPE@@':scope,
        '@@RANGE@@':function(native,'bool JitRangeContained('),
        '@@ADAPTER@@':function(adapter,'extern "C" __attribute__((visibility("default"))) int32_t\nlsx4_fex_backend_read_callback_scratch_v1('),
        '@@LOADER@@':function(loader,'bool ReadCurrentCallbackScratch('),
        '@@READER@@':function(native,'extern "C" bool ExecutorJitReadGuestBytes(').replace('ExecutorJitReadGuestBytes(','CandidateReadGuestBytes(',1),
        '@@INVOKER@@':function(stubs,'bool InvokeAndroidX64HleTypedTargetResolved('),
    }
    for token,value in replacements.items():
        assert cpp.count(token)==1,token
        cpp=cpp.replace(token,value)
    with tempfile.TemporaryDirectory(prefix='lsx4-callback-read-') as tmp:
        tmp=Path(tmp);source=tmp/'callback.cpp';binary=tmp/'callback.exe';source.write_text(cpp)
        command,env,msvc=compiler_command()
        includes=[ROOT/'funnel-arm/src',ROOT/'src',ROOT/'build/l65/adapter-source/src']
        flags=([*[f'/I{x}'for x in includes],str(source),f'/Fe:{binary}'] if msvc else [*[f'-I{x}'for x in includes],str(source),'-o',str(binary)])
        build=subprocess.run(command+flags,cwd=tmp,env=env,text=True,capture_output=True,timeout=60)
        assert build.returncode==0,build.stdout+build.stderr
        run=subprocess.run([str(binary)],cwd=tmp,env=env,text=True,capture_output=True,timeout=20)
        assert run.returncode==0,run.stdout+run.stderr
        return run.stdout

class CallbackScratchReadExecutionTests(unittest.TestCase):
    def test_current_callback_authority_and_optional_forwarding(self):
        output=run_execution(ROOT)
        self.assertIn('CALLBACK SCOPE PASS:',output)
        self.assertIn('FORWARDING PASS:',output)

if __name__=='__main__':unittest.main()

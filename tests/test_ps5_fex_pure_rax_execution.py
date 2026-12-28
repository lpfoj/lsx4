"""Execute the PS5 binding classifier, production callback and boundary refusals."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
HEADER = ROOT / 'src/executor/ps5_desktop/fex_pure_rax_hle.h'


class Ps5FexPureRax(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def source(self):
        return r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <unordered_map>
#include <utility>
#include "''' + HEADER.as_posix() + r'''"
constexpr unsigned LSX4_FEX_HLE_GPR_ARGUMENT_COUNT=6;
enum class Ps5GuestCpuBackend {Current,FexExperimental};
struct Binding {std::string symbol;std::uint64_t native_function=~0ull;};
struct Runtime {
 std::mutex mutex;std::unordered_map<std::uint64_t,Binding> hle_bindings;
 std::atomic<bool> shutdown_requested{};
 struct Mappings {std::atomic<std::uint64_t> generation{7};
  std::uint64_t ExecutableGeneration(){return generation.load();}} mappings;
} g_runtime;
std::atomic<std::uint64_t> g_hle_binding_generation{1};
std::atomic<std::uint64_t> g_ps5_fex_published_executable_mapping_generation{7};
std::atomic<Ps5GuestCpuBackend> g_effective_guest_cpu_backend{Ps5GuestCpuBackend::FexExperimental};
std::atomic<bool> g_runtime_pause_requested{},g_hle_counts_enabled{};
std::atomic<unsigned> g_guest_pending_exception_threads{};
thread_local std::uint64_t g_current_guest_thread_handle=55;
thread_local int g_guest_run_depth=1;
thread_local const void* g_current_hle_request{};
thread_local bool g_guest_exception_delivering{};
thread_local struct Exit {bool requested{};} g_ps5_fex_guest_exit_request;
bool trace{},fault_probe{};
bool Ps5TraceHleEnabled(){return trace;}
bool Ps5DiagnosticFaultProbeEnabled(){return fault_probe;}
const auto g_ps5_process_start=std::chrono::steady_clock::now();
unsigned self_calls{};bool fail_self{};
std::uint64_t CurrentGuestPthreadHandle(){if(fail_self)throw std::runtime_error("lock failure");++self_calls;return 0x7fff0000ab00ull;}
void bind(std::uint64_t thunk,std::string nid){
 std::lock_guard lock{g_runtime.mutex};g_runtime.hle_bindings[thunk]={std::move(nid)};
 ++g_hle_binding_generation;
}
''' + execution.block(SOURCE, 'Lsx4::Ps5Desktop::FexPureRaxHle ResolvePs5FexPureRaxHle(') + '\n' + \
            execution.block(SOURCE, 'bool TryInvokePs5PureRaxHle(') + '\n' + \
            execution.block(SOURCE[SOURCE.index('class InFlightHleScope {'):],
                            'std::int32_t TryDispatchPs5FexPureRaxHle(') + r'''
int call(std::uint64_t thunk,std::uint64_t& out){
 const std::uint64_t args[6]{0xffffffffffffffffull,123,456,789,987,654};
 const auto copy=std::to_array(args);
 auto status=TryDispatchPs5FexPureRaxHle(nullptr,thunk,0x1234,0xabc0,args,&out);
 for(unsigned i=0;i<6;++i)assert(args[i]==copy[i]);
 return status;
}
using Kind=Lsx4::Ps5Desktop::FexPureRaxHle;
'''

    def test_exact_classifier_cache_generation_collisions_negative_and_thread_isolation(self):
        self.execute(self.source() + r'''
int main(){
 using Lsx4::Ps5Desktop::ClassifyFexPureRaxHle;
 for(auto name:{"ejekcaNQNq0","n88vx3C5nW8","sceKernelGettimeofday",
      "3Zl8BePTh9Y","pthread_exit","1j3S3n-tTW4x","1j3S3n-tTW","unknown"})
  assert(ClassifyFexPureRaxHle(name)==Kind::None);
 assert(ResolvePs5FexPureRaxHle(0x10000)==Kind::None);
 bind(0x10000,"1j3S3n-tTW4");
 assert(ResolvePs5FexPureRaxHle(0x10000)==Kind::TscFrequency);
 // Same fixed-cache bucket, exact thunk identity must still distinguish it.
 bind(0x14000,"EI-5-jlq2dE");
 for(unsigned i=0;i<10000;++i){
  assert(ResolvePs5FexPureRaxHle(0x14000)==Kind::ThreadId);
  assert(ResolvePs5FexPureRaxHle(0x10000)==Kind::TscFrequency);
 }
 bind(0x10000,"unknown");assert(ResolvePs5FexPureRaxHle(0x10000)==Kind::None);
 bind(0x10000,"BNowx2l588E");
 std::thread worker([]{assert(ResolvePs5FexPureRaxHle(0x10000)==Kind::CounterFrequency);});worker.join();
 assert(ResolvePs5FexPureRaxHle(0x10000)==Kind::CounterFrequency);
 {std::lock_guard lock{g_runtime.mutex};g_runtime.hle_bindings.erase(0x10000);++g_hle_binding_generation;}
 assert(ResolvePs5FexPureRaxHle(0x10000)==Kind::None);
}
''')

    def test_callback_refuses_each_lifecycle_obligation_without_side_effect_or_result_write(self):
        self.execute(self.source() + r'''
int main(){bind(0x10000,"aI+OeCz8xrQ");
 auto refuse=[] {std::uint64_t result=0xfefefefefefefefeull;const auto before=self_calls;
  assert(call(0x10000,result)==0&&result==0xfefefefefefefefeull&&self_calls==before);};
 g_runtime.shutdown_requested=true;refuse();g_runtime.shutdown_requested=false;
 g_runtime_pause_requested=true;refuse();g_runtime_pause_requested=false;
 g_guest_pending_exception_threads=1;refuse();g_guest_pending_exception_threads=0;
 g_ps5_fex_guest_exit_request.requested=true;refuse();g_ps5_fex_guest_exit_request.requested=false;
 g_guest_exception_delivering=true;refuse();g_guest_exception_delivering=false;
 g_guest_run_depth=2;refuse();g_guest_run_depth=0;refuse();g_guest_run_depth=1;
 g_current_hle_request=&g_runtime;refuse();g_current_hle_request=nullptr;
 g_current_guest_thread_handle=0;refuse();g_current_guest_thread_handle=55;
 g_effective_guest_cpu_backend=Ps5GuestCpuBackend::Current;refuse();
 g_effective_guest_cpu_backend=Ps5GuestCpuBackend::FexExperimental;
 ++g_runtime.mappings.generation;refuse();--g_runtime.mappings.generation;
 g_hle_counts_enabled=true;refuse();g_hle_counts_enabled=false;
 trace=true;refuse();trace=false;fault_probe=true;refuse();fault_probe=false;
 std::uint64_t out=123,args[6]{};
 assert(!TryDispatchPs5FexPureRaxHle(nullptr,0,1,1,args,&out));
 assert(!TryDispatchPs5FexPureRaxHle(nullptr,0x10000,0,1,args,&out));
 assert(!TryDispatchPs5FexPureRaxHle(nullptr,0x10000,1,0,args,&out));
 assert(!TryDispatchPs5FexPureRaxHle(nullptr,0x10000,1,1,nullptr,&out));
 assert(!TryDispatchPs5FexPureRaxHle(nullptr,0x10000,1,1,args,nullptr));
 assert(out==123&&self_calls==0);
 assert(call(0x10000,out)==1&&out==0x7fff0000ab00ull&&self_calls==1);
 fail_self=true;refuse();fail_self=false;
 // Pending work is not cleared/delivered by a RAX-only leaf; generic owns it.
 g_guest_pending_exception_threads=3;refuse();assert(g_guest_pending_exception_threads==3);
}
''')

    def test_clock_units_identity_and_unsupported_targets_match_original_builtins(self):
        baseline = '\n'.join(execution.block(SOURCE, '    if (symbol == "'+nid+'")')
                             for nid in ('1j3S3n-tTW4', '-2IRUCO--PM', '4J2sUJmuHZQ',
                                         'fgxnMeTNUtY', 'BNowx2l588E'))
        self.execute(self.source() + '\nbool baseline(std::string_view symbol,std::uint64_t& result){\n' +
                     baseline + r'''
return false;}
int main(){std::uint64_t out=123;
 unsigned index{};
 for(auto name:{"1j3S3n-tTW4","-2IRUCO--PM","4J2sUJmuHZQ","fgxnMeTNUtY","BNowx2l588E"}){
  auto thunk=0x20000+index++*0x100;bind(thunk,name);
  std::uint64_t before{},after{};assert(baseline(name,before));assert(call(thunk,out)==1);
  assert(baseline(name,after));assert(before<=out&&out<=after);
 }
 for(auto name:{"EI-5-jlq2dE","3eqs37G74-s"}){bind(0x10000,name);
  for(auto id:{1ull,55ull,0x7fffffffull,0x80000000ull,0x100000001ull}){
   g_current_guest_thread_handle=id;assert(call(0x10000,out)==1);
   assert(out==(id<=0x7fffffff? id:0));
  }
 }
 g_current_guest_thread_handle=55;
 for(auto name:{"aI+OeCz8xrQ","EotR8a3ASf4"}){bind(0x10000,name);
  assert(call(0x10000,out)==1&&out==0x7fff0000ab00ull);}
 // Binding native_function is deliberately invalid. No arbitrary native call.
 for(auto name:{"ejekcaNQNq0","n88vx3C5nW8","unknown","3Zl8BePTh9Y"}){
  bind(0x10000,name);out=123;assert(!call(0x10000,out)&&out==123);}
}
''')

    def test_seam_is_ps5_only_optional_and_keeps_generic_exit_and_publication(self):
        start = SOURCE.index('const Lsx4FexHostCallbacksV3& Ps5FexHostCallbacks()')
        table = execution.block(SOURCE[start:], 'const Lsx4FexHostCallbacksV3& Ps5FexHostCallbacks()')
        self.assertIn('#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)', table)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled(', table)
        self.assertIn('"diag-ps5-fex-pure-rax-scoped"', table)
        self.assertIn('selected.try_dispatch_leaf_hle = &TryDispatchPs5FexPureRaxHle', table)
        self.assertIn('return callbacks;', table)
        callback = execution.block(SOURCE[SOURCE.index('class InFlightHleScope {'):],
                                   'std::int32_t TryDispatchPs5FexPureRaxHle(')
        for forbidden in ('InvokeRuntimeHle(', 'reinterpret_cast', 'access(', 'SnapshotCallbacks(',
                          'DeliverPendingGuestExceptions(', 'WaitForRuntimeResume('):
            self.assertNotIn(forbidden, callback)
        generic = execution.block(SOURCE, 'std::int32_t DispatchPs5FexHle(')
        for retained in ('InvokeRuntimeHle(request)', 'SynchronizePs5FexExecutableRangesLocked',
                         'LSX4_FEX_HLE_RESULT_GUEST_EXIT', 'CompleteHleResult'):
            self.assertIn(retained, generic)

    def test_real_callback_table_keeps_default_and_adds_only_optional_leaf_member(self):
        table = execution.block(SOURCE, 'const Lsx4FexHostCallbacksV3& Ps5FexHostCallbacks()')
        abi = ROOT / 'src/executor/fex_backend_abi_v3.h'
        self.execute(r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#include <cassert>
#include <cstdint>
#include <cstring>
#include "''' + abi.as_posix() + r'''"
bool enabled{};
namespace Lsx4::Ps5Desktop {
bool Ps5TitleScopedDiagnosticEnabled(const char* name){
 assert(std::strcmp(name,"diag-ps5-fex-pure-rax-scoped")==0);return enabled;}
}
void LogPs5Fex(void*,std::int32_t,const char*,const char*){}
std::int32_t DispatchPs5FexHle(void*,const Lsx4FexHleCallFrameV3*,Lsx4FexHleResultFrameV3*){return 12;}
void FatalPs5Fex(void*,std::int32_t,const char*){}
std::int32_t AcquirePs5FexGuestMemoryLease(void*,std::uint64_t,std::uint64_t,std::uint32_t,std::uint64_t*){return 14;}
void ReleasePs5FexGuestMemoryLease(void*,std::uint64_t){}
std::int32_t TryDispatchPs5FexPureRaxHle(void*,std::uint64_t,std::uint64_t,std::uint64_t,const std::uint64_t[6],std::uint64_t*){return 1;}
''' + table + r'''
int main(){const auto* base=&Ps5FexHostCallbacks();
 assert(base->try_dispatch_leaf_hle==nullptr&&base->try_dispatch_typed_time_hle==nullptr&&
        base->try_dispatch_scalar_fp_hle==nullptr);
 enabled=true;const auto* fast=&Ps5FexHostCallbacks();assert(fast!=base);
 assert(fast->try_dispatch_leaf_hle==&TryDispatchPs5FexPureRaxHle);
 auto copy=*fast;copy.try_dispatch_leaf_hle=nullptr;
 assert(copy.struct_size==base->struct_size&&copy.abi_version==base->abi_version&&
  copy.callback_context==base->callback_context&&copy.log==base->log&&
  copy.dispatch_hle==base->dispatch_hle&&copy.thread_event==base->thread_event&&
  copy.fatal_error==base->fatal_error&&copy.acquire_guest_memory_lease==base->acquire_guest_memory_lease&&
  copy.release_guest_memory_lease==base->release_guest_memory_lease&&
  copy.try_dispatch_typed_time_hle==nullptr&&copy.try_dispatch_scalar_fp_hle==nullptr);
 enabled=false;assert(&Ps5FexHostCallbacks()==base&&base->try_dispatch_leaf_hle==nullptr);
}
''')


if __name__ == '__main__':
    unittest.main()

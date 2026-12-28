"""Execute actual prewarm/ABI registry/linker code with a bounded stub allocator.

The allocator models the existing open/cached/sealed boundary, not ARM code.
Provider signatures are separately validated by the full native inventory gate.
"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT=Path(os.environ.get('LSX4_LATE_HLE_ROOT',Path(__file__).resolve().parents[1]))
OVERLAY=Path(os.environ.get('LSX4_LATE_HLE_OVERLAY',ROOT))
def read(rel):
    path=OVERLAY/rel
    return (path if path.exists() else ROOT/rel).read_text()
def body(text,signature):
    start=text.index('{',text.index(signature));end=start+1;depth=1
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[start:end]

PREAMBLE=r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdio>
#include <mutex>
#include <string_view>
#include <unordered_map>
#include <vector>
#if defined(_MSC_VER) && !defined(__clang__)
#define __attribute__(...)
#define __PRETTY_FUNCTION__ __FUNCSIG__
#endif
#define __ANDROID__ 1
#include "core/aerolib/hle_abi.h"
namespace Core::AeroLib {
extern "C" bool ExecutorJitReadGuestBytes(u64 address,void* out,std::size_t size){if(!address)return false;std::memcpy(out,reinterpret_cast<void*>(address),size);return true;}
extern "C" bool ExecutorJitWriteGuestBytes(u64 address,const void* in,std::size_t size){if(!address)return false;std::memcpy(reinterpret_cast<void*>(address),in,size);return true;}
struct AndroidX64TypedHleTarget{u64 native_function;std::string name;};
struct AndroidX64HleAbiRecord{AndroidX64HleAbiDescriptor descriptor{};std::string name;bool conflicting{};};
static std::mutex g_android_x64_hle_abi_mutex;
static std::atomic<u64> g_android_x64_hle_abi_generation{1};
static std::unordered_map<u64,AndroidX64HleAbiRecord> g_android_x64_hle_abi_by_native;
REGISTER
RESOLVE_ABI
FORMAT_INVALID
SNAPSHOT
INVOKE
static bool sealed=false,current=false;static u64 next_stub=0x100000;
static std::unordered_map<u64,u64> cached;
u64 GetAndroidX64HleStubForNative(const char*,u64 target){
 if(auto it=cached.find(target);it!=cached.end())return it->second;
 if(sealed&&!current)return 0;
 AndroidX64HleAbiDescriptor abi{};
 if(!current&&!ResolveAndroidX64HleAbiDescriptor(target,&abi))return 0;
 return cached[target]=(next_stub+=32);
}
bool PrewarmAndroidX64ExecutorOverrides(std::size_t* count,std::string*){*count=0;return true;}
}
namespace Core::Loader {
enum class SymbolType{Unknown,Function,Object,Tls,NoType};
struct SymbolRecord{std::string name;std::string nid_name;u64 virtual_address;};
struct SymbolResolver{std::string name;std::string library;int library_version;std::string module;SymbolType type;};
struct SymbolsResolver{
 std::vector<SymbolRecord>records;
 void AddSymbol(const SymbolResolver& s,u64 address){records.push_back({s.name,"",address});}
 const SymbolRecord*FindSymbol(const SymbolResolver& s)const{for(auto&r:records)if(r.name==s.name)return &r;return nullptr;}
};
}
namespace Core {
template<class Fn,Fn Target>struct HostCallWrapperImpl;
template<class R,class...Args,R(*Target)(Args...)>struct HostCallWrapperImpl<R(*)(Args...),Target>{static R wrap(Args...args){return Target(args...);}};
using HLEInitDef=void(*)(Loader::SymbolsResolver*);
struct SysModules{std::string_view module_name;HLEInitDef callback;};
namespace Devtools::Widget{struct ModuleList{static void AddModule(const std::string&) {}};}
}
#define HOST_CALL(function) (&Core::HostCallWrapperImpl<decltype(&(function)),function>::wrap)
REGISTER_MACRO
LIB_FUNCTION_MACRO
static unsigned zero_calls=0,seven_calls=0;
PROVIDERS
namespace Libraries::SysModule {
CATALOG
void PrewarmAndroidOptionalModuleHleTargets() PREWARM_OPTIONAL
}
namespace Libraries::Kernel {bool PrewarmAndroidCurlDlsymHleTargets(std::size_t* n){*n=11;return true;}}
namespace Libraries::Piglet {bool PrewarmAndroidPigletDlsymHleTargets(std::size_t* n){*n=1;return true;}}
static constexpr int ANDROID_LOG_ERROR=6,ANDROID_LOG_INFO=4;
template<class...Args>void NativeLog(Args...){}
static std::mutex g_box64_hle_slab_mutex;
static std::unordered_map<u64,u64>g_box64_hle_trampoline_by_native;
static std::size_t g_box64_hle_trampoline_used=0,ExecutorBox64HleTrampolineSlabSize=65536;
bool PrewarmFexHleManifests(std::string& error) PREWARM_ALL
namespace Common{struct Policy{int hle_mode;};static Policy policy{};const Policy&GetCpuTuningPolicy(){return policy;}}
namespace Core {
static bool ResolveAndroidHleSymbolRecord(const Loader::SymbolRecord& record,Loader::SymbolType type,Loader::SymbolRecord* resolved) RESOLVE_RECORD
struct TestLinker {
 Loader::SymbolsResolver m_hle_symbols;u64 guest_export=0;
 bool Resolve(const Loader::SymbolResolver& sr,Loader::SymbolRecord* return_info){
  auto sym_type=sr.type;
  PREFERRED
  if(guest_export){*return_info={sr.name,"",guest_export};return true;}
  auto*record=m_hle_symbols.FindSymbol(sr);
  if(record){DEFAULT_PREFIX return true;}
  return_info->virtual_address=0;return false;
 }
};
}
'''

MAIN=r'''
int main(){
 using namespace Core;using namespace Core::AeroLib;
 const u64 native=reinterpret_cast<u64>(HOST_CALL(Libraries::Font::FixtureSeven));
 const Loader::SymbolResolver sr{"Font-seven","lib",1,"mod",Loader::SymbolType::Function};
 TestLinker linker;Loader::SymbolRecord out{"sentinel","",0xdead};
 // Original timing: provider appears only after seal; neither branch may leak ARM.
 sealed=true;Libraries::Font::RegisterlibSceFont(&linker.m_hle_symbols);
 assert(cached.empty());assert(!linker.Resolve(sr,&out)&&out.virtual_address==0);
 Common::policy.hle_mode=1;out.virtual_address=native;
 assert(!linker.Resolve(sr,&out)&&out.virtual_address==0);
 linker.guest_export=0x800300000;assert(linker.Resolve(sr,&out)&&out.virtual_address==linker.guest_export);
 linker.guest_export=0;Common::policy.hle_mode=0;
 // Corrected activation declares every optional provider privately before snapshot.
 linker.m_hle_symbols.records.clear();sealed=false;std::string error;
 const unsigned before_zero=zero_calls,before_seven=seven_calls;
 assert(PrewarmFexHleManifests(error)&&error.empty());assert(cached.size()==14);
 assert(linker.m_hle_symbols.records.empty());assert(zero_calls==before_zero&&seven_calls==before_seven);
 const u64 stable_stub=cached.at(native);sealed=true;
 Libraries::Font::RegisterlibSceFont(&linker.m_hle_symbols);
 assert(linker.Resolve(sr,&out)&&out.virtual_address==stable_stub&&out.virtual_address!=native);
 Common::policy.hle_mode=1;assert(linker.Resolve(sr,&out)&&out.virtual_address==stable_stub);
 auto count=g_android_x64_hle_abi_by_native.size();Libraries::Font::RegisterlibSceFont(&linker.m_hle_symbols);
 assert(count==g_android_x64_hle_abi_by_native.size());std::vector<AndroidX64TypedHleTarget>targets;
 assert(SnapshotAndroidX64TypedHleTargets(&targets,&error)&&targets.size()==14);
 // Object/null-object, TLS and NoType addresses are not function trampolines.
 for(auto type:{Loader::SymbolType::Object,Loader::SymbolType::Tls,Loader::SymbolType::NoType}){
  Loader::SymbolRecord record{"object","",0xabcdef};assert(ResolveAndroidHleSymbolRecord(record,type,&out)&&out.virtual_address==0xabcdef);
  record.virtual_address=0;assert(ResolveAndroidHleSymbolRecord(record,type,&out)&&out.virtual_address==0);
 }
 Loader::SymbolRecord unknown{"unknown","",0xfeed};assert(!ResolveAndroidHleSymbolRecord(unknown,Loader::SymbolType::Function,&out)&&out.virtual_address==0);
 // Current's existing allocator may admit its own valid late stub; linker adds no FEX-only restriction.
 current=true;assert(ResolveAndroidHleSymbolRecord(unknown,Loader::SymbolType::Function,&out)&&out.virtual_address!=unknown.virtual_address);current=false;
 AndroidX64HleAbiDescriptor descriptor{};AndroidX64HleRawCall call{};AndroidX64HleRawResult result{};
 call.native_function=reinterpret_cast<u64>(HOST_CALL(Libraries::Font::FixtureZero));
 assert(ResolveAndroidX64HleAbiDescriptor(call.native_function,&descriptor));assert(descriptor.argument_count==0);
 assert(InvokeAndroidX64HleTypedTargetResolved(descriptor,call,&result)&&result.rax==31);
 call.native_function=native;call.gpr={1,2,3,4,5,6};u64 stack[]={0x12345678,7};call.guest_rsp=reinterpret_cast<u64>(stack);
 assert(ResolveAndroidX64HleAbiDescriptor(native,&descriptor));assert(descriptor.argument_count==7&&descriptor.gpr_argument_count==6&&descriptor.stack_argument_bytes==8);
 assert(InvokeAndroidX64HleTypedTargetResolved(descriptor,call,&result)&&result.rax==140);
 call.guest_rsp=0;assert(!InvokeAndroidX64HleTypedTargetResolved(descriptor,call,&result));
 // Conflicting/unsupported ABIs fail the actual snapshot; no silent catalog skipping.
 auto bad=descriptor;bad.descriptor_id^=1;RegisterAndroidX64HleAbiDescriptor(native,"conflict",bad);
 assert(!SnapshotAndroidX64TypedHleTargets(&targets,&error)&&targets.empty());
 g_android_x64_hle_abi_by_native.erase(native);bad=descriptor;bad.supported=false;
 RegisterAndroidX64HleAbiDescriptor(native,"unsupported",bad);
 assert(!PrewarmFexHleManifests(error));
 puts("PASS late optional HLE: all7 catalog callbacks; private prewarm; sealed cached reuse; ABI0/7 stack; duplicate/conflict/unsupported; Auto/PreferHLE/LLE/objects/Current; no raw-native relocation");
}
'''

def run_execution():
    stubs=read('funnel-arm/src/core/aerolib/stubs.cpp')
    linker=read('funnel-arm/src/core/linker.cpp')
    modules=read('funnel-arm/src/core/libraries/sysmodule/sysmodule_internal.cpp')
    executor=read('src/executor/native_runtime_api.cpp')
    libs=read('funnel-arm/src/core/libraries/libs.h')
    source=PREAMBLE
    for tag,sig in [('REGISTER','void RegisterAndroidX64HleAbiDescriptor('),('RESOLVE_ABI','bool ResolveAndroidX64HleAbiDescriptor('),('FORMAT_INVALID','void FormatInvalidAndroidX64ResolvedHleAbis('),('SNAPSHOT','bool SnapshotAndroidX64TypedHleTargets('),('INVOKE','bool InvokeAndroidX64HleTypedTargetResolved(')]:
        start=stubs.index(sig);signature=stubs[start:stubs.index('{',start)]
        source=source.replace('\n'+tag+'\n','\n'+signature+body(stubs,sig)+'\n')
    catalog=re.search(r'constexpr auto ModulesToLoad =.*?\}\}\);',modules,re.S).group(0)
    callbacks=re.findall(r'&Libraries::(\w+)::(\w+)',catalog)
    providers=[]
    for provider_index,(ns,callback) in enumerate(callbacks):
        providers.append('namespace Libraries::'+ns+' {\n'+r'''
u64 FixtureZero(){++zero_calls;return 31+PROVIDER_ID;}
u64 FixtureSeven(u64 a,u64 b,u64 c,u64 d,u64 e,u64 f,u64 g){++seven_calls;return a+2*b+3*c+4*d+5*e+6*f+7*g+PROVIDER_ID;}
void CALLBACK(Core::Loader::SymbolsResolver* sym){LIB_FUNCTION("NS-zero","lib",1,"mod",FixtureZero);LIB_FUNCTION("NS-seven","lib",1,"mod",FixtureSeven);}
}'''.replace('CALLBACK',callback).replace('NS',ns).replace('PROVIDER_ID',str(0 if ns=='Font' else provider_index+1)))
    source=source.replace('PROVIDERS','\n'.join(providers)).replace('CATALOG',catalog)
    source=source.replace('PREWARM_OPTIONAL',body(modules,'void PrewarmAndroidOptionalModuleHleTargets(')).replace('PREWARM_ALL',body(executor,'bool PrewarmFexHleManifests(')).replace('RESOLVE_RECORD',body(linker,'static bool ResolveAndroidHleSymbolRecord('))
    def macro(name):
        lines=libs[libs.index('#define '+name+'('):].splitlines();out=[]
        for line in lines:
            out.append(line)
            if not line.endswith(chr(92)):break
        return '\n'.join(out)
    source=source.replace('REGISTER_MACRO',macro('LSX4_REGISTER_TYPED_HLE'))
    source=source.replace('LIB_FUNCTION_MACRO',macro('LIB_FUNCTION'))
    preferred='if (Common::GetCpuTuningPolicy().hle_mode == 1) '+body(linker,'if (Common::GetCpuTuningPolicy().hle_mode == 1)')
    source=source.replace('PREFERRED',preferred)
    start=linker.index('    if (record) {\n#ifdef __ANDROID__\n        if (!ResolveAndroidHleSymbolRecord')
    prefix=linker[start+len('    if (record) {'):linker.index('        Core::Devtools::Widget::ModuleList::AddModule',start)]
    source=source.replace('DEFAULT_PREFIX',prefix)+MAIN
    with tempfile.TemporaryDirectory(prefix='lsx4-optional-hle-') as temp:
        temp=Path(temp);cpp=temp/'test.cpp';exe=temp/'test.exe';cpp.write_text(source)
        command,env,msvc=compiler_command()
        flags=[str(cpp),f'/I{ROOT}/funnel-arm/src',f'/Fe:{exe}',f'/Fo:{temp}/test.obj'] if msvc else [str(cpp),'-I'+str(ROOT/'funnel-arm/src'),'-o',str(exe)]
        result=subprocess.run(command+flags,cwd=temp,env=env,capture_output=True,text=True,timeout=90)
        if result.returncode:raise AssertionError(result.stdout+result.stderr)
        result=subprocess.run([str(exe)],cwd=temp,capture_output=True,text=True,timeout=30)
        if result.returncode:raise AssertionError(result.stdout+result.stderr)
        return result.stdout

class OptionalHlePrewarmExecutionTests(unittest.TestCase):
    def test_late_load_private_catalog_and_fail_closed_resolution(self):
        self.assertIn('PASS late optional HLE',run_execution())

if __name__=='__main__':unittest.main()

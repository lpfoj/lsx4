"""Execute production relocation-backed PLT restoration using anonymous Code pages and tracked protection."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command
from tests.test_pthread_lifetime_execution import function

ROOT=Path(os.environ.get('LSX4_PLT_TEST_ROOT', str(Path(__file__).resolve().parents[1])))
SRC=ROOT/'funnel-arm/src'

PREAMBLE=r'''
#define NOMINMAX
#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <limits>
#include <optional>
#include <span>
#include <stdexcept>
#include <vector>
#include <unordered_map>
#include <string>
#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#include <unistd.h>
#endif
using u8=std::uint8_t; using u32=std::uint32_t; using u64=std::uint64_t;
using s32=std::int32_t; using s64=std::int64_t; using VAddr=std::uintptr_t;
static void require(bool b,const char* why){if(!b)throw std::runtime_error(why);}
#define LOG_INFO(...) do{}while(false)
#define LOG_ERROR(...) do{}while(false)
#define ASSERT_MSG(condition,...) require((condition),"production assert")
constexpr int ANDROID_LOG_INFO=4;
static int __android_log_print(int,const char*,const char*,...){return 0;}
static long test_host_page_size=4096;
#define _SC_PAGESIZE 30
#define sysconf(...) test_host_page_size
enum class MemoryProt:u32{NoAccess=0,CpuRead=1,CpuWrite=2,CpuReadWrite=3,CpuExec=4};
static MemoryProt operator|(MemoryProt a,MemoryProt b){return MemoryProt(u32(a)|u32(b));}
enum class VMAType:u32{Free,Reserved,Direct,Flexible,Pooled,PoolReserved,Stack,Code,File,ExecutorHeap};
struct VirtualMemoryArea{VMAType type=VMAType::Code;};
namespace VideoCore{static u64 dirty_address=0,dirty_bytes=0;static int dirty_writes=0;
static void MarkGuestDirtyRange(VAddr address,u64 bytes){dirty_address=address;dirty_bytes=bytes;++dirty_writes;}}
constexpr u32 PT_LOAD=1,PT_SCE_RELRO=0x61000010,PF_READ=4,PF_EXEC=1;
constexpr u32 R_X86_64_JUMP_SLOT=7,STT_FUN=2,STB_GLOBAL=1,STB_WEAK=2,STV_DEFAULT=0;
struct elf_program_header{u32 p_type,p_flags;u64 p_vaddr,p_filesz;};
struct elf_relocation{u64 rel_offset=32768,rel_info=7; s64 rel_addend=0;u32 GetType()const{return u32(rel_info);}};
struct elf_symbol{
 u8 st_info=0x12,st_other=0;std::uint16_t st_shndx=0;u64 st_value=0;
 u8 GetType()const{return st_info&15;}u8 GetBind()const{return st_info>>4;}u8 GetVisibility()const{return st_other&3;}
};
struct Elf {std::vector<elf_program_header> headers;std::span<const elf_program_header> GetProgramHeader()const{return headers;}};
struct Memory {
 u8* guest=nullptr;u8* alias=nullptr;bool allow=true,query_allow=true,restore_allow=true,narrow_query=false;
 u32 protection=5;int protects=0,backing_attempts=0;u64 last_page=0,last_span=0;
 __HAS_PHYSICAL_BACKING__
 bool TryWriteBacking(void*,const void*,u64){
  ++backing_attempts;
  // This is the production policy which made the S6 physical-alias path
  // reject a Code image before writing any bytes.
  VirtualMemoryArea area;
  require(!HasPhysicalBacking(area),"Code unexpectedly owns Direct/Flexible backing");return false;
 }
 static void HostProtect(void* address,u64 size,u32 prot){
#ifdef _WIN32
  DWORD old=0;
  DWORD mode=(prot&4)?((prot&2)?PAGE_EXECUTE_READWRITE:PAGE_EXECUTE_READ):PAGE_READWRITE;
  require(VirtualProtect(address,size,mode,&old)!=0,"VirtualProtect");
#else
  int mode=((prot&1)?PROT_READ:0)|((prot&2)?PROT_WRITE:0)|((prot&4)?PROT_EXEC:0);
  require(mprotect(address,size,mode)==0,"mprotect");
#endif
 }
 s32 QueryProtection(VAddr address,void** start,void** end,u32* prot){
  require(address>=VAddr(guest)&&address<VAddr(guest)+32768,"query outside Code");
  if(!query_allow)return -1;
  *start=guest;*end=guest+(narrow_query?4096:32768);*prot=protection;return 0;
 }
 s32 Protect(VAddr address,u64 size,MemoryProt prot){
  require(address>=VAddr(guest)&&address+size<=VAddr(guest)+32768,"protect outside Code");
  if(!allow || (!restore_allow && protects==1))return -1;
  HostProtect(reinterpret_cast<void*>(address),size,u32(prot));protection=u32(prot);
  ++protects;last_page=address;last_span=size;return 0;
 }
};
namespace Loader {
struct SymbolRecord { std::string name; std::string nid_name; u64 virtual_address=0; };
struct SymbolsResolver {
 std::vector<SymbolRecord> records;
 std::span<const SymbolRecord> GetSymbols() const { return records; }
};
}
namespace AeroLib {
static std::unordered_map<u64,u64> native_targets;
static bool TryGetAndroidX64NativeHleTarget(u64 address,u64* result) {
 const auto found=native_targets.find(address);if(found==native_targets.end())return false;
 *result=found->second;return true;
}
}
struct Module {
 enum class LifecycleState{Loaded,Starting,Started};
 Memory* memory=nullptr;Elf elf;u64 aligned_base_size=65536;VAddr base=0;
 std::atomic<LifecycleState> lifecycle_state{LifecycleState::Loaded};
 VAddr GetBaseAddress()const{return base;}
};
'''

HARNESS=r'''
static int resolved_import(){return 173;}
static const std::array<u8,16> observed{0xe9,0x83,0x72,0x78,0x81,0x90,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc};
int main(){try{
 Memory memory;
#ifdef _WIN32
 void* allocation=VirtualAlloc(nullptr,65536,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE);
 memory.guest=static_cast<u8*>(allocation);
#else
 void* allocation=mmap(nullptr,131072,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
 require(allocation!=MAP_FAILED,"anonymous mmap");
 memory.guest=reinterpret_cast<u8*>((VAddr(allocation)+65535)&~VAddr(65535));
#endif
 require(memory.guest!=nullptr,"anonymous Code allocation");
 memory.alias=memory.guest;
 Module module;module.memory=&memory;module.base=VAddr(memory.guest);
 elf_relocation relocation;elf_symbol symbol;
 const u64 entry_offset=0x1068;
 const auto reset=[&]{
  Memory::HostProtect(memory.guest,65536,3);test_host_page_size=4096;
  std::memset(memory.alias,0xcc,65536);std::memcpy(memory.alias+entry_offset,observed.data(),16);
  std::memcpy(memory.alias+32768,&entry_offset,8);
  memory.allow=true;memory.query_allow=true;memory.restore_allow=true;memory.narrow_query=false;
  memory.protection=5;memory.protects=0;memory.backing_attempts=0;
  VideoCore::dirty_address=0;VideoCore::dirty_bytes=0;VideoCore::dirty_writes=0;
  module.base=VAddr(memory.guest);module.aligned_base_size=65536;module.memory=&memory;
  module.lifecycle_state=Module::LifecycleState::Loaded;
  module.elf.headers={{PT_LOAD,PF_READ|PF_EXEC,0,32768},{PT_SCE_RELRO,PF_READ,32768,32768}};
  Memory::HostProtect(memory.guest,32768,5);
  relocation=elf_relocation{};symbol=elf_symbol{};
 };
 int rejected=0;
 const auto reject=[&](bool is_jump=true){
  const std::vector<u8> before(memory.alias,memory.alias+65536);
  require(!RestorePreboundPltEntry(module,relocation,symbol,is_jump),"unsafe candidate accepted");
  require(VideoCore::dirty_writes==0 && VideoCore::dirty_bytes==0,"rejected candidate wrote backing");
  require(std::equal(before.begin(),before.end(),memory.alias),"rejected bytes changed");++rejected;
 };
 reset();
 const std::vector<u8> before(memory.alias,memory.alias+65536);
 require(RestorePreboundPltEntry(module,relocation,symbol,true),"authoritative prebound import not restored");
 require(VideoCore::dirty_writes==1 && VideoCore::dirty_address==module.base+entry_offset && VideoCore::dirty_bytes==6,"exact dirty write range");
 s32 displacement;std::memcpy(&displacement,memory.guest+entry_offset+2,4);
 require(memory.guest[entry_offset]==0xff && memory.guest[entry_offset+1]==0x25 && entry_offset+6+displacement==32768,"wrong GOT branch");
 for(u64 i=0;i<65536;++i)if(i<entry_offset || i>=entry_offset+6)require(memory.guest[i]==before[i],"neighbor or GOT changed before relocation");
 require(!RestorePreboundPltEntry(module,relocation,symbol,true) && VideoCore::dirty_writes==1,"repeat restoration wrote code");
 require(memory.protects==2 && memory.protection==5 && memory.last_span==4096,"RX restore after Code write");
 require(memory.backing_attempts==0,"physical backing path used for Code image");
 const auto target=reinterpret_cast<VAddr>(&resolved_import);std::memcpy(memory.alias+32768,&target,8);
#if defined(_M_X64) || defined(__x86_64__)
 require(reinterpret_cast<int(*)()>(memory.guest+entry_offset)()==173,"restored PLT did not call resolved import");
#endif
#ifdef _WIN32
 MEMORY_BASIC_INFORMATION info{};require(VirtualQuery(memory.guest+entry_offset,&info,sizeof(info))==sizeof(info),"VirtualQuery");
 require((info.Protect&0xff)==PAGE_EXECUTE_READ,"guest executable protection changed");
#endif
 reset();reject(false);
 reset();relocation.rel_info=8;reject();
 reset();relocation.rel_addend=1;reject();
 reset();symbol.st_info=0x02;reject();
 reset();symbol.st_info=0x11;reject();
 reset();symbol.st_other=2;reject();
 reset();symbol.st_shndx=1;reject();
 reset();symbol.st_value=1;reject();
 reset();module.lifecycle_state=Module::LifecycleState::Starting;reject();
 reset();module.lifecycle_state=Module::LifecycleState::Started;reject();
 reset();module.memory=nullptr;reject();
 reset();module.base=std::numeric_limits<VAddr>::max()-100;reject();
 reset();relocation.rel_offset=32769;reject();
 reset();relocation.rel_offset=65536;reject();
 reset();module.elf.headers[1].p_filesz=7;reject();
 reset();module.elf.headers[0].p_flags=PF_READ;reject();
 reset();module.elf.headers[0].p_filesz=entry_offset+15;reject();
 reset();u64 missing=32768;std::memcpy(memory.alias+32768,&missing,8);reject();
 reset();Memory::HostProtect(memory.guest,32768,3);memory.alias[entry_offset]=0xff;memory.alias[entry_offset+1]=0x25;Memory::HostProtect(memory.guest,32768,5);reject();
 reset();Memory::HostProtect(memory.guest,32768,3);memory.alias[entry_offset+5]=0xcc;Memory::HostProtect(memory.guest,32768,5);reject();
 reset();Memory::HostProtect(memory.guest,32768,3);memory.alias[entry_offset+15]=0x90;Memory::HostProtect(memory.guest,32768,5);reject();
 reset();s32 internal=16;Memory::HostProtect(memory.guest,32768,3);std::memcpy(memory.alias+entry_offset+1,&internal,4);Memory::HostProtect(memory.guest,32768,5);reject();
 reset();memory.allow=false;reject();
 reset();memory.query_allow=false;reject();
 reset();memory.narrow_query=true;reject();
 reset();memory.protection=1;reject();
 reset();test_host_page_size=-1;reject();
 reset();test_host_page_size=6000;reject();
 reset();test_host_page_size=131072;reject();
 reset();module.base+=4096;module.aligned_base_size-=4096;reject();
 reset();test_host_page_size=16384;
 require(RestorePreboundPltEntry(module,relocation,symbol,true),"16 KiB host page not restored");
 require(memory.protects==2 && memory.last_page==module.base && memory.last_span==16384 && memory.protection==5,"16 KiB exact protection restore");
 reset();const u64 crossing_entry=8190;
 Memory::HostProtect(memory.guest,32768,3);std::memcpy(memory.guest+crossing_entry,observed.data(),16);
 std::memcpy(memory.guest+32768,&crossing_entry,8);Memory::HostProtect(memory.guest,32768,5);
 require(RestorePreboundPltEntry(module,relocation,symbol,true),"page-crossing canonical import not restored");
 require(memory.protects==2 && memory.last_page==module.base+4096 && memory.last_span==8192 && memory.protection==5,"page-crossing protection span");
 reset();memory.protection=7;Memory::HostProtect(memory.guest,32768,7);
 require(RestorePreboundPltEntry(module,relocation,symbol,true),"already writable Code not restored");
 require(memory.protects==0 && memory.protection==7,"original RWX protection changed");
 reset();memory.restore_allow=false;bool asserted=false;
 try{RestorePreboundPltEntry(module,relocation,symbol,true);}catch(const std::runtime_error& error){asserted=std::string(error.what())=="production assert";}
 require(asserted,"failed protection restore allowed execution to continue");
 reset();symbol.st_info=0x22;require(RestorePreboundPltEntry(module,relocation,symbol,true),"weak function import must bind");
 // Pure byte planner checks the observed module addresses without allocating
 // its 56 MiB image, plus both RIP-relative range limits and arithmetic guards.
 const VAddr origin=0x8027dc000;
 auto actual=PlanPreboundPltRepair(observed,origin+0x1068,origin+0x3583e18);
 require(actual && actual->direct_target==0x783f642f0,"exact captured branch target");
 std::memcpy(&displacement,actual->branch.data()+2,4);
 require(origin+0x1068+6+displacement==origin+0x3583e18,"exact original GOT linkage");
 for(VAddr base: {VAddr(0x100000000),VAddr(0x8027dc000),VAddr(0x7060000000)}){
  auto p=PlanPreboundPltRepair(observed,base+0x1068,base+0x3583e18);require(p && p->branch==actual->branch,"relocation base changed encoding");
 }
 require(!PlanPreboundPltRepair(std::span(observed).first(15),origin,origin+1024),"truncated slot");
 require(!PlanPreboundPltRepair(observed,origin,origin+6+(u64{1}<<31)),"positive disp overflow");
 require(!PlanPreboundPltRepair(observed,origin,origin+6-(u64{1}<<31)-1),"negative disp overflow");
 require(PlanPreboundPltRepair(observed,origin,origin+6+std::numeric_limits<s32>::max()).has_value(),"positive disp limit");
 require(PlanPreboundPltRepair(observed,origin,origin+6-(u64{1}<<31)).has_value(),"negative disp limit");
 require(!PlanPreboundPltRepair(observed,1,4096),"old target underflow");
 require(!PlanPreboundPltRepair(observed,std::numeric_limits<VAddr>::max()-3,4096),"entry arithmetic overflow");
 // Internal fallbacks stay local without authoritative strong HLE ownership.
 const auto internal_setup=[&] {
  reset();Memory::HostProtect(memory.guest,32768,3);
  const s32 inside=s32(0x1800-entry_offset-5);
  std::memcpy(memory.guest+entry_offset+1,&inside,4);
  const std::array<u8,6> local_return{0xb8,91,0,0,0,0xc3};
  std::memcpy(memory.guest+0x1800,local_return.data(),local_return.size());
  Memory::HostProtect(memory.guest,32768,5);
 };
 const std::string qualified="function#library#1#module#Function";
 Loader::SymbolsResolver symbols;symbols.records.push_back({qualified,"",target});
 Loader::SymbolRecord selected{qualified,"",target};AeroLib::native_targets[target]=target;
 const auto internal_reject=[&](const Loader::SymbolsResolver* registry,const Loader::SymbolRecord* resolved) {
  const std::vector<u8> original(memory.guest,memory.guest+65536);
  require(!RestorePreboundPltEntry(module,relocation,symbol,true,registry,resolved),"unauthorized internal binding accepted");
  require(std::equal(original.begin(),original.end(),memory.guest),"unauthorized internal bytes changed");
  require(memory.protects==0 && VideoCore::dirty_writes==0,"unauthorized internal permission/dirty change");
 };
 internal_setup();internal_reject(&symbols,nullptr);
 internal_setup();internal_reject(nullptr,&selected);
 internal_setup();symbol.st_info=0x22;internal_reject(&symbols,&selected);
 internal_setup();symbol.st_shndx=1;internal_reject(&symbols,&selected);
 internal_setup();symbol.st_other=2;internal_reject(&symbols,&selected);
 internal_setup();symbol.st_value=0x1800;internal_reject(&symbols,&selected);
 internal_setup();relocation.rel_addend=1;internal_reject(&symbols,&selected);
 internal_setup();selected.virtual_address=module.base+0x1800;internal_reject(&symbols,&selected);
 internal_setup();selected.virtual_address=0;internal_reject(&symbols,&selected);
 internal_setup();selected.virtual_address=target;selected.name="wrong#library#1#module#Function";internal_reject(&symbols,&selected);
 for(const char* mismatch: {"function#otherLibrary#1#module#Function", "function#library#2#module#Function", "function#library#1#otherModule#Function", "function#library#1#module#Object"}) {
  internal_setup();selected.name=mismatch;internal_reject(&symbols,&selected);
 }
 internal_setup();selected.name=qualified;AeroLib::native_targets[target]=target+1;internal_reject(&symbols,&selected);
 internal_setup();AeroLib::native_targets.erase(target);internal_reject(&symbols,&selected);
 internal_setup();AeroLib::native_targets[target]=0;internal_reject(&symbols,&selected);
 internal_setup();AeroLib::native_targets[target]=target;symbols.records[0].virtual_address=0;internal_reject(&symbols,&selected);
 internal_setup();symbols.records[0].virtual_address=target;memory.allow=false;internal_reject(&symbols,&selected);
 internal_setup();
#if defined(_M_X64) || defined(__x86_64__)
 require(reinterpret_cast<int(*)()>(memory.guest+entry_offset)()==91,"local fallback before binding");
#endif
 require(RestorePreboundPltEntry(module,relocation,symbol,true,&symbols,&selected),"authoritative internal HLE owner not selected");
 std::memcpy(memory.guest+32768,&target,8);
#if defined(_M_X64) || defined(__x86_64__)
 require(reinterpret_cast<int(*)()>(memory.guest+entry_offset)()==173,"internal PLT bypassed HLE owner");
#endif
 require(memory.protects==2 && memory.protection==5 && VideoCore::dirty_writes==1,"internal exact protection/dirty contract");
 std::cout<<"production PLT: anonymous Code import executed, 4/16 KiB RX restored, exact GOT/range/dirty bytes, repeat safe; negative cases="<<rejected<<"; observed Buildest mapping and displacement guards passed\n";
#ifdef _WIN32
 VirtualFree(allocation,0,MEM_RELEASE);
#else
 munmap(allocation,131072);
#endif
 return 0;
}catch(const std::exception& error){std::cerr<<error.what()<<'\n';return 1;}}
'''

class PreboundPltExecutionTests(unittest.TestCase):
    def test_production_initial_import_binding_and_fail_closed_cases(self):
        path=Path(os.environ.get('LSX4_PLT_TEST_SOURCE',str(SRC/'core/linker.cpp')))
        text=path.read_text(encoding='utf-8')
        declaration=text[text.index('struct PreboundPltRepair {'):text.index('static std::optional<PreboundPltRepair>')]
        funcs=declaration+function(text,'static std::optional<PreboundPltRepair> PlanPreboundPltRepair(')+'\n'+function(text,'static bool IsAuthoritativeHleResolution(')+'\n'+function(text,'static bool RestorePreboundPltEntry(')
        backing_policy=function((SRC/'core/memory.h').read_text(encoding='utf-8'),'bool HasPhysicalBacking(')
        cpp=PREAMBLE.replace('__HAS_PHYSICAL_BACKING__',backing_policy)+funcs+HARNESS
        command,env,msvc=compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-prebound-plt-') as tmp:
            folder=Path(tmp);source=folder/'semantic.cpp';binary=folder/('semantic.exe' if os.name=='nt' else 'semantic')
            source.write_text(cpp,encoding='utf-8')
            flags=[str(source),f'/Fe:{binary}'] if msvc else [str(source),'-o',str(binary)]
            build=subprocess.run(command+flags,cwd=tmp,env=env,text=True,capture_output=True,timeout=60)
            self.assertEqual(build.returncode,0,build.stdout+'\n'+build.stderr)
            run=subprocess.run([str(binary)],cwd=tmp,env=env,text=True,capture_output=True,timeout=30)
            self.assertEqual(run.returncode,0,run.stdout+'\n'+run.stderr)
            self.assertIn('negative cases=30',run.stdout)

if __name__=='__main__':unittest.main()

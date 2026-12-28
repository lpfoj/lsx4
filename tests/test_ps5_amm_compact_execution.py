"""Execute production PS5 AMM ownership/alias and compact APR ABI contracts."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
CPP = ROOT / 'src/executor/ps5_desktop'


class Ps5AmmCompact(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_compact_context_capacity_reset_and_current_header_layout(self):
        source = (CPP / 'ampr_runtime_commands.inl').read_text(encoding='utf-8')
        functions = '\n'.join(execution.block(source, name) for name in [
            'bool TryAprLifecycleCurrent(', 'bool AppendAprCompactRecordLocked(', 'bool TryAppendAprCompactRead('])
        self.execute('#include "' + (CPP / 'apr_compact_records.h').as_posix() + '"\n' + r'''
#include <atomic>
#include <cassert>
#include <cstring>
#include <climits>
#include <mutex>
using namespace Lsx4::Ps5Desktop;
namespace Lsx4::Translation {struct HleBridgeRequest{std::array<uint64_t,6> integer_arguments{};uint64_t guest_stack{};};}
struct AprCommandBufferState {uint64_t buffer{},size{},write_offset{},command_count{};AprCompactState compact;};
struct Runtime {std::mutex mutex;std::atomic<bool> scoped_imports=true;
 std::unordered_map<uint64_t,AprCommandBufferState> apr_command_buffers;std::unordered_map<uint32_t,int> apr_files;}g_runtime;
alignas(16) std::array<uint8_t,1024> memory{};
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2;
uint64_t addr(unsigned offset){return reinterpret_cast<uint64_t>(memory.data()+offset);}
bool HasAccessLocked(uint64_t a,uint64_t n,unsigned){return a>=addr(0)&&a<=addr(1024)&&n<=addr(1024)-a;}
bool TryReadGuestBytes(uint64_t a,void* p,size_t n){std::lock_guard lock(g_runtime.mutex);if(!HasAccessLocked(a,n,1))return false;std::memcpy(p,reinterpret_cast<void*>(a),n);return true;}
uint64_t OrbisError(uint32_t e){return uint64_t(int64_t(int32_t(e)));}
uint64_t get(unsigned at,unsigned n=8){uint64_t v=0;std::memcpy(&v,memory.data()+at,n);return v;}
''' + functions + r'''
int main(){
 using R=Lsx4::Translation::HleBridgeRequest;R r;r.integer_arguments[0]=addr(0);uint64_t result;
 assert(TryAprLifecycleCurrent(r,0,result)&&result==0); // no self-pointer in 24-byte current header
 r.integer_arguments={addr(0),addr(64),96,0,0,0};
 assert(TryAprLifecycleCurrent(r,2,result)&&result==0&&get(12,4)==96&&get(16)==addr(64)&&get(0,4)==0);
 assert(TryAprLifecycleCurrent(r,2,result)&&result==OrbisError(0x80020010));
 g_runtime.apr_files[7]=0;
 uint64_t offset=0;std::memcpy(memory.data()+520,&offset,8);
 r.integer_arguments={addr(0),0,0,7,addr(700),4};r.guest_stack=addr(512);
 assert(TryAppendAprCompactRead(r,0,result)&&result==0);
 auto& state=g_runtime.apr_command_buffers.at(addr(0));
 assert(state.write_offset==20&&state.command_count==1&&get(4,4)==20&&get(8,4)==1);
 assert(get(0,4)==0x10000&&get(64,4)==0x17);
 assert(state.compact.next_destination==addr(704)&&state.compact.next_file_offset==4);
 r.integer_arguments={addr(0),0,0,4,8,0};
 assert(TryAppendAprCompactRead(r,1,result)&&result==0&&state.write_offset==28);
 assert(get(84,4)==0x18);
 assert(state.compact.next_destination==addr(708)&&state.compact.next_file_offset==12);
 r.integer_arguments={addr(0),0,0,addr(800),4,0};
 assert(TryAppendAprCompactRead(r,2,result)&&result==0&&state.write_offset==40);
 assert(state.compact.next_destination==addr(804)&&state.compact.next_file_offset==16);
 r.integer_arguments={addr(0),0,0,addr(900),4,0x100000000ULL};
 assert(TryAppendAprCompactRead(r,3,result)&&result==0&&state.write_offset==60);
 assert(state.compact.records.at(40).guest_size==20);
 // Compact records snapshot full payload, not a truncated 8/12-byte payload.
 uint64_t destination;std::memcpy(&destination,state.compact.records.at(20).payload.data()+8,8);assert(destination==addr(704));
 auto before=state.compact.next_destination;state.size=60;
 assert(TryAppendAprCompactRead(r,3,result)&&result==OrbisError(0x80020101));
 assert(state.write_offset==60&&state.compact.next_destination==before&&get(4,4)==60);
 state.size=96;
 assert(TryAppendAprCompactRead(r,4,result)&&result==0&&state.write_offset==64&&!state.compact.read_context_valid);
 assert(get(0,4)==0&&get(124,4)==0);
 assert(TryAppendAprCompactRead(r,1,result)&&result==OrbisError(0x80020003));
 assert(TryAprLifecycleCurrent(r,3,result)&&result==0);
 assert(state.write_offset==0&&state.compact.records.empty()&&!state.compact.read_context_valid&&get(4,4)==0);
 assert(AprCompactReadSize(0,0xffffffff)==20&&AprCompactReadSize(0,0x100000000ULL)==24);
 assert(AprCompactReadSize(1,0x3ffff)==8&&AprCompactReadSize(1,0x40000)==12);
 assert(!AprReadRangeValid(UINT64_MAX,4)&&!AprReadRangeValid(0,0)&&!AprFileOffsetValid(0x10000000000ULL));
 // Auxiliary construction only zeroes reserved words, preserving base pointers.
 r.integer_arguments={addr(0),0,0,0,0,0};assert(TryAprLifecycleCurrent(r,1,result)&&result==0&&get(16)==addr(64));
 assert(TryAprLifecycleCurrent(r,4,result)&&result==addr(64)&&get(16)==0&&g_runtime.apr_command_buffers.empty());
}
''')

    def test_amm_real_shared_aliases_owned_unmap_and_kernel_direct_coherence(self):
        source = (CPP / 'amm_runtime_memory.inl').read_text(encoding='utf-8')


        self.execute(r'''
#define NOMINMAX
#include <windows.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <vector>
#include <limits>
namespace Lsx4::Translation {struct HleBridgeRequest{std::array<uint64_t,6> integer_arguments{};};}
struct DirectAllocation{uint64_t offset,byte_count,alignment;int32_t memory_type;bool automatic{};};
struct AmmGuestMapping{uint64_t address,byte_count,direct_offset;uint32_t guest_protection;bool automatic{};uint32_t gpu_protection{};};
struct RegisteredMapping{uint64_t address,byte_count;uint32_t protection;const char* label;bool internal;};
struct Registry{unsigned live=0;void Insert(RegisteredMapping m){assert(m.protection==0);++live;}
 size_t EraseExact(uint64_t,uint64_t,bool){--live;return 1;}};
struct Runtime{std::mutex mutex;std::atomic<bool> shutdown_requested=false;uint64_t guest_address_limit=UINT64_MAX;
 uint64_t next_direct_map_hint=0x60000000;int amm_physical_fd=-1;std::vector<DirectAllocation> direct_allocations;
 std::vector<AmmGuestMapping> amm_guest_mappings;Registry mappings;size_t active_gpu_memory_contexts=0;}g_runtime;
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
constexpr uint64_t Ps5DirectMemorySize=0x100000;
constexpr int PROT_READ=1,PROT_WRITE=2,PROT_EXEC=4,MAP_SHARED=1,SYS_memfd_create=123;
#define SYS_memfd_create SYS_memfd_create
#define MAP_FAILED reinterpret_cast<void*>(intptr_t(-1))
HANDLE physical=nullptr;unsigned created=0,mapcalls=0;
int test_syscall(int,const char*,unsigned){++created;return 7;}
int test_ftruncate(int fd,int64_t size){assert(fd==7&&size==Ps5DirectMemorySize);
 physical=CreateFileMappingW(INVALID_HANDLE_VALUE,nullptr,PAGE_EXECUTE_READWRITE,0,DWORD(size),nullptr);return physical?0:-1;}
void* test_mmap(void* address,size_t n,int protection,int flags,int fd,int64_t offset){
 ++mapcalls;assert(flags==MAP_SHARED&&fd==7);DWORD access=FILE_MAP_READ;
 if(protection&PROT_WRITE)access|=FILE_MAP_WRITE;if(protection&PROT_EXEC)access|=FILE_MAP_EXECUTE;
 auto view=MapViewOfFileEx(physical,access,0,DWORD(offset),n,address);
 if(view&&protection==0){DWORD old;assert(VirtualProtect(view,n,PAGE_NOACCESS,&old));}
 return view?view:MAP_FAILED;}
int test_munmap(void* address,size_t){return UnmapViewOfFile(address)?0:-1;}
int test_close(int){return 0;}
#define syscall test_syscall
#define ftruncate test_ftruncate
#define mmap test_mmap
#define munmap test_munmap
#define close test_close
#define off_t int64_t
bool IsPowerOfTwo(uint64_t n){return n&&!(n&(n-1));}
bool AlignUp(uint64_t n,uint64_t alignment,uint64_t& out){if(n>UINT64_MAX-alignment+1)return false;out=(n+alignment-1)&~(alignment-1);return true;}
uint64_t output=0;
bool HasAccessLocked(uint64_t address,uint64_t n,unsigned){return address==reinterpret_cast<uint64_t>(&output)&&n==8;}
bool GuestReadU64Locked(uint64_t address,uint64_t& v){if(!HasAccessLocked(address,8,1))return false;v=output;return true;}
bool RegisterMappingLocked(uint64_t,uint64_t,uint32_t,const char*,bool){++g_runtime.mappings.live;return true;}
uint64_t OrbisError(uint32_t e){return uint64_t(int64_t(int32_t(e)));}
''' + source + r'''
int main(){
 g_runtime.direct_allocations.push_back({0,0x10000,0x4000,0,false});
 assert(ExecuteAmmCurrent(9,0x50000000,0x4000,0,3,0)==0);
 assert(ExecuteAmmCurrent(9,0x51000000,0x4000,0,3,0)==0&&created==1);
 auto a=reinterpret_cast<uint32_t*>(0x50000000),b=reinterpret_cast<uint32_t*>(0x51000000);
 *a=0xdeadbeef;assert(*b==0xdeadbeef);*b=0xaabbccdd;assert(*a==0xaabbccdd);
 // Occupied host address is never overwritten, nor registered a second time.
 assert(ExecuteAmmCurrent(9,0x50000000,0x4000,0,3,0)!=0&&*a==0xaabbccdd&&g_runtime.mappings.live==2);
 auto before=mapcalls;
 assert(ExecuteAmmCurrent(9,0x52000000,0x4000,0x30000,3,0)==0x80020003&&mapcalls==before);
 assert(ExecuteAmmCurrent(9,0x52000000,0x4000,0,0x30,0)==0);
 const auto gpu=g_runtime.amm_guest_mappings.back();
 assert(gpu.guest_protection==0&&gpu.gpu_protection==0x30);
 MEMORY_BASIC_INFORMATION info{};assert(VirtualQuery(reinterpret_cast<void*>(gpu.address),&info,sizeof(info)));
 assert(info.Protect==PAGE_NOACCESS);
 g_runtime.active_gpu_memory_contexts=1;
 assert(ExecuteAmmCurrent(10,gpu.address,gpu.byte_count,0,0,0)==0x80020010);
 assert(g_runtime.amm_guest_mappings.back().address==gpu.address);
 g_runtime.active_gpu_memory_contexts=0;
 assert(ExecuteAmmCurrent(10,gpu.address,gpu.byte_count,0,0,0)==0);
 assert(ExecuteAmmCurrent(10,0x50000000,0x8000,0,0,0)==0x80020003); // no unrelated/partial unmap
 assert(ExecuteAmmCurrent(10,0x53000000,0x4000,0,0,0)==0x80020003);
 Lsx4::Translation::HleBridgeRequest r;r.integer_arguments={reinterpret_cast<uint64_t>(&output),0x4000,3,0,0,0x4000};uint64_t result;
 assert(TryMapDirectCurrent(r,result)&&result==0&&output==0x60000000);
 assert(*reinterpret_cast<uint32_t*>(output)==*a); // Kernel direct route shares AMM backing.
 assert(ExecuteAmmCurrent(8,0x54000000,0x4000,0,3,0)==0&&g_runtime.direct_allocations.size()==2);
 assert(ExecuteAmmCurrent(10,0x54000000,0x4000,0,0,0)==0&&g_runtime.direct_allocations.size()==1);
 assert(ExecuteAmmCurrent(10,0x50000000,0x4000,0,0,0)==0&&*b==0xaabbccdd);
 assert(ExecuteAmmCurrent(10,0x51000000,0x4000,0,0,0)==0);
 assert(ExecuteAmmCurrent(10,output,0x4000,0,0,0)==0&&g_runtime.mappings.live==0);
 g_runtime.shutdown_requested=true;assert(ExecuteAmmCurrent(8,0x55000000,0x4000,0,3,0)!=0);
 CloseHandle(physical);
}
''')

    def test_partial_unmap_preserves_owned_survivors_aliases_and_failure_state(self):
        runtime = (CPP / 'runtime_api.cpp').read_text(encoding='utf-8')
        registry = execution.block(runtime, 'struct RegisteredMapping {') + ';\n'
        registry += execution.block(runtime, 'class GuestMappingRegistry {') + ';\n'
        memory = (CPP / 'amm_runtime_memory.inl').read_text(encoding='utf-8')
        functions = execution.block(memory, 'bool RegisterAmmGuestMappingLocked(')
        functions += '\n' + execution.block(memory, 'std::uint32_t ExecuteAmmCurrentLocked(')
        functions += '\n' + execution.block(memory, 'std::uint32_t ExecuteAmmCurrent(')
        self.execute(r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <limits>
#include <map>
#include <mutex>
#include <string>
#include <vector>
constexpr unsigned LSX4_PS5_GUEST_EXECUTE=4;
''' + registry + r'''
struct DirectAllocation{uint64_t offset,byte_count,alignment;int32_t memory_type;bool automatic;};
struct AmmGuestMapping{uint64_t address,byte_count,direct_offset;uint32_t guest_protection;bool automatic;uint32_t gpu_protection{};};
struct Runtime{std::mutex mutex;std::atomic<bool> shutdown_requested=false;
 uint64_t guest_address_limit=UINT64_MAX;GuestMappingRegistry mappings;
 std::vector<AmmGuestMapping> amm_guest_mappings;std::vector<DirectAllocation> direct_allocations;
 int amm_physical_fd=-1;size_t active_gpu_memory_contexts=0;}g_runtime;
constexpr uint64_t Ps5DirectMemorySize=0x100000;
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2;
constexpr int PROT_READ=1,PROT_WRITE=2,PROT_EXEC=4,MAP_SHARED=1;
#define MAP_FAILED reinterpret_cast<void*>(intptr_t(-1))
#define off_t int64_t
bool fail_unmap=false;unsigned unmap_calls=0;uint64_t unmapped_address=0,unmapped_size=0;
int munmap(void* a,size_t n){++unmap_calls;unmapped_address=reinterpret_cast<uint64_t>(a);unmapped_size=n;return fail_unmap?-1:0;}
void* mmap(void*,size_t,int,int,int,int64_t){assert(false);return MAP_FAILED;}
bool AlignUp(uint64_t n,uint64_t a,uint64_t& out){out=(n+a-1)&~(a-1);return true;}
bool RegisterMappingLocked(uint64_t a,uint64_t n,uint32_t p,const char* label,bool internal){
 g_runtime.mappings.Insert({a,n,p,label,internal});return true;}
''' + functions + r'''
int main(){
 constexpr uint64_t a=0x50000000,b=0x60000000;
 g_runtime.direct_allocations.push_back({0x10000,0x10000,0x4000,0,true});
 g_runtime.amm_guest_mappings={{a,0x10000,0x10000,3,true},{b,0x10000,0x10000,3,false}};
 RegisterMappingLocked(a,0x10000,3,"amm",true);RegisterMappingLocked(b,0x10000,3,"amm",true);
 auto generation=g_runtime.mappings.Generation();fail_unmap=true;
 assert(ExecuteAmmCurrent(10,a+0x4000,0x4000,0,0,0)==0x80020010);
 assert(g_runtime.mappings.Generation()==generation&&g_runtime.amm_guest_mappings.size()==2);
 assert(g_runtime.mappings.Find(a,0x10000,3));fail_unmap=false;
 assert(ExecuteAmmCurrent(10,a+0x4000,0x4000,0,0,0)==0);
 assert(unmapped_address==a+0x4000&&unmapped_size==0x4000);
 assert(!g_runtime.mappings.Find(a+0x4000,1,1));
 assert(!g_runtime.mappings.Find(a,0x10000,1));
 assert(g_runtime.mappings.Find(a,0x4000,3)&&g_runtime.mappings.Find(a+0x8000,0x8000,3));
 assert(g_runtime.mappings.Find(b,0x10000,3)&&g_runtime.direct_allocations.size()==1);
 for(auto m:g_runtime.amm_guest_mappings)if(m.address==a+0x8000)assert(m.direct_offset==0x18000&&m.byte_count==0x8000);
 auto calls=unmap_calls;
 // A hole, foreign mapping, or unaligned request cannot be consumed.
 assert(ExecuteAmmCurrent(10,a,0x10000,0,0,0)==0x80020003);
 assert(ExecuteAmmCurrent(10,a+0x4000,0x4000,0,0,0)==0x80020003);
 assert(ExecuteAmmCurrent(10,a+1,0x4000,0,0,0)==0x80020003);
 assert(unmap_calls==calls);
 assert(ExecuteAmmCurrent(10,a,0x4000,0,0,0)==0);
 assert(ExecuteAmmCurrent(10,a+0x8000,0x4000,0,0,0)==0); // prefix split
 assert(g_runtime.mappings.Find(a+0xc000,0x4000,3));
 assert(ExecuteAmmCurrent(10,a+0xc000,0x4000,0,0,0)==0);
 assert(g_runtime.direct_allocations.size()==1); // other alias still owns backing
 assert(ExecuteAmmCurrent(10,b+0xc000,0x4000,0,0,0)==0); // suffix split
 assert(g_runtime.mappings.Find(b,0xc000,3));
 assert(ExecuteAmmCurrent(10,b,0xc000,0,0,0)==0);
 assert(g_runtime.direct_allocations.empty()&&g_runtime.mappings.Size()==0);
 // Adjacent virtual views may have different protection/physical allocations
 // and may have been inserted in any order. Retain offsets at both boundaries.
 g_runtime.direct_allocations={{0x40000,0x8000,0x4000,0,true},{0x70000,0x8000,0x4000,0,true}};
 g_runtime.amm_guest_mappings={{a+0x8000,0x8000,0x70000,1,true},{a,0x8000,0x40000,3,true}};
 RegisterMappingLocked(a+0x8000,0x8000,1,"amm",true);RegisterMappingLocked(a,0x8000,3,"amm",true);
 generation=g_runtime.mappings.Generation();calls=unmap_calls;fail_unmap=true;
 assert(ExecuteAmmCurrent(10,a+0x4000,0x8000,0,0,0)==0x80020010);
 assert(g_runtime.mappings.Generation()==generation&&g_runtime.amm_guest_mappings.size()==2&&g_runtime.direct_allocations.size()==2);
 fail_unmap=false;assert(ExecuteAmmCurrent(10,a+0x4000,0x8000,0,0,0)==0);
 assert(unmap_calls==calls+2&&unmapped_address==a+0x4000&&unmapped_size==0x8000);
 assert(g_runtime.mappings.Find(a,0x4000,3)&&g_runtime.mappings.Find(a+0xc000,0x4000,1));
 assert(!g_runtime.mappings.Find(a+0xc000,1,2)&&!g_runtime.mappings.Find(a+0x4000,1,1));
 for(auto m:g_runtime.amm_guest_mappings){if(m.address==a)assert(m.direct_offset==0x40000);
  else assert(m.address==a+0xc000&&m.direct_offset==0x74000&&m.guest_protection==1);}
 assert(ExecuteAmmCurrent(10,a,0x4000,0,0,0)==0&&g_runtime.direct_allocations.size()==1);
 assert(ExecuteAmmCurrent(10,a+0xc000,0x4000,0,0,0)==0&&g_runtime.direct_allocations.empty());
 // Reject ambiguous overlapping ownership before calling the host, even when
 // Linux could successfully unmap the union. No registry generation changes.
 g_runtime.amm_guest_mappings={{a,0xc000,0,3,false},{a+0x4000,0xc000,0x10000,3,false}};
 generation=g_runtime.mappings.Generation();calls=unmap_calls;
 assert(ExecuteAmmCurrent(10,a,0x10000,0,0,0)==0x80020003);
 assert(unmap_calls==calls&&g_runtime.mappings.Generation()==generation);
 }
''')

    def test_apr_wait_and_amm_producer_same_priority_use_independent_domains(self):
        self.execute('#include "' + (CPP / 'ampr_command_engine.h').as_posix() + '"\n' + r'''
#include <cassert>
#include <cstdlib>
using namespace Lsx4::Ps5Desktop;
int main(){std::atomic<bool> done=false,cancel=false;
 std::thread watchdog([&]{for(int i=0;i<3000&&!done;++i)std::this_thread::sleep_for(std::chrono::milliseconds(1));if(!done)std::abort();});
 AmprCommandEngine engine({});using C=AmprCommandEngine::Command;
 C wait;wait.kind=C::Kind::WaitCounter;wait.source=19;wait.value=7;
 C write;write.kind=C::Kind::WriteCounter;write.source=19;write.value=7;
 auto consumer=engine.Submit(0,{wait},{},{},0);
 auto producer=engine.Submit(0,{write},{},{},1);
 assert(AmprCommandEngine::Wait(consumer,cancel)==0&&AmprCommandEngine::Wait(producer,cancel)==0);
 assert(!engine.Submit(7,{},{}));assert(!engine.Submit(0,{},{},{},2));
 engine.Stop();done=true;watchdog.join();}
''')


if __name__ == '__main__':
    unittest.main()

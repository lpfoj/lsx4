"""Execute production bootstrap/lifecycle functions at an instrumented kernel boundary.

The allocator boundary models first-fit geometry; it does not model the renderer or
prove physical GPU publication. Production memory-manager range tests cover that API.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_fex_host_mmap_lease_execution import compiler_command, function

ROOT = Path(os.environ.get('LSX4_TEST_REPO_ROOT', Path(__file__).resolve().parents[1]))

PREAMBLE = r'''
#define NOMINMAX
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <filesystem>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>
using u64=std::uint64_t;using s64=std::int64_t;using s32=std::int32_t;
constexpr int ANDROID_LOG_INFO=4,ANDROID_LOG_ERROR=6,LSX4_FEX_STATUS_INVALID_STATE=-2;
template<class... T> void NativeLog(T...){ }
void require(bool v,const char*s){if(!v)throw std::runtime_error(s);}
namespace Common {template<class T>T AlignDown(T n,T a){return n&~(a-1);}}
enum class FaultSignalOwner {None,Fex};
enum class FexBootstrapLifecyclePhase {Inactive,Collecting,Deferred,Draining,Complete,Failed};
std::atomic<FaultSignalOwner> g_fault_signal_owner{FaultSignalOwner::None};
std::atomic<FexBootstrapLifecyclePhase> g_fex_bootstrap_lifecycle_phase{FexBootstrapLifecyclePhase::Inactive};
bool fex_active=true,api_committed=false,preload_failure=false,module_failure=false,map_failure=false,wrong_va=false;
bool RuntimeGuestFexActive(){return fex_active;}
namespace Core {
struct Module {enum class LifecycleState{Loaded,Starting,Started};
std::atomic<LifecycleState> lifecycle_state{LifecycleState::Loaded};std::filesystem::path file;};
namespace AeroLib {bool ExecutorUseRealLibcAlloc(){return true;}}
}
namespace Executor::Fex {void* ActiveApi(){return api_committed?reinterpret_cast<void*>(1):nullptr;}}
struct DeferredFexBootstrapLifecycle {Core::Module*module;u64 args{};const void*argp{};void*param{};};
std::vector<DeferredFexBootstrapLifecycle> g_fex_bootstrap_lifecycles;
std::mutex g_fex_bootstrap_lifecycle_mutex;
struct RuntimeMutex{bool locked=false;void lock(){require(!locked,"recursive runtime lock");locked=true;}void unlock(){require(locked,"runtime unlock without owner");locked=false;}};
RuntimeMutex runtime_mutex;
u64 total=0x12c000000,libc_size=0x37f00000;
std::vector<std::pair<u64,u64>> free_ranges;
std::vector<std::string> events;
u64 gnm_physical=~u64{},last_pool=~u64{};
int alloc_calls=0,map_calls=0,releases=0,unmaps=0,module_calls=0,main_calls=0;
u64 alloc(u64 start,u64 end,u64 size,u64 align){
 for(size_t i=0;i<free_ranges.size();++i){auto [lo,hi]=free_ranges[i];
  u64 begin=(std::max(lo,start)+align-1)&~(align-1);
  if(begin>std::min(hi,end)||size>std::min(hi,end)-begin)continue;
  auto pos=free_ranges.erase(free_ranges.begin()+i);
  if(begin+size<hi)pos=free_ranges.insert(pos,{begin+size,hi});
  if(lo<begin)free_ranges.insert(pos,{lo,begin});return begin;
 }return ~u64{};
}
void free_range(u64 base,u64 size){free_ranges.emplace_back(base,base+size);std::sort(free_ranges.begin(),free_ranges.end());
 std::vector<std::pair<u64,u64>> merged;for(auto range:free_ranges){if(!merged.empty()&&merged.back().second==range.first)merged.back().second=range.second;else merged.push_back(range);}free_ranges=merged;}
namespace Libraries::Kernel {
u64 sceKernelGetDirectMemorySize(){return total;}
s32 sceKernelAllocateDirectMemory(s64 lo,s64 hi,u64 size,u64 align,s32 type,s64*out){
 require(!runtime_mutex.locked,"GNM allocation under runtime lock");
 ++alloc_calls;events.push_back("gnm-allocate");
 require(size==0x10000&&align==0x10000&&type==3,"GNM geometry/type changed");
 u64 got=alloc(lo,hi,size,align);if(got==~u64{})return -35;*out=got;gnm_physical=got;return 0;
}
s32 sceKernelCheckedReleaseDirectMemory(u64 base,u64 size){++releases;free_range(base,size);return 0;}
s32 sceKernelMapNamedDirectMemory(void**addr,u64 size,s32 prot,s32 flags,s64 phys,u64 align,const char*name){
 require(!runtime_mutex.locked,"GNM mapping under runtime lock");++map_calls;events.push_back("gnm-map");
 require(reinterpret_cast<u64>(*addr)==0xfe0000000&&size==0x10000&&prot==0x13&&flags==0&&align==0x10000&&std::string(name)=="SceGnmDriver","GNM mapping contract changed");
 if(map_failure)return -1;if(wrong_va)*addr=reinterpret_cast<void*>(0xfd0000000);return 0;
}
s32 sceKernelMunmap(void*,u64){++unmaps;return 0;}
}
Core::Module libc_module,preload_module;
int RunFexGuestModuleLifecycle(Core::Module&m,u64,const void*,void*,int*result){
 require(!runtime_mutex.locked,"module lifecycle under runtime lock");
 if(fex_active)require(api_committed&&g_fault_signal_owner==FaultSignalOwner::Fex,"guest lifecycle before signal/API commit");
 ++module_calls;events.push_back(m.file.string());
 if(module_failure)return -1;
 require(map_calls==0,"GNM initialized before actual preload lifecycle");
 if(&m==&libc_module&&libc_size)require(alloc(0,total,libc_size,0x200000)==0,"libc first allocation displaced");
 *result=0;return 1;
}
bool EnsureMappedEntryModulePreload(std::string&error){
 if(preload_failure){error="preload failed";return false;}
 static bool done=false;if(done)return true;
 libc_module.file="libc";preload_module.file="preload";
 for(auto*m:{&libc_module,&preload_module}){
  if(fex_active&&g_fault_signal_owner!=FaultSignalOwner::Fex)g_fex_bootstrap_lifecycles.push_back({m});
  else{int result=0;if(RunFexGuestModuleLifecycle(*m,0,nullptr,nullptr,&result)!=1)return false;}
 }done=true;return true;
}
'''

HARNESS = r'''
bool Activate(){std::unique_lock lock(runtime_mutex);
__ACTIVATION__
 if(!lifecycle_ok)return false;++main_calls;return true;
}
int main(int argc,char**argv){try{
 std::string mode=argc>1?argv[1]:"nex",error;
 if(mode=="alienation"){total=0x120000000;libc_size=0x70000000;}
 if(mode=="bloodborne"){total=0x120000000;libc_size=0x07400000;}
 if(mode=="small"){total=0x8000;libc_size=0;}
 free_ranges.push_back({0,total});
 if(mode=="ordinary")fex_active=false;
 if(mode=="preload-failure")preload_failure=true;
 bool prepared=EnsureMappedEntryProcessBootstrap(error);
 if(preload_failure){require(!prepared&&alloc_calls==0&&main_calls==0,"failed preload allocated GNM");return 0;}
 require(prepared,"bootstrap preparation failed");
 if(!fex_active){require(module_calls==2&&map_calls==1,"ordinary loader order changed");return 0;}
 require(module_calls==0&&map_calls==0&&alloc_calls==0,"deferred bootstrap ran resources early");
 require(EnsureMappedEntryProcessBootstrap(error)&&g_fex_bootstrap_lifecycles.size()==2,"repeated preparation duplicated callbacks");
 if(mode!="uncommitted"){api_committed=true;g_fault_signal_owner=FaultSignalOwner::Fex;}
 if(mode=="module-failure")module_failure=true;
 if(mode=="map-failure")map_failure=true;
 if(mode=="wrong-va")wrong_va=true;
 bool activated=Activate();
 if(mode=="uncommitted"||mode=="module-failure"){
  require(!activated&&map_calls==0&&alloc_calls==0&&main_calls==0,"failed drain proceeded to GNM/main");return 0;}
 if(mode=="small"){require(!activated&&alloc_calls==0&&main_calls==0,"undersized arena entered main");return 0;}
 if(map_failure||wrong_va){
  require(!activated&&map_calls==1&&releases==1&&main_calls==0,"failed map not unwound");
  require(unmaps==(wrong_va?1:0),"wrong-VA cleanup mismatch");
  map_failure=wrong_va=false;require(Activate(),"cleanup did not permit exact retry");
  require(alloc_calls==2&&map_calls==2&&module_calls==2&&main_calls==1,"retry repeated lifecycle or skipped map");return 0;
 }
 require(activated&&module_calls==2&&alloc_calls==1&&map_calls==1&&main_calls==1,"activation incomplete");
 require(gnm_physical==libc_size,"GNM not first-fit after libc");
 require(events==std::vector<std::string>{"libc","preload","gnm-allocate","gnm-map"},"bootstrap order differs from ordinary loader");
 require(EnsureMappedEntryGnmDriverBootstrap(error),"idempotent GNM failed");
 require(Activate()&&alloc_calls==1&&map_calls==1&&module_calls==2,"repeated activation duplicated resources");
 std::vector<std::pair<u64,u64>> pools;
 if(mode=="nex")pools={{0x83c00000,0x40000},{0x4c000000,0x40000},{0xc000000,0x40000},{0x400000,0x200000},{0x18000000,0x200000}};
 if(mode=="alienation")pools={{0x40000000,0x40000},{0x46000000,0x40000},{0x14000000,0x40000},{0x15f00000,0x4000}};
 if(mode=="bloodborne")pools={{0x20c00000,0x4000},{0x11400000,0x4000},{0x09800000,0x10000},{0x8ef00000,0x10000},{0x37600000,0x10000},{0xa00000,0x4000},{0x600000,0x4000},{0xe00000,0x4000},{0x500000,0x10000},{0x800000,0x10000},{0x900000,0x4000},{0x12800000,0x4000},{0x20000,0x10000}};
 for(auto [size,alignment]:pools){last_pool=alloc(0,total,size,alignment);require(last_pool!=~u64{},"later pool does not fit");}
 if(mode=="nex")require(last_pool==0x114000000,"Nex final pool address changed");
 std::cout<<"PASS "<<mode<<" GNM="<<std::hex<<gnm_physical<<" last="<<last_pool<<" total="<<total<<'\n';return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
'''


class BootstrapLifecycleExecution(unittest.TestCase):
    def test_actual_bootstrap_drain_and_kernel_boundary(self):
        path = Path(os.environ.get('LSX4_BOOTSTRAP_SOURCE', ROOT / 'src/executor/native_runtime_api.cpp'))
        runtime = path.read_text()
        snippets = '\n'.join(function(runtime, signature) for signature in (
            'const char* FexBootstrapLifecyclePhaseName(',
            'bool BeginFexBootstrapLifecycleCollection(',
            'void PauseFexBootstrapLifecycleCollection(',
            'bool FinalizeFexBootstrapLifecycleCollection(',
            'bool EnsureMappedEntryGnmDriverBootstrap(',
            'bool EnsureMappedEntryProcessBootstrap(',
            'bool DrainDeferredFexBootstrapLifecycles(std::string& error) {',
        ))
        if 'enum class GnmDriverPhysicalPlacement' in runtime:
            snippets = function(runtime, 'enum class GnmDriverPhysicalPlacement') + ';\n' + snippets
        activation = runtime.split('            std::string lifecycle_error;', 1)[1]
        activation = 'std::string lifecycle_error;' + activation.split('            if (!lifecycle_ok)', 1)[0]

        failure_tail = runtime.split('            if (!lifecycle_ok)', 1)[1].split('Lsx4FexMappedEntryResultV5', 1)[0]
        self.assertIn('return -25;', failure_tail)
        source = PREAMBLE + snippets + HARNESS.replace('__ACTIVATION__', activation)

        if 'GnmDriverPhysicalPlacement' in runtime:
            source = source.replace('EnsureMappedEntryGnmDriverBootstrap(error),',
                                    'EnsureMappedEntryGnmDriverBootstrap(error,GnmDriverPhysicalPlacement::FirstFit),')
        command, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-bootstrap-order-') as directory:
            directory = Path(directory)
            cpp = directory / 'test.cpp'; cpp.write_text(source)
            binary = directory / ('test.exe' if os.name == 'nt' else 'test')
            args = command + ([str(cpp), '/Fe:' + str(binary)] if msvc else [str(cpp), '-pthread', '-o', str(binary)])
            built = subprocess.run(args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            for mode in ('nex','alienation','bloodborne','ordinary','uncommitted','preload-failure',
                         'module-failure','map-failure','wrong-va','small'):
                with self.subTest(mode=mode):
                    ran = subprocess.run([str(binary),mode], cwd=directory, capture_output=True,text=True,timeout=5)
                    self.assertEqual(ran.returncode,0,ran.stdout+ran.stderr)
                    if ran.stdout: print(ran.stdout.strip())


if __name__ == '__main__':
    unittest.main()

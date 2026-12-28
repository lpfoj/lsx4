"""Execute one coherent HLE semaphore family through restored initial PLT imports."""
from pathlib import Path
import importlib.util
import os
import subprocess
import tempfile
import unittest
from tests.test_pthread_lifetime_execution import function
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT=Path(os.environ.get('LSX4_PLT_TEST_ROOT',str(Path(__file__).resolve().parents[1])))
SRC=ROOT/'funnel-arm/src'
helper=Path(os.environ.get('LSX4_PLT_TEST_HELPER',str(ROOT/'tests/test_prebound_plt_execution.py')))
spec=importlib.util.spec_from_file_location('plt_execution_fixture',helper)
plt=importlib.util.module_from_spec(spec);spec.loader.exec_module(plt)

SEM_PREAMBLE=r'''
#include <chrono>
#include <condition_variable>
#include <memory>
#include <mutex>
#include <thread>
#define __ANDROID__ 1
#define PS4_SYSV_ABI
constexpr s32 ORBIS_KERNEL_SEM_VALUE_MAX=0x7fffffff;
constexpr s32 POSIX_EINVAL=22,POSIX_EAGAIN=35,POSIX_ETIMEDOUT=60,POSIX_EOVERFLOW=84;
constexpr s32 ORBIS_OK=0,ORBIS_KERNEL_ERROR_EINVAL=static_cast<s32>(0x80020016u);
constexpr int ANDROID_LOG_WARN=5;
constexpr int SYS_gettid=0;
static long test_syscall(int){return 1;}
#define syscall test_syscall
struct Pthread {std::string name;};
static thread_local Pthread* g_curthread=nullptr;
static thread_local int guest_errno=0;
static int* __Error(){return &guest_errno;}
static int ErrnoToSceKernelError(int value){return value==0?0:static_cast<s32>(0x80020000u+value);}
struct OrbisKernelTimespec {
 s64 tv_sec,tv_nsec;
 auto TimePoint()const{return std::chrono::system_clock::time_point{std::chrono::duration_cast<std::chrono::system_clock::duration>(std::chrono::seconds(tv_sec)+std::chrono::nanoseconds(tv_nsec))};}
};
constexpr int ORBIS_CLOCK_REALTIME=0;
static int sceKernelClockGettime(int,OrbisKernelTimespec* time){
 const auto now=std::chrono::system_clock::now().time_since_epoch();
 time->tv_sec=std::chrono::duration_cast<std::chrono::seconds>(now).count();
 time->tv_nsec=std::chrono::duration_cast<std::chrono::nanoseconds>(now).count()%1000000000;return 0;
}
namespace AmdGpu{template<class... Args>static void ExecutorEopTraceSemSync(Args...) {}}
static u32 ExecutorEopTraceThreadKind(){return 0;}
static bool UseJitNativeSemaphorePark(){return true;}
static bool ShouldTraceLiveSync(){return false;}
static void RunMonoPendingSignalSafePointFromWait(){}
#define ShouldTraceLiveDirectPosixSem(...) false
#define ShouldBypassLiveMonoSemWait(...) false
#define TraceLivePosixSem(...) do{}while(false)
#define TraceLiveInvalidPosixSemSlot(...) do{}while(false)
#define TraceLivePosixSemDuration(...) do{}while(false)
#define RecordPosixWaitProbe(...) do{}while(false)
#define ErasePosixWaitProbe(...) do{}while(false)
#define BeginLivePosixSemWaitWatch(...) std::shared_ptr<std::atomic_bool>{}
'''

HARNESS=r'''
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
 require(memory.guest!=nullptr,"Code allocation");memory.alias=memory.guest;
 Module module;module.memory=&memory;module.base=VAddr(memory.guest);
 module.elf.headers={{PT_LOAD,PF_READ|PF_EXEC,0,32768},{PT_SCE_RELRO,PF_READ,32768,32768}};
 const std::array<u64,6> targets={u64(&scePthreadSemInit),u64(&scePthreadSemWait),u64(&scePthreadSemPost),u64(&scePthreadSemDestroy),u64(&scePthreadSemTrywait),u64(&scePthreadSemTimedwait)};
 const std::array<const char*,6> names={"init","wait","post","destroy","trywait","timedwait"};
 Loader::SymbolsResolver symbols;
 for(u64 i=0;i<6;++i){
  const u64 entry=0x1000+16*i,slot=32768+8*i;u8* code=memory.guest+entry;
  std::memset(code,0xcc,16);code[0]=0xe9;code[5]=0x90;
  const s32 local_displacement=s32(0x2000-entry-5);std::memcpy(code+1,&local_displacement,4);
  std::memcpy(memory.guest+slot,&entry,8);
  symbols.records.push_back({std::string(names[i])+"#library#1#module#Function","",targets[i]});
  AeroLib::native_targets[targets[i]]=targets[i];
 }
 const std::array<u8,4> old_return_zero{0x48,0x31,0xc0,0xc3};
 std::memcpy(memory.guest+0x2000,old_return_zero.data(),old_return_zero.size());
 Memory::HostProtect(memory.guest,32768,5);
 // All entries are restored while Loaded; no worker can observe mixed
 // representations during relocation and all opaque APIs select one owner.
 for(u64 i=0;i<6;++i){
  elf_relocation relocation;relocation.rel_offset=32768+8*i;elf_symbol symbol;
  const Loader::SymbolRecord resolved=symbols.records[i];
  require(RestorePreboundPltEntry(module,relocation,symbol,true,&symbols,&resolved),"family import not rebound");
  std::memcpy(memory.guest+relocation.rel_offset,&targets[i],8);
 }
 module.lifecycle_state=Module::LifecycleState::Started;
 using Init=int(*)(PthreadSem**,s32,u32,const char*);
 using Unary=int(*)(PthreadSem**);using Timed=int(*)(PthreadSem**,u32);
 const auto init=reinterpret_cast<Init>(memory.guest+0x1000);
 const auto wait=reinterpret_cast<Unary>(memory.guest+0x1010);
 const auto post=reinterpret_cast<Unary>(memory.guest+0x1020);
 const auto destroy=reinterpret_cast<Unary>(memory.guest+0x1030);
 const auto trywait=reinterpret_cast<Unary>(memory.guest+0x1040);
 const auto timedwait=reinterpret_cast<Timed>(memory.guest+0x1050);
 struct alignas(8) Opaque {PthreadSem* slot=nullptr;u64 canary=0x1122334455667788;};
 Opaque sem;
 require(init(&sem.slot,0,0,nullptr)==0 && sem.slot!=nullptr,"HLE init owner");
 require(sem.canary==0x1122334455667788,"opaque neighbor overwritten");
 PthreadSem* native=LoadPthreadSem(&sem.slot);
 std::atomic_int result{-100},called{0};int payload=0;int* published=nullptr;
 std::thread worker([&]{result.store(wait(&sem.slot));if(published!=nullptr && *published==73)++called;});
 const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(2);bool parked=false;
 while(std::chrono::steady_clock::now()<deadline){
  {std::lock_guard lock(native->wait_mutex);parked=native->waiters==1;}
  if(parked)break;std::this_thread::yield();
 }
 // Defer asserts until after joining so a failed regression cannot strand a
 // worker or call std::terminate from a joinable std::thread destructor.
 const bool blocked=parked && result.load()==-100 && called.load()==0;
 payload=73;published=&payload;const int post_result=post(&sem.slot);worker.join();
 require(blocked,"zero-token wait returned before producer publication");
 require(post_result==0 && result.load()==0 && called.load()==1,"producer publication not observed after wait");
 require(native->value.load()==0,"wait did not consume exactly one token");
 require(trywait(&sem.slot)==ErrnoToSceKernelError(POSIX_EAGAIN),"empty trywait fake success");
 require(timedwait(&sem.slot,0)==ErrnoToSceKernelError(POSIX_ETIMEDOUT),"empty timedwait fake success");
 require(post(&sem.slot)==0 && post(&sem.slot)==0,"token posts");
 require(wait(&sem.slot)==0 && wait(&sem.slot)==0 && native->value.load()==0,"exact token consumption");
 require(destroy(&sem.slot)==0 && sem.slot==nullptr,"destroy used other representation");
 require(wait(&sem.slot)==ErrnoToSceKernelError(POSIX_EINVAL),"destroyed wait succeeded");
 require(init(&sem.slot,0,ORBIS_KERNEL_SEM_VALUE_MAX,nullptr)==0,"maximum semaphore init");
 require(post(&sem.slot)==ErrnoToSceKernelError(POSIX_EOVERFLOW),"overflow post succeeded");
 require(native!=sem.slot && sem.canary==0x1122334455667788,"opaque storage lifetime or neighbor");
 require(destroy(&sem.slot)==0,"final destroy");
 std::cout<<"six restored family imports: production Android init/wait/post/destroy/trywait/timedwait; zero-token wait parked until publication, exact tokens/error/overflow, neighbor preserved\n";
#ifdef _WIN32
 VirtualFree(allocation,0,MEM_RELEASE);
#else
 munmap(allocation,131072);
#endif
 return 0;
}catch(const std::exception& error){std::cerr<<error.what()<<'\n';return 1;}}
'''

class PreboundHleFamilyExecutionTests(unittest.TestCase):
    def test_production_android_opaque_family_binding(self):
        text=Path(os.environ.get('LSX4_PLT_TEST_SOURCE',str(SRC/'core/linker.cpp'))).read_text()
        declaration=text[text.index('struct PreboundPltRepair {'):text.index('static std::optional<PreboundPltRepair>')]
        funcs=declaration+'\n'.join(function(text,signature) for signature in (
            'static std::optional<PreboundPltRepair> PlanPreboundPltRepair(',
            'static bool IsAuthoritativeHleResolution(', 'static bool RestorePreboundPltEntry('))
        policy=function((SRC/'core/memory.h').read_text(),'bool HasPhysicalBacking(')
        sem=(SRC/'core/libraries/kernel/threads/semaphore.cpp').read_text()
        sem_struct=sem[sem.index('struct PthreadSem {'):sem.index('\n#ifdef __ANDROID__\nstruct ExecutorPosixWaitProbe')]
        pool='static std::mutex pthread_sem_pool_mutex;\nstatic std::vector<std::unique_ptr<PthreadSem>> pthread_sem_pool;\nstatic std::array<std::mutex,64> pthread_sem_slot_mutexes;\n'
        signatures=['static std::mutex& PthreadSemSlotMutex(', 'static PthreadSem* LoadPthreadSem(',
            'static void StorePthreadSem(', 'static PthreadSem* DetachPthreadSem(',
            'static bool PostPthreadSemToken(']
        signatures += ['s32 PS4_SYSV_ABI posix_sem_'+op+'(' for op in ('init','destroy','wait','post','trywait','timedwait')]
        signatures += ['s32 PS4_SYSV_ABI scePthreadSem'+op+'(' for op in ('Init','Destroy','Wait','Post','Trywait','Timedwait')]
        cpp=plt.PREAMBLE.replace('__HAS_PHYSICAL_BACKING__',policy)+funcs+SEM_PREAMBLE+sem_struct+pool+'\n'.join(function(sem,sig) for sig in signatures)+HARNESS
        command,env,msvc=compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-plt-family-') as tmp:
            folder=Path(tmp);source=folder/'semantic.cpp';binary=folder/('semantic.exe' if os.name=='nt' else 'semantic')
            source.write_text(cpp)
            flags=[str(source),f'/Fe:{binary}'] if msvc else [str(source),'-o',str(binary)]
            build=subprocess.run(command+flags,cwd=tmp,env=env,text=True,capture_output=True,timeout=60)
            self.assertEqual(build.returncode,0,build.stdout+'\n'+build.stderr)
            run=subprocess.run([str(binary)],cwd=tmp,env=env,text=True,capture_output=True,timeout=15)
            self.assertEqual(run.returncode,0,run.stdout+'\n'+run.stderr)
            self.assertIn('six restored family imports',run.stdout)

if __name__=='__main__':unittest.main()

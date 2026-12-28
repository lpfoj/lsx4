"""Execute the actual native NV12 writer against protected guest output pages.

The fixture models PageManager preparation/admission/rearm while the writes run
on real protected host pages. It tests producer integration, exact copied bytes,
padding/neighbors, and balanced rearm; it does not simulate renderer concurrency.
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

from tests.test_pthread_cond_deadline_execution import compiler_command
from tests.test_pthread_lifetime_execution import function

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT/'funnel-arm/src'

PREAMBLE = r'''

#define NOMINMAX
#ifdef _WIN32
#include <windows.h>
#else
#include <sys/mman.h>
#include <signal.h>
#include <unistd.h>
#include <cstdlib>
#endif
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <vector>
#include "common/scope_exit.h"
using u64=std::uint64_t; using u8=std::uint8_t; using u32=std::uint32_t; using s32=std::int32_t; using VAddr=std::uintptr_t;
static void require(bool b,const char* why) { if(!b) throw std::runtime_error(why); }
#define ASSERT(x) require((x),"production assertion")
namespace Common { template<class T> T AlignUp(T n,int a) {return (n+T(a-1)) & ~T(a-1);} }
struct AVFrame { int width,height; u8* data[8]{}; int linesize[8]{}; };
static u8* region=nullptr; static std::size_t region_size=0; static volatile long faults=0;
static std::vector<int> calls;
static VAddr expected_address=0; static std::size_t expected_size=0;
static bool writing=false;
static VAddr page_begin(VAddr a){return a & ~VAddr(4095);}
static VAddr page_end(VAddr a){return (a+4095) & ~VAddr(4095);}

#ifdef _WIN32
static void protect(VAddr address,std::size_t size,DWORD mode) {
 DWORD old; require(VirtualProtect(reinterpret_cast<void*>(page_begin(address)),page_end(address+size)-page_begin(address),mode,&old)!=0,"VirtualProtect");
}
static LONG CALLBACK fault_handler(EXCEPTION_POINTERS* p) {
 if(p->ExceptionRecord->ExceptionCode!=EXCEPTION_ACCESS_VIOLATION || p->ExceptionRecord->ExceptionInformation[0]!=1) return EXCEPTION_CONTINUE_SEARCH;
 VAddr a=p->ExceptionRecord->ExceptionInformation[1];
 if(a<VAddr(region) || a>=VAddr(region)+region_size) return EXCEPTION_CONTINUE_SEARCH;
 DWORD old; if(!VirtualProtect(reinterpret_cast<void*>(page_begin(a)),4096,PAGE_READWRITE,&old)) return EXCEPTION_CONTINUE_SEARCH;
 ++faults; return EXCEPTION_CONTINUE_EXECUTION;
}
static void* install_handler() {return AddVectoredExceptionHandler(1,fault_handler);}
static void remove_handler(void* handler) {RemoveVectoredExceptionHandler(handler);}
static u8* allocate(std::size_t bytes) {return static_cast<u8*>(VirtualAlloc(nullptr,bytes,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));}
static void free_region() {VirtualFree(region,0,MEM_RELEASE);}
#else
constexpr int PAGE_READONLY=PROT_READ, PAGE_READWRITE=PROT_READ|PROT_WRITE;
static void protect(VAddr address,std::size_t size,int mode) {
 require(mprotect(reinterpret_cast<void*>(page_begin(address)),page_end(address+size)-page_begin(address),mode)==0,"mprotect");
}
static struct sigaction old_handler{};
static void fault_handler(int signal,siginfo_t* info,void*) {
 VAddr a=reinterpret_cast<VAddr>(info->si_addr);
 if(a<VAddr(region) || a>=VAddr(region)+region_size || mprotect(reinterpret_cast<void*>(page_begin(a)),4096,PAGE_READWRITE)!=0) std::_Exit(128+signal);
 ++faults;
}
static void* install_handler() {
 require(sysconf(_SC_PAGESIZE)==4096,"this page-fault fixture requires 4 KiB host pages");
 struct sigaction sa{};sa.sa_sigaction=fault_handler;sa.sa_flags=SA_SIGINFO;sigemptyset(&sa.sa_mask);
 return sigaction(SIGSEGV,&sa,&old_handler)==0?&old_handler:nullptr;
}
static void remove_handler(void*) {sigaction(SIGSEGV,&old_handler,nullptr);}
static u8* allocate(std::size_t bytes) {auto* p=mmap(nullptr,bytes,PAGE_READWRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);return p==MAP_FAILED?nullptr:static_cast<u8*>(p);}
static void free_region() {munmap(region,region_size);}
#endif
namespace VideoCore {
 struct BulkGuestWriteThreadState{}; static BulkGuestWriteThreadState state;
 static BulkGuestWriteThreadState* ResolveBulkGuestWriteThreadState(){return &state;}
 struct PageManager {
  static void PrepareBulkGuestWrite(VAddr a,std::size_t n) {
   require(a==expected_address && n==expected_size,"preflight must use exact output range");
   require(calls.empty(),"preflight must precede admission");calls.push_back(1);
   // The real PageManager additionally rendezvous with GpuComm and publishes
   // prior GPU backing. This host fixture models that single preparation.
   protect(a,n,PAGE_READWRITE);
  }
  static void EnterBulkGuestWrite(VAddr a,std::size_t n) {
   require(a==expected_address && n==expected_size && calls==std::vector<int>{1},"balanced admission");
   writing=true;calls.push_back(2);
  }
  static void LeaveBulkGuestWrite(VAddr a,std::size_t n) {
   require(a==expected_address && n==expected_size && writing && calls==std::vector<int>({1,2,3}),"balanced rearm");
   writing=false;protect(a,n,PAGE_READONLY);calls.push_back(4);
  }
 };
 static void BeginBulkGuestWrite(BulkGuestWriteThreadState* s,VAddr a,std::size_t n) {
  require(s==&state && a==expected_address && n==expected_size && writing,"exact TLS write span"); calls.push_back(3);
 }
 static void EndBulkGuestWrite(BulkGuestWriteThreadState* s) {
  require(s==&state && !writing && calls==std::vector<int>({1,2,3,4}),"dirty publication after lease completion");calls.push_back(5);
 }
}

'''

HARNESS = r'''

static void run_case(int width,int height,int offset,bool vdec2,int repetitions) {
 const auto dw=Common::AlignUp(width,64);
 const auto dh=Common::AlignUp(height,16);
 const std::size_t bytes=std::size_t(dw)*dh*3/2;
 region_size=page_end(offset+bytes+4096);
 region=allocate(region_size);
 require(region!=nullptr,"allocate output");
 const int stride=width+32;
 std::vector<u8> y(std::size_t(stride)*height),uv(std::size_t(stride)*(height/2));
 for(std::size_t i=0;i<y.size();++i)y[i]=u8((i*17+3)%251);
 for(std::size_t i=0;i<uv.size();++i)uv[i]=u8((i*29+77)%251);
 AVFrame frame{width,height};frame.data[0]=y.data();frame.data[1]=uv.data();frame.linesize[0]=stride;frame.linesize[1]=stride;
 expected_address=VAddr(region+offset);expected_size=bytes;
 long baseline_faults=0,candidate_faults=0;
 for(int repetition=0;repetition<repetitions;++repetition) {
  protect(VAddr(region),region_size,PAGE_READWRITE);std::memset(region,0xa7,region_size);
  protect(VAddr(region),region_size,PAGE_READONLY);faults=0;
  CopyNV12Baseline(region+offset,frame,u32(bytes));baseline_faults+=faults;
  const std::vector<u8> reference(region,region+region_size);
  protect(VAddr(region),region_size,PAGE_READWRITE);std::memset(region,0xa7,region_size);
  protect(VAddr(region),region_size,PAGE_READONLY);faults=0;calls.clear();
  CopyNV12Data(region+offset,frame,u32(bytes));candidate_faults+=faults;
  require(std::equal(reference.begin(),reference.end(),region),"output or neighboring bytes differ");
  require(calls==std::vector<int>({1,2,3,4,5}) && !writing,"producer must close exactly one full-frame transaction");
  // A later write must fault again: the producer cannot leave guest pages open.
  const long before=faults; *reinterpret_cast<volatile u8*>(region+offset)=0x33;
  require(faults==before+1,"output protection was not rearmed");
 }
 require(candidate_faults==0 && baseline_faults>0,"bulk path must avoid page-by-page write faults");
 std::cout<<width<<'x'<<height<<" vdec2="<<vdec2<<" offset="<<offset<<" frames="<<repetitions<<" baselineFaults="<<baseline_faults<<" candidateFaults="<<candidate_faults<<" byteExact=1 rearmed=1\n";
 free_region();region=nullptr;region_size=0;
}
int main(){try {
 auto* handler=install_handler();require(handler!=nullptr,"fault handler");
 run_case(1920,1080,0,false,149);
 run_case(1920,1080,127,false,3);
 run_case(34,18,127,false,2);
 run_case(34,18,127,true,2);
 run_case(2,2,4095,true,2);
 remove_handler(handler);
 return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}

'''

class AvPlayerBulkWriteExecutionTests(unittest.TestCase):
    def test_production_nv12_exact_output_and_protection_rearm(self):
        path = SRC/'core/libraries/avplayer/avplayer_source.cpp'
        production = function(path.read_text(encoding='utf-8'), 'static void CopyNV12Data(')
        layout = function(path.read_text(encoding='utf-8'), 'struct Nv12Layout') + ';\n' + function(path.read_text(encoding='utf-8'), 'static Nv12Layout GetNv12Layout(')
        baseline = production.replace('CopyNV12Data(', 'CopyNV12Baseline(', 1)
        cpp = PREAMBLE + layout + '\n#undef __ANDROID__\n' + baseline + '\n#define __ANDROID__ 1\n' + production + HARNESS
        command, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-av-bulk-') as tmp:
            folder=Path(tmp); source=folder/'semantic.cpp'
            binary=folder/('semantic.exe' if os.name=='nt' else 'semantic')
            source.write_text(cpp,encoding='utf-8')
            flags=[f'/I{SRC}',str(source),f'/Fe:{binary}'] if msvc else ['-I',str(SRC),str(source),'-o',str(binary)]
            build=subprocess.run(command+flags,cwd=folder,env=env,text=True,capture_output=True,timeout=60)
            self.assertEqual(build.returncode,0,build.stdout+'\n'+build.stderr)
            run=subprocess.run([str(binary)],cwd=folder,env=env,text=True,capture_output=True,timeout=60)
            self.assertEqual(run.returncode,0,run.stdout+'\n'+run.stderr)
            self.assertIn('frames=149 baselineFaults=113985 candidateFaults=0 byteExact=1 rearmed=1',run.stdout)
            self.assertEqual(run.stdout.count('byteExact=1 rearmed=1'),5)

if __name__=='__main__':
    unittest.main()

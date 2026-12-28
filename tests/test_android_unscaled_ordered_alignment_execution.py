"""Execute production SIGBUS repair, including the observed STLUR XZR,[X20]."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command
from tests.test_guest_inline_signal_poll_execution import function

ROOT = Path(__file__).resolve().parents[1]

class OrderedAlignment(unittest.TestCase):
    def test_encoding_against_ndk_assembler(self):
        binpath=Path(r'C:\Users\Litesav\AppData\Local\Android\Sdk\ndk\29.0.14206865\toolchains\llvm\prebuilt\windows-x86_64\bin')
        if not (binpath/'clang.exe').exists():
            self.skipTest('Android NDK assembler not installed here')
        with tempfile.TemporaryDirectory(prefix='lsx4-ordered-encoding-') as directory:
            asm,obj=Path(directory)/'test.s',Path(directory)/'test.o'
            asm.write_text('.text\nstlur xzr, [x20]\nstlur x3, [x20, #-7]\nldapur w3, [x20, #255]\n')
            subprocess.run([str(binpath/'clang.exe'),'--target=aarch64-linux-android',
                '-march=armv8.4-a','-c',str(asm),'-o',str(obj)],check=True,capture_output=True)
            dump=subprocess.check_output([str(binpath/'llvm-objdump.exe'),'-s','-j','.text',str(obj)],text=True)
            self.assertIn('9f0200d9',dump)

            expected=[(3<<30)|0x19000000|(((-7)&511)<<12)|(20<<5)|3,
                      (2<<30)|0x19400000|(255<<12)|(20<<5)|3]
            for word in expected:
                self.assertIn(word.to_bytes(4,'little').hex(),dump)

    def test_production_handler_ordered_copies_and_addressing(self):
        source = (ROOT/'funnel-arm/src/core/signals.cpp').read_text()
        body = function(source, 'static bool TryFixupMisalignedReleaseAcquire(')
        harness = r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
constexpr int SIGBUS=7, SIGSEGV=11, BUS_ADRALN=1, ANDROID_LOG_WARN=5;
constexpr int O_WRONLY=1,O_CREAT=2,O_APPEND=4;
struct siginfo_t {int si_code;};
struct Context {std::uint64_t regs[31]{},sp{},pc{};};
struct ucontext_t {Context uc_mcontext;};
std::uintptr_t unmapped=0;
int mincore(void* p, std::size_t, unsigned char*) {
 return reinterpret_cast<std::uintptr_t>(p)==unmapped ? -1 : 0;
}
int __android_log_print(int,const char*,const char*,...){return 0;}
int open(const char*,int,int){return -1;}
int write(int,const char*,std::size_t){return 0;}
int close(int){return 0;}
@BODY@
int main(){
 alignas(4096) std::array<unsigned char,8192> data;
 constexpr std::uint64_t pattern=0xfedcba9876543210ULL;
 siginfo_t info{BUS_ADRALN};
 auto invoke=[&](std::uint32_t instruction, std::uint64_t base, bool load,
                 unsigned width, int offset, bool sp=false, bool zero=false){
   data.fill(0xa5);
   const auto address=base+offset;
   if(load) std::memcpy(reinterpret_cast<void*>(address),&pattern,width);
   ucontext_t context{};
   context.uc_mcontext.pc=reinterpret_cast<std::uintptr_t>(&instruction);
   context.uc_mcontext.regs[20]=base;
   context.uc_mcontext.sp=base;
   context.uc_mcontext.regs[3]=pattern;
   const auto old_pc=context.uc_mcontext.pc;
   assert(TryFixupMisalignedReleaseAcquire(SIGBUS,&info,&context));
   assert(context.uc_mcontext.pc==old_pc+4);
   std::uint64_t actual=0;
   std::memcpy(&actual,reinterpret_cast<void*>(address),width);
   const auto mask=width==8 ? ~std::uint64_t{} : ((std::uint64_t{1}<<(width*8))-1);
   assert(actual==((zero?0:pattern)&mask));
   assert(*(reinterpret_cast<unsigned char*>(address)-1)==0xa5);
   assert(*(reinterpret_cast<unsigned char*>(address)+width)==0xa5);
   if(load) assert(context.uc_mcontext.regs[3]==(pattern&mask));
 };
 const auto base=reinterpret_cast<std::uintptr_t>(data.data()+2048);
 for(unsigned size=1;size<=3;++size){
   for(int offset : {-255,-7,1,255}){
     auto imm=(static_cast<std::uint32_t>(offset)&511)<<12;
     for(bool load : {false,true}){
       auto instruction=(size<<30)|(load?0x19400000u:0x19000000u)|imm|(20u<<5)|3u;
       invoke(instruction,base,load,1u<<size,offset);
     }
   }
   invoke((size<<30)|0x19000000u|(1u<<12)|(31u<<5)|3u,base,false,1u<<size,1,true);
   invoke((size<<30)|0x089FFC00u|(20u<<5)|3u,base+1,false,1u<<size,0);
   invoke((size<<30)|0x08DFFC00u|(20u<<5)|3u,base+1,true,1u<<size,0);
 }
 // Exact live TLOU instruction/address alignment, and a cross-page store.
 invoke(0xd900029fu,base+239,false,8,0,false,true);
 invoke(0xd9000283u,reinterpret_cast<std::uintptr_t>(data.data()+4093),false,8,0);
 for(std::uint32_t instruction : {0xd9400283u,0xd9000283u,0x19000283u,0x1e000000u,0xd9800283u}){
   ucontext_t c{}; c.uc_mcontext.pc=reinterpret_cast<std::uintptr_t>(&instruction);
   c.uc_mcontext.regs[20]=base;
   const auto old=c.uc_mcontext.pc;
   assert(!TryFixupMisalignedReleaseAcquire(SIGBUS,&info,&c));
   assert(c.uc_mcontext.pc==old);
 }
 std::uint32_t instruction=0xd900029fu;
 ucontext_t c{}; c.uc_mcontext.pc=reinterpret_cast<std::uintptr_t>(&instruction);
 c.uc_mcontext.regs[20]=base+1;
 assert(!TryFixupMisalignedReleaseAcquire(SIGSEGV,&info,&c));
 unmapped=base&~std::uintptr_t{4095};
 assert(!TryFixupMisalignedReleaseAcquire(SIGBUS,&info,&c));
 std::puts("ordered alignment: legacy, RCpc2 signed offsets, widths, SP/XZR, bounds PASS");
}
'''.replace('@BODY@', body)
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-ordered-align-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(harness)
            args=[str(cpp),f'/Fe:{exe}'] if msvc else [str(cpp),'-o',str(exe)]
            built=subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(built.returncode,0,built.stdout+built.stderr)
            run=subprocess.run([str(exe)],capture_output=True,text=True,timeout=15)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            print(run.stdout.strip())

if __name__=='__main__':
    unittest.main()

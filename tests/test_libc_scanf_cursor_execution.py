"""Execute the production scanf parser with read-only va_list metadata.

Native synthetic descriptors are readable host memory, but are deliberately
outside the guest write domain. Only actual guest output spans admit writes.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
STUBS = ROOT / 'funnel-arm/src/core/aerolib/stubs.cpp'

PREAMBLE = r'''
#define NOMINMAX
#include <algorithm>
#include <array>
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cctype>
#include <limits>
#include <string>
#include <string_view>
#include <vector>
#include <iostream>
#include <stdexcept>
#include <type_traits>
#ifdef _WIN32
#include <windows.h>
#else
#include <sys/uio.h>
#include <unistd.h>
#endif
using u64=std::uint64_t; using u32=std::uint32_t; using s64=std::int64_t;
static int g_executor_libc_errno;
static int denied_writes=0;
static u64 guest_overflow=0;
static std::vector<std::pair<u64,std::size_t>> outputs;
static void require(bool ok,const char*why){if(!ok){std::cerr<<why<<"\n";std::exit(1);}}
static bool ExecutorCopyFromGuestFileBuffer(void* dst,u64 src,std::size_t size){
#ifdef _WIN32
 SIZE_T copied{};
 return ReadProcessMemory(GetCurrentProcess(),reinterpret_cast<void*>(src),dst,size,&copied)&&copied==size;
#else
 iovec local{dst,size},remote{reinterpret_cast<void*>(src),size};
 return process_vm_readv(getpid(),&local,1,&remote,1,0)==static_cast<ssize_t>(size);
#endif
}
static bool ExecutorCopyToGuestFileBuffer(u64 dst,const void*src,std::size_t size){
 for(auto [p,n]:outputs)if(dst>=p&&dst-p<=n&&size<=n-(dst-p)){
  std::memcpy(reinterpret_cast<void*>(dst),src,size);return true;
 }
 ++denied_writes;return false;
}
static std::string ExecutorReadGuestString(u64 src,std::size_t limit){
 return std::string(reinterpret_cast<char*>(src),std::min(limit,std::strlen(reinterpret_cast<char*>(src))));
}
static u64 ExecutorCurrentGuestVarargOverflowArea(){return guest_overflow;}
'''

CASES = r'''
int main(){
 int a=0x77777777,b=0x10d94e40;
 outputs={{reinterpret_cast<u64>(&a),sizeof(a)},{reinterpret_cast<u64>(&b),sizeof(b)}};
 auto n=ExecutorLibcSscanf(reinterpret_cast<u64>("pass_1_2"),reinterpret_cast<u64>("pass_%d_%d"),
                         reinterpret_cast<u64>(&a),reinterpret_cast<u64>(&b),0,0);
 require(n==2&&a==1&&b==2,"direct scanf must advance both output arguments");
 require(denied_writes==0,"private native va_list must never enter guest write path");

 std::array<int,7> values{};
 std::array<u64,3> tail{reinterpret_cast<u64>(&values[4]),reinterpret_cast<u64>(&values[5]),reinterpret_cast<u64>(&values[6])};
 guest_overflow=reinterpret_cast<u64>(tail.data());
 outputs={{reinterpret_cast<u64>(values.data()),sizeof(values)}};
 n=ExecutorLibcSscanf(reinterpret_cast<u64>("1 2 3 4 5 6 7"),reinterpret_cast<u64>("%d%d%d%d%d%d%d"),
   reinterpret_cast<u64>(&values[0]),reinterpret_cast<u64>(&values[1]),reinterpret_cast<u64>(&values[2]),reinterpret_cast<u64>(&values[3]));
 require(n==7&&values==std::array<int,7>{1,2,3,4,5,6,7},"register-to-overflow transition advances once");
 guest_overflow=0;

 int count=-1; short narrow_value=0; long long large=0; char word[8]{}; float real=0;
 std::array<u64,6> args{reinterpret_cast<u64>(&narrow_value),reinterpret_cast<u64>(&large),reinterpret_cast<u64>(word),reinterpret_cast<u64>(&real),reinterpret_cast<u64>(&count),0};
 struct Va {u32 gp,fp;u64 overflow,save;} va{0,48,0,reinterpret_cast<u64>(args.data())};
 const Va unchanged=va;
 outputs={{reinterpret_cast<u64>(&narrow_value),sizeof(narrow_value)},{reinterpret_cast<u64>(&large),sizeof(large)},
          {reinterpret_cast<u64>(word),sizeof(word)},{reinterpret_cast<u64>(&real),sizeof(real)},
          {reinterpret_cast<u64>(&count),sizeof(count)}};
 auto result=ExecutorScanText("drop -12 4294967297 abc 1.5","%*s %hd %lld %3[a-z] %f%n",reinterpret_cast<u64>(&va));
 require(result.assignments==4&&narrow_value==-12&&large==4294967297LL&&std::string(word)=="abc"&&real==1.5f&&count==27,
         "suppression, width, numeric sizes and percent-n preserve cursor semantics");
 require(std::memcmp(&unchanged,&va,sizeof(va))==0,"vscanf consumes local copy of descriptor");

 a=0;b=99;args={reinterpret_cast<u64>(&a),reinterpret_cast<u64>(&b),0,0,0,0};
 va={0,48,0,reinterpret_cast<u64>(args.data())};
 outputs={{reinterpret_cast<u64>(&a),sizeof(a)}};
 result=ExecutorScanText("17 23","%d %d",reinterpret_cast<u64>(&va));
 require(result.assignments==1&&a==17&&b==99,"unwritable output must not count a conversion");
 const int failed_output_count=denied_writes;
 require(failed_output_count==1,"only genuine output write was denied");

 outputs={{reinterpret_cast<u64>(&a),sizeof(a)},{reinterpret_cast<u64>(&b),sizeof(b)}};
 a=0;b=0;std::size_t consumed=0;bool input_failure=false;
 require(ExecutorScanTextForFile("9 10 rest","%d %d",reinterpret_cast<u64>(&va),&consumed,&input_failure)==2&&
         a==9&&b==10&&consumed==4&&!input_failure,"file scanner shares correct consumption");
 require(ExecutorLibcVsscanf(reinterpret_cast<u64>(""),reinterpret_cast<u64>("%d"),reinterpret_cast<u64>(&va))==EOF,
         "EOF before assignment");
 require(ExecutorLibcVsscanf(reinterpret_cast<u64>("x"),reinterpret_cast<u64>("%d"),reinterpret_cast<u64>(&va))==0,
         "matching failure is not EOF");

 for(u64 bad:{u64{0},u64{1},std::numeric_limits<u64>::max()-15}){
  ExecutorGuestVaCursor cursor{bad};require(cursor.NextPointer()==0,"invalid descriptor rejected");
 }
 va={7,48,0,reinterpret_cast<u64>(args.data())};
 ExecutorGuestVaCursor unaligned{reinterpret_cast<u64>(&va)};
 require(unaligned.NextPointer()==0,"misaligned GP offset rejected");
 va={40,48,0,std::numeric_limits<u64>::max()-8};
 ExecutorGuestVaCursor wrapped{reinterpret_cast<u64>(&va)};
 require(wrapped.NextPointer()==0,"register address overflow rejected");
 va={48,48,std::numeric_limits<u64>::max()-3,0};
 ExecutorGuestVaCursor wrapped_tail{reinterpret_cast<u64>(&va)};
 require(wrapped_tail.NextPointer()==0,"overflow area wrap rejected");
 require(denied_writes==failed_output_count,"va_list metadata stayed read-only in every path");
 std::cout<<"PASS: direct outputs, GP/stack transition, vscanf copy, scanf formats, file consumption, invalid ranges\n";
}
'''


class ScanfCursorExecution(unittest.TestCase):
    def test_production_scanf_cursor(self):
        source=STUBS.read_text(encoding='utf-8')
        builder=source[source.index('struct ExecutorDirectGuestVaList {'):source.index('static void ExecutorLogFormattedCopy')]
        scanner=source[source.index('enum class ExecutorScanLength {'):source.index('extern "C" s64 ExecutorFiosFHReadvSync')]
        with tempfile.TemporaryDirectory(prefix='lsx4-scanf-') as temp:
            directory=Path(temp)
            cpp=directory/'test.cpp';binary=directory/'test.exe'
            cpp.write_text(PREAMBLE+builder+scanner+CASES,encoding='utf-8')
            command,env,msvc=compiler_command()
            args=command+([str(cpp),'/Fe:'+str(binary),'/Fo:'+str(directory/'test.obj')]
                          if msvc else [str(cpp),'-o',str(binary)])
            built=subprocess.run(args,env=env,cwd=directory,capture_output=True,text=True,errors="replace")
            self.assertEqual(built.returncode,0,built.stdout+built.stderr)
            run=subprocess.run([str(binary)],cwd=directory,capture_output=True,text=True,errors="replace")
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            self.assertIn('PASS:',run.stdout)


if __name__=='__main__':
    unittest.main()

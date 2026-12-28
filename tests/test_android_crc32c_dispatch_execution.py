"""Real checksum code against a bitwise oracle, optionally on physical ARM64."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT=Path(__file__).resolve().parents[1]
PROGRAM=r'''
#include "common/crc32c_checksum.h"
#include <cassert>
#include <cstdio>
#include <vector>
using u32=std::uint32_t;using u64=std::uint64_t;
u32 byte(u32 c,unsigned char b){c^=b;for(int i=0;i<8;i++)c=(c>>1)^((0u-(c&1))&0x82f63b78u);return c;}
u32 word(u32 c,u64 b,int n){for(int i=0;i<n;i++){c=byte(c,b&255);b>>=8;}return c;}
u64 range(const unsigned char* p,size_t n){u32 a=~0u,b=~0u;size_t i=0;
 for(;n-i>=16;i+=16){for(int j=0;j<8;j++){a=byte(a,p[i+j]);b=byte(b,p[i+j+8]);}}
 for(;i<n;i++)a=byte(a,p[i]);return (u64(a)<<32)|(b^u32(n));}
u64 page(const unsigned char* p,size_t n){u32 c[4]={~0u,~0u,~0u,~0u};size_t q=n/4;
 for(int j=0;j<4;j++)for(size_t i=0;i<q;i++)c[j]=byte(c[j],p[j*q+i]);
 return (u64(word(c[0],c[1],4))<<32)|word(c[2],c[3],4);}
int main(){
std::vector<unsigned char> data(65536+64);u64 seed=12345;
for(auto& b:data){seed^=seed<<13;seed^=seed>>7;seed^=seed<<17;b=seed;}
for(int off=0;off<16;off++){
 auto p=data.data()+off;
 for(size_t n=0;n<260;n++){auto expected=range(p,n);
  assert(Common::Crc32c::RangePortable(p,n)==expected);assert(Common::Crc32c::Range(p,n)==expected);
#if defined(__aarch64__) && defined(__linux__)
  if(Common::Crc32c::HardwareAvailable())assert(Common::Crc32c::RangeHardware(p,n)==expected);
#endif
 }
 for(size_t n:{512u,4096u,16384u,65536u})assert(Common::Crc32c::Range(p,n)==range(p,n));
 for(size_t n:{64u,4096u,16384u}){
  auto expected=page(p,n);assert(Common::Crc32c::PagePortable(p,n)==expected);
#if defined(__aarch64__) && defined(__linux__)
  if(Common::Crc32c::HardwareAvailable())assert(Common::Crc32c::PageHardware(p,n)==expected);
#endif
 }
 assert(Common::Crc32c::Page<4096>(p)==page(p,4096));
 assert(Common::Crc32c::Page<16384>(p)==page(p,16384));
}
std::printf("CRC32C PASS bit_exact=1 unaligned=16 hardware_available=%d\n",Common::Crc32c::HardwareAvailable());
}
'''


class Crc32cDispatch(unittest.TestCase):
    def test_actual_header_matches_independent_oracle(self):
        compiler,env,msvc=compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-crc32c-') as temp:
            folder=Path(temp);unit=folder/'check.cpp';unit.write_text(PROGRAM)
            binary=folder/('check.exe' if msvc else 'check')
            args=[*compiler,'/UNDEBUG','/I'+str(ROOT/'funnel-arm/src'),str(unit),'/Fe:'+str(binary)] if msvc else [
                *compiler,'-UNDEBUG','-I'+str(ROOT/'funnel-arm/src'),str(unit),'-o',str(binary)]
            subprocess.run(args,cwd=folder,env=env,check=True,capture_output=True)
            subprocess.run([str(binary)],check=True)


if __name__=='__main__':unittest.main()

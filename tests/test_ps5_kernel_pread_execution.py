"""Production PS5 positional read: fd ownership, full bounds, EOF and EINTR.

The host pread syscall is doubled on Windows; no guest data is fabricated in
production. The test double checks offsets/counts and leaves FILE position alone.
"""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5KernelPread(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_production_positional_read_and_errors(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        fn = execution.block(source, 'bool TryGuestKernelPread(')
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <limits>
#include <mutex>
#include <new>
#include <vector>
#define off_t int64_t
#define ssize_t int64_t
constexpr unsigned LSX4_PS5_GUEST_WRITE=2;
struct GuestKernelFile{int handle;FILE* stream;};
struct {std::mutex mutex;std::vector<GuestKernelFile> kernel_files;}g_runtime;
std::array<uint8_t,32> output{};unsigned calls=0,writes=0;bool interrupted=false,fail_write=false;
int io_error=0;int expected_fd=42;
bool HasAccessLocked(uint64_t a,uint64_t n,unsigned p){
 assert(p==2);auto base=reinterpret_cast<uint64_t>(output.data());
 return a>=base&&a-base<=output.size()&&n<=output.size()-(a-base);}
bool TryWriteGuestBytes(uint64_t a,const void* b,size_t n){++writes;
 if(fail_write||!HasAccessLocked(a,n,2))return false;std::memcpy(reinterpret_cast<void*>(a),b,n);return true;}
uint64_t OrbisError(uint32_t e){return static_cast<uint64_t>(static_cast<int64_t>(static_cast<int32_t>(e)));}
int TestFileno(FILE* f){assert(f==g_runtime.kernel_files[0].stream);return expected_fd;}
int64_t TestPread(int fd,void* b,size_t n,int64_t off){++calls;assert(fd==42);
 if(interrupted){interrupted=false;errno=EINTR;return -1;}
 if(io_error){errno=io_error;return -1;}
 const char* data="0123456789";if(off>=10)return 0;
 auto count=std::min<size_t>(n,10-static_cast<size_t>(off));std::memcpy(b,data+off,count);return static_cast<int64_t>(count);}
#define pread TestPread
#define fileno TestFileno
''' + fn + r'''
int main(){FILE* stream=std::tmpfile();assert(stream);std::fwrite("abcdef",1,6,stream);std::fseek(stream,2,SEEK_SET);
 g_runtime.kernel_files.push_back({67,stream});uint64_t result=0;auto address=reinterpret_cast<uint64_t>(output.data());
 assert(TryGuestKernelPread(67,address,4,3,result)&&result==4&&calls==1&&writes==1);
 assert(std::memcmp(output.data(),"3456",4)==0&&std::ftell(stream)==2);
 interrupted=true;assert(TryGuestKernelPread(67,address,20,8,result)&&result==2&&calls==3);
 assert(std::memcmp(output.data(),"89",2)==0&&std::ftell(stream)==2);
 auto before=writes;assert(TryGuestKernelPread(67,address,4,100,result)&&result==0&&writes==before);
 auto before_calls=calls;
 assert(TryGuestKernelPread(67,address+30,4,0,result)&&result==OrbisError(0x8002000e)&&calls==before_calls);
 assert(TryGuestKernelPread(67,0,4,0,result)&&result==OrbisError(0x8002000e)&&calls==before_calls);
 assert(TryGuestKernelPread(68,address,4,0,result)&&result==OrbisError(0x80020009)&&calls==before_calls);
 assert(TryGuestKernelPread(67,address,4,-1,result)&&result==OrbisError(0x80020016)&&calls==before_calls);
 assert(TryGuestKernelPread(67,address,UINT64_MAX,0,result)&&result==OrbisError(0x80020016)&&calls==before_calls);
 assert(TryGuestKernelPread(67,0,0,0,result)&&result==0&&calls==before_calls);
 io_error=EIO;assert(TryGuestKernelPread(67,address,4,0,result)&&result==OrbisError(0x80020005));
 io_error=EBADF;assert(TryGuestKernelPread(67,address,4,0,result)&&result==OrbisError(0x80020009));
 io_error=EINVAL;assert(TryGuestKernelPread(67,address,4,0,result)&&result==OrbisError(0x80020016));
 io_error=0;fail_write=true;assert(TryGuestKernelPread(67,address,4,0,result)&&result==OrbisError(0x8002000e));
 assert(std::ftell(stream)==2);std::fclose(stream);
}
''')
        self.assertIn('::pread(::fileno(found->stream)', fn)
        self.assertNotIn('fseek', fn)
        self.assertIn('std::lock_guard lock{g_runtime.mutex}', fn)
        preference = execution.block(source, 'bool PreferPs5BuiltinHle(')
        self.assertIn('"+r3rMFwItV4"', preference)
        dispatch = execution.block(source, 'bool TryInvokeBuiltinHle(')
        self.assertIn('symbol == "+r3rMFwItV4"', dispatch)
        self.assertIn('request.integer_arguments[3]', dispatch)


if __name__ == '__main__':
    unittest.main()

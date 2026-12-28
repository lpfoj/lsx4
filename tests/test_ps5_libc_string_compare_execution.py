"""Execute PS5 strcmp/strncmp dispatch with arbitrary unused third argument."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5LibcStringCompare(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_nids_match_independent_libc_registration(self):

        source = (ROOT / "funnel-arm/src/core/libraries/libc_internal/libc_internal_str.cpp").read_text()
        self.assertRegex(source, r'LIB_FUNCTION\("Ovb2dSJOAuE"[^\n]+internal_strcmp\)')
        self.assertRegex(source, r'LIB_FUNCTION\("aesyjrHVWy4"[^\n]+internal_strncmp\)')

    def test_two_and_three_argument_abi_unsigned_bytes_and_faults(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        branch = execution.block(runtime, 'if (symbol == "aesyjrHVWy4" || symbol == "Ovb2dSJOAuE")')
        self.execute('#include "' + (ROOT / "src/executor/ps5_desktop/guest_string_compare.h").as_posix() + '"\n' + r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstring>
#include <string>
#include <string_view>
#include <unordered_map>
struct Runtime { std::atomic<bool> scoped_dispatch_failed{},shutdown_requested{}; } g_runtime;
struct Request { std::array<uint64_t,6> integer_arguments{}; };
constexpr int LSX4_PS5_EXECUTE_INTERNAL_ERROR=-9;
std::unordered_map<uint64_t,uint8_t> bytes;
unsigned reads=0,completed=0;
std::string status;
bool TryReadGuestBytes(uint64_t addr,void* out,size_t size) {
 assert(size==1);++reads;
 auto it=bytes.find(addr);if(it==bytes.end())return false;
 std::memcpy(out,&it->second,1);return true;
}
void SetRuntimeStatus(std::string text) { status=std::move(text); }
bool CompletePs5GuestExecution(uint64_t result) {
 assert(result==uint64_t(LSX4_PS5_EXECUTE_INTERNAL_ERROR));++completed;return true;
}
bool Dispatch(std::string_view symbol,const Request& request,uint64_t& result) {
''' + branch + r'''
 return false;
}
void Put(uint64_t base,std::string_view s) {
 for(auto c:s) bytes[base++]=uint8_t(c);
 bytes[base]=0;
}
int main() {
 uint64_t result{};Request request;
 request.integer_arguments[0]=0x1000;request.integer_arguments[1]=0x2000;
 Put(0x1000,"alpha");Put(0x2000,"alpine");
 for(auto unused:{0ull,1ull,3ull,UINT64_MAX}) {
  request.integer_arguments[2]=unused;
  assert(Dispatch("Ovb2dSJOAuE",request,result));
  assert(int64_t(result)<0); // mismatch is after prefix: unused RDX cannot truncate strcmp
 }
 for(uint64_t n:{0,1,2,3,4,6}) {
  request.integer_arguments[2]=n;
  assert(Dispatch("aesyjrHVWy4",request,result));
  assert((n<=3&&result==0)||(n>3&&int64_t(result)<0));
 }
 Put(0x2000,"alpha");reads=0;
 assert(Dispatch("Ovb2dSJOAuE",request,result)&&result==0&&reads==12);
 bytes.clear();Put(0x1000,std::string(1,char(0xff)));Put(0x2000,std::string(1,char(0x80)));
 assert(Dispatch("Ovb2dSJOAuE",request,result)&&result==127);
 // n=0 does not read either pointer, even if neither maps to guest memory.
 bytes.clear();reads=0;request.integer_arguments[2]=0;
 assert(Dispatch("aesyjrHVWy4",request,result)&&result==0&&reads==0);
 // NUL at a mapping boundary and exact n need no byte beyond that boundary.
 bytes[0x1000]=0;bytes[0x2000]=0;
 assert(Dispatch("Ovb2dSJOAuE",request,result)&&result==0);
 bytes[0x1000]='a';bytes[0x2000]='a';request.integer_arguments[2]=1;
 assert(Dispatch("aesyjrHVWy4",request,result)&&result==0);
 assert(completed==0&&!g_runtime.shutdown_requested);
 assert(Dispatch("Ovb2dSJOAuE",request,result)); // missing next byte is not equality
 assert(result==uint64_t(LSX4_PS5_EXECUTE_INTERNAL_ERROR));
 assert(completed==1&&g_runtime.shutdown_requested&&g_runtime.scoped_dispatch_failed);
 assert(status.find("invalid guest memory")!=std::string::npos);
 int32_t compare{};
 bytes.clear();bytes[UINT64_MAX]='x';bytes[7]='x';
 assert(!Lsx4::Ps5Desktop::CompareGuestStrings(UINT64_MAX,7,2,TryReadGuestBytes,compare));
 // No old 16 MiB truncation: a late mismatch is still observed without allocation.
 constexpr uint64_t length=16*1024*1024+1;
 auto synthetic=[](uint64_t a,void* out,size_t n) {
  assert(n==1);auto v=uint8_t(a==length?'z':'a');std::memcpy(out,&v,1);return true;
 };
 assert(Lsx4::Ps5Desktop::CompareGuestStrings(0,2*length,length+1,synthetic,compare)&&compare>0);
}
''')


if __name__ == "__main__":
    unittest.main()

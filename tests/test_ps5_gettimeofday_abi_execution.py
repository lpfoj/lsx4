"""Execute the real PS5 time dispatch against the independent one/two-arg ABI."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5GettimeofdayAbi(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_independent_kernel_and_posix_signatures(self):
        source = (ROOT / 'funnel-arm/src/core/libraries/kernel/time.cpp').read_text()
        self.assertRegex(source, r'sceKernelGettimeofday\(OrbisKernelTimeval\* tp\)')
        self.assertRegex(source, r'posix_gettimeofday\(OrbisKernelTimeval\* tp, OrbisKernelTimezone\* tz\)')
        self.assertRegex(source, r'LIB_FUNCTION\("ejekcaNQNq0"[^\n]+sceKernelGettimeofday\)')
        self.assertRegex(source, r'LIB_FUNCTION\("n88vx3C5nW8"[^\n]+posix_gettimeofday\)')

    def test_kernel_does_not_write_stale_rsi_posix_still_writes_timezone(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        branch = execution.block(source, 'if (symbol == "ejekcaNQNq0" ||')
        self.execute(r'''
#include <array>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <limits>
#include <string_view>
#include <vector>
struct Request { std::array<uint64_t,6> integer_arguments{}; };
alignas(16) std::array<unsigned char,80> memory;
struct Write { uint64_t address; size_t size; };
std::vector<Write> writes;
uint64_t OrbisError(uint32_t n) { return uint64_t(int64_t(int32_t(n))); }
bool TryWriteGuestBytes(uint64_t address,const void* data,size_t n) {
    writes.push_back({address,n});
    if(address<0x1000 || address-0x1000>memory.size() || n>memory.size()-(address-0x1000))return false;
    std::memcpy(memory.data()+address-0x1000,data,n);return true;
}
bool Dispatch(std::string_view symbol,const Request& request,uint64_t& result) {
''' + branch + r'''
    return false;
}
void Reset() { memory.fill(0xa5); writes.clear(); }
void CheckTime() {
    int64_t value[2]{};std::memcpy(value,memory.data()+16,16);
    assert(value[0]>0 && value[1]>=0 && value[1]<1000000);
    for(unsigned i=0;i<16;++i)assert(memory[i]==0xa5);
    for(unsigned i=32;i<memory.size();++i)assert(memory[i]==0xa5);
}
int main() {
    Request r;uint64_t result{};r.integer_arguments[0]=0x1010;
    // Live failure: leftover RSI points to a MethodInfo whose first qword is code.
    // Include valid unrelated storage, unmapped garbage, and overflow addresses.
    for(uint64_t stale: {0ull,0x1040ull,0x696a9bc08ull,~0ull}) {
        Reset();r.integer_arguments[1]=stale;
        assert(Dispatch("ejekcaNQNq0",r,result)&&result==0);
        assert(writes.size()==1&&writes[0].address==0x1010&&writes[0].size==16);
        CheckTime();
    }
    // The POSIX two-argument function still publishes its real timezone output.
    Reset();r.integer_arguments[1]=0x1040;
    assert(Dispatch("n88vx3C5nW8",r,result)&&result==0);
    assert(writes.size()==2&&writes[1].address==0x1040&&writes[1].size==8);
    for(unsigned i=64;i<72;++i)assert(memory[i]==0);
    for(unsigned i=72;i<memory.size();++i)assert(memory[i]==0xa5);
    Reset();r.integer_arguments[1]=0;
    assert(Dispatch("n88vx3C5nW8",r,result)&&result==0&&writes.size()==1);CheckTime();
    Reset();r.integer_arguments[1]=~0ull;
    assert(Dispatch("n88vx3C5nW8",r,result)&&result==~0ull&&writes.size()==2);
    Reset();r.integer_arguments[0]=0x1041;r.integer_arguments[1]=0x1040;
    assert(Dispatch("ejekcaNQNq0",r,result)&&result==OrbisError(0x80020016));
    assert(writes.size()==1);for(auto v:memory)assert(v==0xa5);
    Reset();r.integer_arguments[0]=0;r.integer_arguments[1]=0;
    assert(Dispatch("n88vx3C5nW8",r,result)&&result==0&&writes.empty());
}
''')


if __name__ == '__main__':
    unittest.main()

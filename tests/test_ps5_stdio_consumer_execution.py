"""Execute production PS5 opaque-stream operations, including failed reads."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]


class Ps5StdioConsumer(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_real_streams_bounds_eof_pushback_and_provider_closure(self):
        text=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        function=execution.block(text,'bool TryGuestStdioConsumer(')
        preference=execution.block(text,'bool PreferPs5BuiltinHle(')
        font_text=(ROOT/'src/executor/ps5_desktop/font_runtime.inl').read_text(encoding='utf-8')
        font_nids=execution.block(font_text,'constexpr std::string_view Ps5FontNids[] =')+';'
        font_query=execution.block(font_text,'bool IsPs5FontNid(')
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <limits>
#include <mutex>
#include <ranges>
#include <string_view>
#include <vector>
// Host harness is C++20; production NDK uses the C++23 algorithm.
namespace std::ranges { template<class R,class V> bool contains(const R& r,const V& v){
 return std::ranges::find(r,v)!=std::ranges::end(r);
} }
namespace Lsx4::Translation { struct HleBridgeRequest {
 std::array<uint64_t,6> integer_arguments{};
}; }
// Unrelated provider selectors are external to this opaque-stdio fixture.
namespace Lsx4::Ps5Desktop::AvPlayer { bool IsSymbol(std::string_view){return false;} }
namespace Lsx4::Ps5Desktop::Json2 { bool IsSymbol(std::string_view){return false;} }
struct GuestStdioFile { uint64_t guest_handle; FILE* stream; };
struct Runtime { std::mutex mutex; std::vector<GuestStdioFile> stdio_files; } g_runtime;
constexpr uint32_t LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_READ=1;
std::array<char,128> buffer{}; bool allowed=true;
bool HasAccessLocked(uint64_t a,uint64_t n,uint32_t){
 return allowed && a==reinterpret_cast<uint64_t>(buffer.data()) && n<=buffer.size();
}
''' + font_nids + font_query + preference + function + r'''
int main(){
 FILE* file=std::tmpfile();assert(file);fputs("first\nsecond",file);rewind(file);
 g_runtime.stdio_files.push_back({42,file});
 Lsx4::Translation::HleBridgeRequest r;uint64_t result=123;
 const uint64_t dest=reinterpret_cast<uint64_t>(buffer.data());
 auto call=[&](const char* s){assert(TryGuestStdioConsumer(s,r,result));};
 r.integer_arguments={dest,0,42};call("KdP-nULpuGw");assert(result==0&&ftell(file)==0);
 r.integer_arguments[1]=128;allowed=false;call("KdP-nULpuGw");
 assert(result==0&&ftell(file)==0);allowed=true;
 r.integer_arguments[1]=UINT32_MAX;call("KdP-nULpuGw");assert(result==0&&ftell(file)==0);
 r.integer_arguments[1]=129;call("KdP-nULpuGw");assert(result==0&&ftell(file)==0);
 r.integer_arguments[1]=1;call("KdP-nULpuGw");assert(result==dest&&buffer[0]==0&&ftell(file)==0);
 r.integer_arguments[1]=128;call("KdP-nULpuGw");assert(result==dest&&!strcmp(buffer.data(),"first\n"));
 r.integer_arguments={42};call("LxcEU+ICu8U");assert(!result);
 r.integer_arguments={dest,128,42};call("KdP-nULpuGw");assert(result==dest&&!strcmp(buffer.data(),"second"));
 r.integer_arguments={42};call("LxcEU+ICu8U");assert(result);
 call("AHxyhN96dy4");assert(!result);
 r.integer_arguments={dest,128,42};buffer[0]='z';call("KdP-nULpuGw");assert(!result&&buffer[0]=='z');
 r.integer_arguments={'X',42};call("-LFO7jhD5CE");assert(result=='X');
 r.integer_arguments={42};call("LxcEU+ICu8U");assert(!result);
 call("AEuF3F2f8TA");assert(result=='X');call("8Q60JLJ6Rv4");assert(result==UINT64_MAX);
 call("St9nbxSoezk");assert(!result);call("LxcEU+ICu8U");assert(!result);
 assert(fseek(file,0,SEEK_END)==0); // C update streams require a positioning boundary.
 strcpy(buffer.data(),"abc");r.integer_arguments={dest,1,3,42};call("MpxhMh8QFro");assert(result==3);
 auto position=ftell(file);r.integer_arguments={dest,UINT64_MAX,2,42};call("MpxhMh8QFro");
 assert(!result&&ftell(file)==position);
 r.integer_arguments={dest,1,3,42};allowed=false;call("MpxhMh8QFro");assert(!result&&ftell(file)==position);allowed=true;
 r.integer_arguments={42};call("MUjC4lbHrK4");assert(!result);
 r.integer_arguments={0};call("MUjC4lbHrK4");assert(!result);
 r.integer_arguments={dest,128,99};call("KdP-nULpuGw");assert(!result);
 r.integer_arguments={99};call("AHxyhN96dy4");assert(result);
 assert(!TryGuestStdioConsumer("not-an-operation",r,result));
 for(auto s:{"xeYO4u7uyJ0","lbB+UlZqVG0","uodLYyUip20","KdP-nULpuGw",
             "LxcEU+ICu8U","AHxyhN96dy4","St9nbxSoezk","AEuF3F2f8TA",
             "8Q60JLJ6Rv4","-LFO7jhD5CE","MpxhMh8QFro","MUjC4lbHrK4"})
     assert(PreferPs5BuiltinHle(s));
 fclose(file);
}
''')


if __name__=='__main__':
    unittest.main()

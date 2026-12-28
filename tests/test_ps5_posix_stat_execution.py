"""POSIX stat must publish the existing guest stat ABI, never fake success."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class PosixStat(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_actual_stat_output_and_posix_dispatch(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        writer = execution.block(source, 'bool TryWriteGuestKernelStat(')
        stat = execution.block(source, 'bool TryGuestKernelStat(')
        dispatch = execution.block(source, '    if (symbol == "wuCroIGjt2g" ||')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <string>
std::array<uint8_t,128> output{};
std::string guestPath;
int32_t guestErrno=0;
unsigned writes=0;
uint64_t OrbisError(uint32_t x){return uint64_t(int64_t(int32_t(x)));}
bool TryReadGuestCString(uint64_t a,size_t,std::string& s){if(a!=1)return false;s=guestPath;return true;}
bool TryResolveGuestPath(const std::string& s,std::filesystem::path& p){if(s=="unmapped")return false;p=s;return true;}
bool TryWriteGuestBytes(uint64_t a,const void* p,size_t n){
 if(a!=2||n!=120)return false;std::memcpy(output.data(),p,n);++writes;return true;}
uint64_t CurrentThreadTlsScratch(unsigned n){assert(n==0x40);return 3;}
bool TryWriteGuestValue(uint64_t a,int32_t n){assert(a==3);guestErrno=n;return true;}
struct Request{std::array<uint64_t,6> integer_arguments{};};
template<class...T>bool TryGuestKernelOpen(T...){assert(false);return false;}
template<class...T>bool TryGuestKernelRead(T...){assert(false);return false;}
template<class...T>bool TryGuestKernelFstat(T...){assert(false);return false;}
template<class...T>bool TryGuestKernelLseek(T...){assert(false);return false;}
template<class...T>bool TryGuestKernelClose(T...){assert(false);return false;}
''' + writer + '\n' + stat + '\n' + r'''
bool Dispatch(const std::string& symbol,const Request& request,uint64_t& result){
''' + dispatch + r'''
return false;}
template<class T>T field(size_t at){T v;std::memcpy(&v,output.data()+at,sizeof(v));return v;}
int main(){
 std::filesystem::create_directory("dir");std::ofstream("dir/data",std::ios::binary)<<"1234567";
 Request request;request.integer_arguments={1,2,0,0,0,0};uint64_t result=99;
 output.fill(0xa5);guestPath="dir/data";
 assert(Dispatch("E6ao34wPw+U",request,result)&&result==0&&writes==1);
 assert((field<uint16_t>(8)&0xf000)==0x8000&&field<uint16_t>(10)==1);
 assert(field<int64_t>(72)==7&&field<int64_t>(80)==1&&field<uint32_t>(88)==512);
 for(size_t i=120;i<128;++i)assert(output[i]==0xa5);
 guestPath="dir";assert(Dispatch("E6ao34wPw+U",request,result)&&result==0&&writes==2);
 assert((field<uint16_t>(8)&0xf000)==0x4000&&field<int64_t>(72)==0);
 const auto before=output;guestPath="absent";
 assert(Dispatch("E6ao34wPw+U",request,result)&&result==UINT64_MAX&&guestErrno==2);
 assert(output==before&&writes==2);
 guestPath="unmapped";assert(Dispatch("E6ao34wPw+U",request,result)&&result==UINT64_MAX&&guestErrno==2);
 request.integer_arguments[0]=0;assert(Dispatch("E6ao34wPw+U",request,result)&&result==UINT64_MAX);
 assert(output==before&&writes==2);
 assert(!Dispatch("unknown",request,result));
}
''')


if __name__ == '__main__':
    unittest.main()

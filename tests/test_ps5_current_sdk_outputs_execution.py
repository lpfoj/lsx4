"""Execute current PS5 typed outputs with exact capacity and overlapping buffers."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5CurrentSdkOutputs(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_user_name_and_sized_game_preferences(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        branches = execution.block(runtime, 'if (symbol == "1xxcMiGu2fo")')
        branches += execution.block(runtime, 'if (symbol == "-sD02mFDBh4")')
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <string_view>
struct Request { std::array<uint64_t,6> integer_arguments{}; };
uint64_t OrbisError(uint32_t e){return uint64_t(int64_t(int32_t(e)));}
std::array<uint8_t,64> memory;
unsigned writes=0;bool readable=true,writable=true;
bool TryReadGuestBytes(uint64_t a,void* p,size_t n){
 if(!readable||a!=0x1000||n>40)return false;
 std::memcpy(p,memory.data()+8,n);return true;
}
bool TryWriteGuestBytes(uint64_t a,const void* p,size_t n){
 ++writes;if(!writable||a!=0x1000||n>40)return false;
 std::memcpy(memory.data()+8,p,n);return true;
}
bool Dispatch(std::string_view symbol,const Request& request,uint64_t& result){
''' + branches + r'''
 return false;
}
int main(){
 Request r;r.integer_arguments={0x10000000,0x1000,5,0,0,0};uint64_t result;
 memory.fill(0xa5);assert(Dispatch("1xxcMiGu2fo",r,result)&&result==0);
 assert(std::memcmp(memory.data()+8,"LSX4",5)==0);
 for(size_t i=0;i<memory.size();++i)if(i<8||i>=13)assert(memory[i]==0xa5);
 for(uint64_t capacity=0;capacity<5;++capacity){
  auto before=writes;r.integer_arguments[2]=capacity;
  assert(Dispatch("1xxcMiGu2fo",r,result)&&result==OrbisError(0x80960005)&&writes==before);
 }
 for(uint64_t size:{0ULL,8ULL,9ULL,16ULL,39ULL,40ULL,41ULL,~0ULL}){
  memory.fill(0xa5);std::memcpy(memory.data()+8,&size,8);
  assert(Dispatch("-sD02mFDBh4",r,result)&&result==0);
  uint64_t actual;std::memcpy(&actual,memory.data()+8,8);assert(actual==40);
  size_t n=size==0||size>40?40:size;
  for(size_t i=0;i<memory.size();++i){
   if(i<8||i>=8+n)assert(memory[i]==0xa5);
   else if(i>=16)assert(memory[i]==0);
  }
 }
 for(uint64_t size=1;size<8;++size){
  memory.fill(0xa5);std::memcpy(memory.data()+8,&size,8);auto before=writes;
  assert(Dispatch("-sD02mFDBh4",r,result)&&result==OrbisError(0x80960005)&&writes==before);
 }
 for(auto symbol:{"1xxcMiGu2fo","-sD02mFDBh4"}){
  r.integer_arguments={123,0x1000,5,0,0,0};auto before=writes;
  assert(Dispatch(symbol,r,result)&&result==OrbisError(0x80960009)&&writes==before);
  r.integer_arguments={0x10000000,0,5,0,0,0};
  assert(Dispatch(symbol,r,result)&&result==OrbisError(0x80960005)&&writes==before);
  r.integer_arguments[1]=0xdead;
  assert(Dispatch(symbol,r,result)&&result==OrbisError(0x80020101));
  r.integer_arguments[1]=0x1000;writable=false;
  uint64_t size=40;std::memcpy(memory.data()+8,&size,8);
  assert(Dispatch(symbol,r,result)&&result==OrbisError(0x80020101));writable=true;
 }
 readable=false;
 assert(Dispatch("-sD02mFDBh4",r,result)&&result==OrbisError(0x80020101));
}
''')

    def test_pad_parse_aliasing_payload_bounds_and_remote_bool(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        branches = execution.block(runtime, 'if (symbol == "IHPqcbc0zCA")')
        branches += execution.block(runtime, 'if (symbol == "fCWdlnmB1Ks")')
        branches += execution.block(runtime, 'if (symbol == "gjP9-KQzoUk")')
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <string_view>
struct Request { std::array<uint64_t,6> integer_arguments{}; };
constexpr uint32_t MemoryFault=0x80020101;
uint64_t OrbisError(uint32_t e){return uint64_t(int64_t(int32_t(e)));}
std::array<uint8_t,160> input,output;
bool readable=true,writable=true;unsigned writes=0;
bool TryReadGuestBytes(uint64_t a,void* p,size_t n){
 if(!readable||a!=0x1000||n!=120)return false;
 std::memcpy(p,input.data()+8,n);return true;
}
bool TryWriteGuestBytes(uint64_t a,const void* p,size_t n){
 ++writes;if(!writable||(a!=0x1000&&a!=0x2000)||n>28)return false;
 auto& memory=a==0x1000?input:output;std::memcpy(memory.data()+8,p,n);return true;
}
template<class T>bool TryWriteGuestValue(uint64_t a,T value){return TryWriteGuestBytes(a,&value,sizeof(value));}
bool Dispatch(std::string_view symbol,const Request& request,uint64_t& result){
''' + branches + r'''
 return false;
}
int main(){
 Request r;uint64_t result;
 for(uint8_t length:{0,1,12,13,255})for(uint64_t dst:{0x1000ULL,0x2000ULL}){
  input.fill(0xa5);output.fill(0xa5);
  input[8+0x4c]=1;input[8+0x6b]=length;
  for(int i=0;i<12;++i)input[8+0x6c+i]=uint8_t(i+1);
  auto before=input;r.integer_arguments={1,0x1000,dst,0,0,0};
  assert(Dispatch("IHPqcbc0zCA",r,result)&&result==0);
  auto& memory=dst==0x1000?input:output;
  int32_t klass;std::memcpy(&klass,memory.data()+8,4);assert(klass==(length?-1:0));
  assert(memory[12]==1&&memory[16]==std::min<int>(length,12));
  for(int i=0;i<12;++i)assert(memory[20+i]==(i<std::min<int>(length,12)?i+1:0));
  for(size_t i=0;i<memory.size();++i)if(i<8||i>=32)
   assert(memory[i]==(dst==0x1000?before[i]:0xa5));
 }
 r.integer_arguments={1,0x1000,0x2000,0,0,0};readable=false;auto before=writes;
 assert(Dispatch("IHPqcbc0zCA",r,result)&&result==OrbisError(MemoryFault)&&writes==before);
 readable=true;writable=false;
 assert(Dispatch("IHPqcbc0zCA",r,result)&&result==OrbisError(MemoryFault));writable=true;
 for(auto symbol:{"IHPqcbc0zCA","fCWdlnmB1Ks","gjP9-KQzoUk"}){
  r.integer_arguments={2,0x1000,0x2000,0,0,0};before=writes;
  assert(Dispatch(symbol,r,result)&&result==OrbisError(0x80920003)&&writes==before);
  r.integer_arguments={1,0,0x2000,0,0,0};
  assert(Dispatch(symbol,r,result)&&result==OrbisError(0x80920001)&&writes==before);
 }
 output.fill(0xa5);r.integer_arguments={1,0x2000,0,0,0,0};
 assert(Dispatch("fCWdlnmB1Ks",r,result)&&result==0&&output[8]==0);
 for(size_t i=0;i<output.size();++i)if(i!=8)assert(output[i]==0xa5);
 output.fill(0xa5);assert(Dispatch("gjP9-KQzoUk",r,result)&&result==0);
 float density;std::memcpy(&density,output.data()+8,4);assert(density==44.86f);
 assert(output[19]==1&&output[20]==1);
 for(size_t i=0;i<output.size();++i)if(i<8||i>=36)assert(output[i]==0xa5);
}
''')


if __name__ == "__main__":
    unittest.main()

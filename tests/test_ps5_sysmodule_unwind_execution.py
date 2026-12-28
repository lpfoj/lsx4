"""Execute the production module-info handlers with real bounded output memory."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class SysmoduleUnwind(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_sysmodule_alias_writes_identical_owned_unwind_output(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        branch = execution.block(source, 'if (symbol == "f7KBOafysXo" ||')
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <limits>
#include <mutex>
#include <ranges>
#include <string>
#include <string_view>
#include <vector>
namespace Funnel::Ps5Desktop {struct LoadedRange {uint64_t address,byte_count;};}
struct LoadedProgram {
 std::string path;uint64_t handle;
 struct {uint64_t base,mapped_size,entry,eh_frame_header,eh_frame_header_size;
 std::vector<Funnel::Ps5Desktop::LoadedRange> registered_ranges;} image;
};
struct {std::mutex mutex;std::vector<LoadedProgram> programs;} g_runtime;
struct Request {std::array<uint64_t,6> integer_arguments{};};
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2;
alignas(16) std::array<uint8_t,0x1c0> output;
alignas(16) std::array<uint8_t,0x100> image;
bool readable=true,writable=true;
bool Within(uint64_t a,size_t n,uint64_t b,size_t length){return a>=b&&a-b<=length&&n<=length-(a-b);}
bool HasAccessLocked(uint64_t a,size_t n,unsigned mode){
 if(mode==LSX4_PS5_GUEST_READ&&Within(a,n,reinterpret_cast<uint64_t>(image.data()),image.size()))return true;
 return (mode==LSX4_PS5_GUEST_READ?readable:writable)&&Within(a,n,reinterpret_cast<uint64_t>(output.data()+8),0x1a8);
}
bool GuestReadU64Locked(uint64_t a,uint64_t& value){if(!HasAccessLocked(a,8,LSX4_PS5_GUEST_READ))return false;std::memcpy(&value,reinterpret_cast<void*>(a),8);return true;}
uint64_t OrbisError(uint32_t e){return uint64_t(int64_t(int32_t(e)));}
bool Invoke(std::string_view symbol,const Request& request,uint64_t& result){
''' + branch + r'''
 return false;
}
void Reset(uint64_t size){output.fill(0xa5);std::memcpy(output.data()+8,&size,8);}
uint64_t At(size_t offset){uint64_t v;std::memcpy(&v,output.data()+8+offset,8);return v;}
int main(){
 const auto base=reinterpret_cast<uint64_t>(image.data());
 const auto out=reinterpret_cast<uint64_t>(output.data()+8);
 image[0x80]=1;image[0x81]=0x1b;int32_t displacement=-0x64;
 std::memcpy(image.data()+0x84,&displacement,4);
 g_runtime.programs.push_back({"/app0/Il2cppUserAssemblies.prx",7,{base,0x100,base+0x10,base+0x80,0x20,{{base,0x100}}}});
 Request r;r.integer_arguments={base+0x10,1,out,0,0,0};uint64_t result;
 Reset(0x130);assert(Invoke("RpQJJVKTiFM",r,result)&&result==0);
 auto expected=output;
 Reset(0x130);assert(Invoke("4fU5yvOkVG4",r,result)&&result==0);
 assert(output==expected&&At(0)==0x130&&At(0x108)==base+0x80&&At(0x110)==base+0x20);
 assert(At(0x118)==0x60&&At(0x120)==base&&At(0x128)==0x100);
 for(size_t i=0;i<output.size();++i)if(i<8||i>=8+0x130)assert(output[i]==0xa5);
 for(auto symbol:{"RpQJJVKTiFM","4fU5yvOkVG4"}){
  for(uint64_t flags:{3ULL,0xffffffffULL}){Reset(0x130);auto before=output;r.integer_arguments[1]=flags;
   assert(Invoke(symbol,r,result)&&result==OrbisError(0x80020003)&&output==before);}
  r.integer_arguments[1]=1;Reset(0x12f);auto before=output;
  assert(Invoke(symbol,r,result)&&result==OrbisError(0x80020003)&&output==before);
  Reset(0x130);before=output;writable=false;
  assert(Invoke(symbol,r,result)&&result==OrbisError(0x80020003)&&output==before);writable=true;
  readable=false;assert(Invoke(symbol,r,result)&&result==OrbisError(0x80020101)&&output==before);readable=true;
  r.integer_arguments[0]=base+0x200;
  assert(Invoke(symbol,r,result)&&result==OrbisError(0x80020002)&&output==before);r.integer_arguments[0]=base+0x10;
  r.integer_arguments[2]=0;assert(Invoke(symbol,r,result)&&result==OrbisError(0x80020003)&&output==before);r.integer_arguments[2]=out;
 }
 Reset(0x1a8);assert(Invoke("f7KBOafysXo",r,result)&&result==0&&At(0)==0x1a8&&At(0x148)==base+0x80);
}
''')


if __name__ == '__main__':
    unittest.main()

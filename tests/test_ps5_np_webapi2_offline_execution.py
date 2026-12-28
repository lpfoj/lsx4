"""Execute PS5 NP offline handle publication, exact outputs, and retirement."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class NpWebApi2Offline(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_real_lifecycle_and_guest_output_bounds(self):
        header = ROOT / "src/executor/ps5_desktop/np_webapi2_offline.h"
        self.execute('#include "' + header.as_posix() + '"\n' + r'''
#include <cassert>
#include <cstring>
#include <set>
#include <thread>
#include <vector>
using State=Lsx4::Ps5Desktop::NpWebApi2Offline;
uint64_t Error(uint32_t e){return uint64_t(int64_t(int32_t(e)));}
int main(){
 State state;std::array<uint8_t,256> memory;memory.fill(0xa5);
 std::array<uint64_t,6> a{};uint64_t result=0;bool writable=true,readable=true;
 unsigned reads=0,writes=0;
 auto read=[&](uint64_t p,void* out,size_t n){
  ++reads;if(!readable||p<0x1000||p-0x1000>memory.size()||n>memory.size()-(p-0x1000))return false;
  std::memcpy(out,memory.data()+p-0x1000,n);return true;
 };
 auto write=[&](uint64_t p,const void* in,size_t n){
  ++writes;if(!writable||p<0x1000||p-0x1000>memory.size()||n>memory.size()-(p-0x1000))return false;
  std::memcpy(memory.data()+p-0x1000,in,n);return true;
 };
 auto call=[&](std::string_view s){assert(state.Dispatch(s,a,result,read,write));return result;};
 assert(!state.Dispatch("unknown",a,result,read,write));assert(!reads&&!writes);
 a={1,0x10000000};assert(call("sk54bi6FtYM")==Error(State::InvalidArgument));
 a={1,4096};uint64_t context=call("+o9816YQhqQ");assert(context==1);
 a={context,0x10000000};uint64_t user=call("sk54bi6FtYM");assert(user==1001);
 a={user,0,0,0,0,0};assert(call("3EI-OSJ65Xc")==Error(State::InvalidArgument));
 a[5]=0x1010;writable=false;
 assert(call("3EI-OSJ65Xc")==Error(State::MemoryFault));writable=true;
 a={1000};assert(call("zpiPsH7dbFQ")==Error(State::RequestNotFound)); // No leaked publication.
 a={user,0,0,0,0,0x1010};assert(call("3EI-OSJ65Xc")==0);
 int64_t request;std::memcpy(&request,memory.data()+16,8);assert(request>0);
 for(size_t i=0;i<memory.size();++i)if(i<16||i>=24)assert(memory[i]==0xa5);
 // A second handle is distinct, with the first still alive.
 assert(call("3EI-OSJ65Xc")==0);int64_t request2;std::memcpy(&request2,memory.data()+16,8);
 assert(request2!=request);
 a={uint64_t(request),1,1};assert(call("egOOvrnF6mI")==0);
 a[1]=0;assert(call("egOOvrnF6mI")==Error(State::InvalidArgument));
 State::ResponseInformation info{200,0xa5a5a5a5,0x1080,32,4096};
 std::memcpy(memory.data()+32,&info,sizeof(info));
 a={uint64_t(request),0,0,0x1020};
 assert(call("lQOCF84lvzw")==Error(State::NotSignedIn));
 State::ResponseInformation actual;std::memcpy(&actual,memory.data()+32,sizeof(actual));
 assert(actual.http_status==0&&actual.response_data_size==0);
 assert(actual.padding==info.padding&&actual.error_object==info.error_object&&actual.error_object_size==32);
 assert(memory[128]==0);for(size_t i=129;i<160;++i)assert(memory[i]==0xa5);
 assert(memory[31]==0xa5&&memory[64]==0xa5); // Exact 32-byte ABI structure.
 // Inaccessible metadata/buffer is an error, never success or an unchecked host write.
 readable=false;assert(call("lQOCF84lvzw")==Error(State::MemoryFault));readable=true;
 info.error_object=UINT64_MAX;std::memcpy(memory.data()+32,&info,sizeof(info));
 assert(call("lQOCF84lvzw")==Error(State::MemoryFault));
 a[3]=0;assert(call("lQOCF84lvzw")==Error(State::NotSignedIn));
 // No fake HTTP response or Content-Type. Header outputs are bounded and empty.
 memory.fill(0xa5);a={uint64_t(request),1,0x1040};
 assert(call("HwP3aM+c85c")==Error(State::NotSignedIn));
 for(size_t i=0;i<memory.size();++i)assert(memory[i]==(i>=64&&i<72?0:0xa5));
 a={uint64_t(request),1,0x1060,100};assert(call("hksbskNToEA")==Error(State::NotSignedIn));
 assert(memory[96]==0&&memory[97]==0xa5&&memory[95]==0xa5);
 writable=false;assert(call("hksbskNToEA")==Error(State::MemoryFault));writable=true;
 a[3]=0;assert(call("hksbskNToEA")==Error(State::InvalidArgument));
 auto before=memory;a={uint64_t(request),0x1000,256};assert(call("OOY9+ObfKec")==0&&before==memory);
 a[2]=0;assert(call("OOY9+ObfKec")==Error(State::InvalidArgument));
 a={uint64_t(request)};assert(call("zpiPsH7dbFQ")==0);assert(call("vvzWO-DvG1s")==0);
 assert(call("lQOCF84lvzw")==Error(State::RequestNotFound));
 a={user};assert(call("9X9+cneTGUU")==0);
 a={uint64_t(request2)};assert(call("zpiPsH7dbFQ")==Error(State::RequestNotFound));
 a={context};assert(call("bEvXpcEk200")==0);assert(call("bEvXpcEk200")==Error(State::InvalidArgument));
 // Independent sessions and concurrent creation never share/leak handle state.
 state.Reset();a={};context=call("+o9816YQhqQ");a={context,0x10000000};user=call("sk54bi6FtYM");
 std::mutex results_mutex;std::set<uint64_t> ids;std::vector<std::thread> workers;
 for(int i=0;i<8;++i)workers.emplace_back([&]{
  for(int j=0;j<32;++j){std::array<uint64_t,6> args{user,0,0,0,0,1};uint64_t ret=99,handle=0;
   auto output=[&](uint64_t p,const void* v,size_t n){assert(p==1&&n==8);std::memcpy(&handle,v,n);return true;};
   assert(state.Dispatch("3EI-OSJ65Xc",args,ret,read,output)&&ret==0);
   std::lock_guard lock(results_mutex);assert(ids.insert(handle).second);
  }
 });
 for(auto& t:workers)t.join();assert(ids.size()==256);
 a={context};assert(call("bEvXpcEk200")==0);
 a={*ids.begin()};assert(call("zpiPsH7dbFQ")==Error(State::RequestNotFound));
 state.Reset();a={user,0,0,0,0,0x1000};assert(call("3EI-OSJ65Xc")==Error(State::InvalidArgument));
}
''')

    def test_dispatch_and_shutdown_are_ps5_only(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        self.assertIn("g_np_webapi2.Dispatch(symbol, request.integer_arguments, result,", runtime)
        self.assertIn("TryReadGuestBytes, TryWriteGuestBytes", runtime)
        self.assertEqual(runtime.count("g_np_webapi2.Reset();"), 2)
        self.assertIn("Executions drained; no network handle survives shutdown", runtime)
        self.assertNotIn('if (symbol == "sk54bi6FtYM" ||', runtime)
        ps4 = (ROOT / "src/executor/native_runtime_api.cpp").read_text(encoding="utf-8")
        self.assertNotIn("np_webapi2_offline.h", ps4)


if __name__ == "__main__":
    unittest.main()

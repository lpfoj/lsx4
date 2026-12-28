"""Exact PS5 offline NP identity output bounds and sign-extended errors."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class NpIdentityOffline(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_identity_outputs_and_offline_errors(self):
        header = ROOT / "src/executor/ps5_desktop/np_identity_offline.h"
        self.execute('#include "' + header.as_posix() + '"\n' + r'''
#include <cassert>
#include <cstring>
using Lsx4::Ps5Desktop::TryNpOfflineIdentity;
int main(){
 std::array<uint8_t,64> memory;
 std::array<uint64_t,6> args{0x10000000,0x1010};
 uint64_t result=99; unsigned writes=0; bool writable=true;
 auto write=[&](uint64_t p,const void* data,size_t n){
  ++writes;
  if(!writable||p<0x1000||p-0x1000>memory.size()||n>memory.size()-(p-0x1000))return false;
  std::memcpy(memory.data()+p-0x1000,data,n);return true;
 };
 auto error=[](uint32_t e){return uint64_t(int64_t(int32_t(e)));};
 assert(!TryNpOfflineIdentity("unknown",args,result,write)&&writes==0&&result==99);
 for(const auto name:{"rbknaUjpqWo","XDncXQIJUSk"}){
  const size_t size=std::string_view(name)=="rbknaUjpqWo"?8:20;
  memory.fill(0xa5);args[1]=0x1010;
  assert(TryNpOfflineIdentity(name,args,result,write)&&result==error(0x80550006));
  for(size_t i=0;i<memory.size();++i)assert(memory[i]==(i>=16&&i<16+size?0:0xa5));
  auto before=memory;writable=false;
  assert(TryNpOfflineIdentity(name,args,result,write)&&result==error(0x80020101)&&memory==before);
  writable=true;args[1]=0;const auto previous=writes;
  assert(TryNpOfflineIdentity(name,args,result,write)&&result==error(0x80550003)&&writes==previous);
  args[1]=UINT64_MAX;
  assert(TryNpOfflineIdentity(name,args,result,write)&&result==error(0x80020101));
 }
}
''')

    def test_only_ps5_dispatch_uses_identity(self):
        runtime = (ROOT / "src/executor/ps5_desktop/runtime_api.cpp").read_text(encoding="utf-8")
        self.assertIn("Lsx4::Ps5Desktop::TryNpOfflineIdentity(", runtime)
        self.assertIn("symbol, request.integer_arguments, result, TryWriteGuestBytes", runtime)
        ps4 = (ROOT / "src/executor/native_runtime_api.cpp").read_text(encoding="utf-8")
        self.assertNotIn("np_identity_offline.h", ps4)


if __name__ == "__main__":
    unittest.main()

"""Execute original clock bodies with unchanged guest writes and clock domains."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'src/executor/ps5_desktop'
BEFORE=ROOT.parent/'artifacts/sons-clock-dispatch-r32-20261026/before/runtime_api.cpp'


class DirectClockHle(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def bodies(self):
        old=BEFORE.read_text();new=(SRC/'clock_hle_runtime.inl').read_text()
        blocks=[support.block(old,needle) for needle in (
            '    if (symbol == "QBi7HCK03hw" ||', '    if (symbol == "ejekcaNQNq0" ||')]
        for block in blocks:
            self.assertIn(block,new)
            self.assertIn(block,(SRC/'runtime_api.cpp').read_text())
        return blocks,new

    def test_actual_old_new_clock_domains_units_arguments_nulls_and_errors(self):
        blocks,new=self.bodies()
        preamble=r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#include "''' + (SRC/'exact_nid_index.h').as_posix()+r'''"
#include <atomic>
#include <chrono>
#include <limits>
#include <vector>
#include <cstring>
#include <cassert>
constexpr int ANDROID_LOG_INFO=4;
template<class...T>void __android_log_print(T...){}
namespace Lsx4::Translation{struct HleBridgeRequest{uint64_t integer_arguments[4]{};};}
const auto g_ps5_process_start=std::chrono::steady_clock::now()-std::chrono::seconds(1234);
uint64_t OrbisError(uint32_t v){return v;}
struct Write{uint64_t address;std::vector<uint8_t>bytes;};std::vector<Write>writes;
bool writable=true;
bool TryWriteGuestBytes(uint64_t address,const void*data,size_t size){
 if(!address||address==0xBAD||!writable)return false;
 Write w{address,std::vector<uint8_t>(size)};std::memcpy(w.bytes.data(),data,size);writes.push_back(std::move(w));return true;}
bool Old(std::string_view symbol,const Lsx4::Translation::HleBridgeRequest&request,uint64_t&result){
'''+'\n'.join(blocks)+r'''
return false;}
'''
        self.execute(preamble+new+r'''
int main(){using Lsx4::Translation::HleBridgeRequest;
 const std::string_view names[]{"QBi7HCK03hw","lLMT9vJAck0","ejekcaNQNq0","n88vx3C5nW8"};
 for(auto name:names)for(unsigned id:{0,1,7})for(unsigned fault=0;fault<4;++fault){
  const bool clock=name==names[0]||name==names[1];HleBridgeRequest r{};
  r.integer_arguments[0]=clock?id:fault==1?0:0x1000;
  r.integer_arguments[1]=clock?(fault==1?0:0x1000):(fault==2?0xBAD:0x2000);
  writable=fault!=3;uint64_t a=555,b=666;
  writes.clear();assert(Old(name,r,a));auto first=writes;
  writes.clear();assert(TryGuestDirectClockOperation(name,r,b));auto second=writes;
  assert(a==b&&first.size()==second.size());
  for(size_t i=0;i<first.size();++i){assert(first[i].address==second[i].address&&first[i].bytes.size()==second[i].bytes.size());
   if(first[i].bytes.size()==8){assert(first[i].bytes==second[i].bytes);continue;}
   assert(first[i].bytes.size()==16);int64_t x[2],y[2];
   std::memcpy(x,first[i].bytes.data(),16);std::memcpy(y,second[i].bytes.data(),16);
   const int64_t unit=clock?1000000000:1000000;
   const int64_t delta=(y[0]-x[0])*unit+y[1]-x[1];assert(delta>=0&&delta<unit/10);
   assert(x[1]>=0&&x[1]<unit&&y[1]>=0&&y[1]<unit);
   if(clock&&name==names[0]&&id!=0)assert(x[0]>=1234&&x[0]<1240);
   else assert(x[0]>1700000000);
  }
  if(!clock&&name==names[2])for(const auto&w:second)assert(w.address!=0x2000); // Kernel timeval has ONE argument.
 }
 uint64_t untouched=123;HleBridgeRequest r{};writes.clear();
 assert(!TryGuestDirectClockOperation("unknown-nid",r,untouched)&&untouched==123&&writes.empty());
}
''')

    def test_exact_four_symbols_and_shutdown_scope(self):
        blocks,new=self.bodies()
        expected=set(re.findall(r'symbol == "([^"]+)"','\n'.join(blocks)))
        names=re.findall(r'"([A-Za-z0-9+\-]{11})"',new[:new.index('const auto at')])
        self.assertEqual(set(names),expected)
        self.assertEqual(len(names),4)
        text=(SRC/'runtime_api.cpp').read_text()
        body=support.block(text,'bool TryInvokeBuiltinHle(')
        at=body.index('GpuGuestMemoryContext::ClockHleDispatchSelected()')
        self.assertLess(body.index('g_runtime.shutdown_requested.load('),at)
        self.assertLess(body.index('const auto symbol = HleSymbol(request.function);'),at)
        self.assertIn('diag-ps5-direct-clock-hle-scoped',text)
        selector=support.block(text,'    static bool ClockHleDispatchSelected()')
        self.assertIn('ThreadHleDispatchSelected()',selector)


if __name__=='__main__':unittest.main()

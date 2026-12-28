"""Execute the original UMTX semantics shared by both dispatch routes."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/runtime_api.cpp'


class DirectUmtxHleExecution(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_actual_handler_all_operations_limits_faults_and_full_width_arguments(self):
        helper = support.block(SOURCE.read_text(), 'bool InvokeGuestUmtxOperation(')
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <vector>
namespace Lsx4::Translation {struct HleBridgeRequest {uint64_t integer_arguments[6]{};};}
using R=Lsx4::Translation::HleBridgeRequest;
struct WaitCall {uint64_t object,value;bool word32;uint64_t a,b;};
std::vector<WaitCall> waited;
std::vector<std::pair<uint64_t,uint64_t>> woke;
std::vector<uint64_t> read;
unsigned all{},writes{},tls{};int failure{};uint64_t errno_address=0x9000,stored{};
bool write_ok=true;
int WaitGuestUmtx(uint64_t o,uint64_t v,bool w,uint64_t a,uint64_t b){
 waited.push_back({o,v,w,a,b});return failure;}
void WakeGuestUmtx(uint64_t o,uint64_t n=UINT64_MAX){woke.emplace_back(o,n);}
void WakeAllGuestUmtx(){++all;}
bool TryReadGuestValue(uint64_t a,uint64_t&v){read.push_back(a);v=a+0x10000;return (a&8)==0;}
uint64_t CurrentThreadTlsScratch(uint64_t offset){assert(offset==0x40);++tls;return errno_address;}
bool TryWriteGuestValue(uint64_t a,int32_t v){assert(a==errno_address);++writes;stored=v;return write_ok;}
''' + helper + r'''
void reset(){waited.clear();woke.clear();read.clear();all=writes=tls=0;failure=0;errno_address=0x9000;write_ok=true;}
int main(){
 for(uint64_t op=0;op<256;++op){reset();R r{{0x12000,op,0x100000005ULL,0x23456,0x34567}};
  uint64_t result=17;assert(InvokeGuestUmtxOperation(r,result)&&result==0);
  if(op==2||op==11||op==15){assert(waited.size()==1&&!all&&woke.empty());auto w=waited[0];
   assert(w.object==r.integer_arguments[0]&&w.value==0x100000005ULL&&w.word32==(op!=2));
   assert(w.a==0x23456&&w.b==0x34567);
  }else if(op==3||op==16){assert(woke.size()==1&&woke[0].first==0x12000&&woke[0].second==0x100000005ULL);
   assert(waited.empty()&&!all);
  }else if(op==21){assert(read.size()==128&&woke.size()==64&&!all&&waited.empty());
   for(unsigned i=0;i<128;++i)assert(read[i]==0x12000+i*8);
   for(unsigned i=0;i<64;++i)assert(woke[i].first==0x22000+i*16&&woke[i].second==UINT64_MAX);
  }else assert(all==1&&read.empty()&&woke.empty()&&waited.empty());
  assert(!writes&&!tls);
 }
 for(uint64_t count: {0ULL,1ULL,2ULL,127ULL,128ULL,129ULL,UINT64_MAX}){
  reset();R r{{0x12000,21,count}};uint64_t result{};assert(InvokeGuestUmtxOperation(r,result));
  assert(read.size()==std::min<uint64_t>(count,128));
 }
 for(auto op:{2,11,15})for(auto error:{4,14,60})for(auto address:{0ULL,0x9000ULL})for(auto good:{false,true}){
  reset();failure=error;errno_address=address;write_ok=good;R r{{0x12000,uint64_t(op),7,19,23}};
  uint64_t result{};assert(InvokeGuestUmtxOperation(r,result)&&result==UINT64_MAX);
  assert(tls==1&&writes==unsigned(address!=0));if(address)assert(stored==uint64_t(error));
 }
 // Preserve the original signed int32 operation conversion, not a new range filter.
 reset();R r{{0x12000,0x100000003ULL,0}};uint64_t result=8;
 assert(InvokeGuestUmtxOperation(r,result)&&result==0&&woke.size()==1&&woke[0].second==0);
}
''')

    def test_exact_selected_shortcut_same_original_handler_and_lifecycle(self):
        body = support.block(SOURCE.read_text(), 'bool TryInvokeBuiltinHle(')
        start = '    if (GpuGuestMemoryContext::ThreadHleDispatchSelected() &&'
        route = support.block(body, start)
        self.assertIn('symbol == "04AjkP0jO9U"', route)
        self.assertEqual(route.count('InvokeGuestUmtxOperation(request, result)'), 1)
        cold = support.block(body, '    if (symbol == "04AjkP0jO9U")')
        self.assertIn('return InvokeGuestUmtxOperation(request, result);', cold)
        self.assertLess(body.index('g_runtime.shutdown_requested.load('), body.index(start))
        self.assertLess(body.index('negative_cache.thunks[negative_cache_index] =='), body.index(start))
        self.assertLess(body.index('const auto symbol = HleSymbol(request.function);'), body.index(start))
        self.assertLess(body.index(start), body.index('TryGuestAudioOut2Operation'))
        guard = body.index('#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)')
        guarded = body[guard:body.index('#endif', guard)]
        self.assertIn(route, guarded)
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <string_view>
bool selected{};unsigned calls{};int request{};
struct GpuGuestMemoryContext{static bool ThreadHleDispatchSelected(){return selected;}};
bool InvokeGuestUmtxOperation(int,uint64_t&r){++calls;r=29;return true;}
bool Invoke(std::string_view symbol,uint64_t&result){
''' + route + r'''
return false;}
int main(){uint64_t result{};
 assert(!Invoke("04AjkP0jO9U",result)&&!calls);selected=true;
 assert(Invoke("04AjkP0jO9U",result)&&calls==1&&result==29);
 assert(!Invoke("04AjkP0jO9",result)&&!Invoke("04AjkP0jO9V",result)&&calls==1);
 assert(!Invoke("unknown",result)&&calls==1);
}
''')


if __name__ == '__main__':
    unittest.main()

"""Original thread HLE handlers, exact NIDs, no changed waits or host ABI."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'src/executor/ps5_desktop'
BEFORE=ROOT.parent/'artifacts/sons-direct-hle-r31-20261026/before/runtime_api.cpp'


class DirectThreadHle(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_exact_table_matches_all_original_guards_without_earlier_shadow(self):
        old=BEFORE.read_text();new=(SRC/'runtime_api.cpp').read_text()
        body=support.block(old,'bool TryInvokeBuiltinHle(')
        table=(SRC/'gen5_thread_hle_routes.h').read_text()
        pairs=re.findall(r'\{"([^"]+)", Gen5ThreadHleRoute::(\w+)\}',table)
        self.assertEqual(len(pairs),28)
        routed=set()
        for name in ('Mutex','Semaphore','Condition'):
            handler='TryGuest'+('ConditionVariable' if name=='Condition' else name)+'Operation'
            pos=body.index('return '+handler+'(')
            begin=body.rfind('    if (symbol == ',0,pos)
            block=support.block(body[begin:],'    if (symbol == ')
            self.assertIn(block,new)
            expected=set(re.findall(r'symbol == "([^"]+)"',block))
            actual={nid for nid,route in pairs if route==name}
            self.assertEqual(actual,expected)
            routed|=actual
        prefix=body[:body.rfind('    if (symbol == ',0,body.index('return TryGuestMutexOperation('))]
        sources=[prefix,support.block(old,'bool TryGuestPthreadAttributeOperation('),
                 support.block(old,'bool TryGuestThreadIdOperation('),
                 (SRC/'fex_pure_rax_hle.h').read_text()]
        for filename in ('audio_out2_runtime.inl','font_runtime.inl','rwlock_runtime.inl',
                         'pthread_keys_runtime.inl','posix_semaphore_runtime.inl'):
            sources.append((SRC/filename).read_text())
        for text in sources:
            self.assertFalse(routed & set(re.findall(r'"([A-Za-z0-9+\-]{11})"',text)))

    def test_actual_fast_dispatch_fresh_arguments_errors_unknown_and_default_fallback(self):
        text=(SRC/'runtime_api.cpp').read_text()
        fast=support.block(text,'    if (GpuGuestMemoryContext::ThreadHleDispatchSelected())')
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "''' + (SRC/'gen5_thread_hle_routes.h').as_posix() + r'''"
#include <atomic>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
constexpr int ANDROID_LOG_INFO=4;
template<class...T>void __android_log_print(T...){}
struct Request{uint64_t integer_arguments[4]{};}request;
bool selected=true,handled=true;unsigned called{},fallback{};uint64_t observed{};
struct GpuGuestMemoryContext{static bool ThreadHleDispatchSelected(){return selected;}};
bool TryGuestMutexOperation(std::string_view,uint64_t address,uint64_t&result){
 ++called;observed=address;result=address?7:0x80020003;return handled;}
bool TryGuestSemaphoreOperation(std::string_view,const Request&r,uint64_t&result){
 ++called;observed=r.integer_arguments[1];result=11;return handled;}
bool TryGuestConditionVariableOperation(std::string_view,const Request&r,uint64_t&result){
 ++called;observed=r.integer_arguments[2];result=13;return handled;}
bool Invoke(std::string_view symbol,uint64_t&result){
''' + fast + r'''
 ++fallback;return false;}
int main(){uint64_t result{};
 for(const auto&[symbol,route]:Gen5ThreadHleRoutes){
  request.integer_arguments[0]=19;request.integer_arguments[1]=23;request.integer_arguments[2]=29;
  auto before=called;assert(Invoke(symbol,result)&&called==before+1&&!fallback);
  assert(observed==(route==Gen5ThreadHleRoute::Mutex?19:route==Gen5ThreadHleRoute::Semaphore?23:29));
  request.integer_arguments[0]=31;request.integer_arguments[1]=37;request.integer_arguments[2]=41;
  assert(Invoke(symbol,result)&&called==before+2);
  assert(observed==(route==Gen5ThreadHleRoute::Mutex?31:route==Gen5ThreadHleRoute::Semaphore?37:41));
 }
 request.integer_arguments[0]=0;assert(Invoke("9UK1vLZQft4",result)&&result==0x80020003);
 handled=false;assert(!Invoke("9UK1vLZQft4",result)&&!fallback); // Same original handler result.
 handled=true;selected=false;auto before=called;
 assert(!Invoke("9UK1vLZQft4",result)&&called==before&&fallback==1);
 selected=true;assert(!Invoke("not-a-route",result)&&called==before&&fallback==2);
 for(auto[nid,route]:Gen5ThreadHleRoutes){
  assert(ClassifyGen5ThreadHle(nid)==route);
  for(size_t pos=0;pos<nid.size();++pos){char bad[11];for(size_t i=0;i<11;++i)bad[i]=nid[i];
   bad[pos]='?';assert(ClassifyGen5ThreadHle({bad,11})==Gen5ThreadHleRoute::None);}
  assert(ClassifyGen5ThreadHle(nid.substr(0,10))==Gen5ThreadHleRoute::None);
 }
}
''')

    def test_shutdown_negative_and_default_path_are_retained_before_dispatch(self):
        body=support.block((SRC/'runtime_api.cpp').read_text(),'bool TryInvokeBuiltinHle(')
        fast=body.index('GpuGuestMemoryContext::ThreadHleDispatchSelected()')
        self.assertLess(body.index('g_runtime.shutdown_requested.load('),fast)
        self.assertLess(body.index('negative_cache.thunks[negative_cache_index] =='),fast)
        self.assertLess(body.index('const auto symbol = HleSymbol(request.function);'),fast)
        self.assertIn('diag-ps5-direct-thread-hle-scoped',(SRC/'runtime_api.cpp').read_text())


if __name__=='__main__':unittest.main()

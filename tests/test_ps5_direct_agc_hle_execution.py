"""Execute the direct routes against unchanged production cold branches."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'src/executor/ps5_desktop'


class DirectAgcHleExecution(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_exact_routes_same_handlers_arguments_results_and_refusals(self):
        source=(SRC/'runtime_api.cpp').read_text()
        body=support.block(source,'bool TryInvokeBuiltinHle(')
        table=(SRC/'gen5_agc_hle_routes.h').read_text()
        pairs=re.findall(r'\{"([^"]+)", Gen5AgcHleRoute::(\w+)\}',table)
        self.assertEqual(len(pairs),17)
        blocks=[]
        for nid,_ in pairs:
            point=body.index('"'+nid+'"')
            start=body.rfind('    if (symbol == ',0,point)
            cold=support.block(body[start:],'    if (symbol == ')
            self.assertIn('"'+nid+'"',cold)
            if cold not in blocks: blocks.append(cold)
        helper=support.block(source,'bool InvokeDirectAgcHle(')
        route=support.block(body,'    if (GpuGuestMemoryContext::AgcHleDispatchSelected())')
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "''' + (SRC/'gen5_agc_hle_routes.h').as_posix()+r'''"
#include <array>
#include <atomic>
#include <cassert>
namespace Lsx4::Translation {struct HleBridgeRequest {uint64_t integer_arguments[6]{};};}
using Request=Lsx4::Translation::HleBridgeRequest;
using namespace Lsx4::Ps5Desktop;
constexpr uint32_t AgcRCxRegsIndirect=31,AgcRShRegsIndirect=47,AgcRUcRegsIndirect=59;
constexpr int ANDROID_LOG_INFO=4;
template<class...T>void __android_log_print(T...){}
bool selected=true,handled=true;unsigned calls{};uint64_t observed{},kind{};
struct GpuGuestMemoryContext{static bool AgcHleDispatchSelected(){return selected;}};
bool Hit(unsigned k,const Request&r,uint32_t mode,uint64_t&result){
 ++calls;kind=k;observed=r.integer_arguments[0]^r.integer_arguments[5]^mode;
 result=observed^0x80020016ULL;return handled;}
#define SIMPLE(name,k) bool name(const Request&r,uint64_t&v){return Hit(k,r,0,v);}
SIMPLE(TryAgcSetShRegisterRange,1) SIMPLE(TryAgcEventWrite,2)
SIMPLE(TryAgcAcquireMem,3) SIMPLE(TryAgcWaitRegMem,4) SIMPLE(TryAgcReleaseMem,5)
SIMPLE(TryAgcPatchWaitRegMemAddress,6) SIMPLE(TryAgcWriteData,7)
SIMPLE(TryAgcDcbDrawIndex,8) SIMPLE(TryAgcDcbDrawIndexAuto,9) SIMPLE(TryAgcDcbPopMarker,10)
bool TryAgcPatchIndirectCount(const Request&r,uint32_t mode,uint64_t&v){return Hit(11,r,mode,v);}
bool TryAgcSetRegistersIndirect(const Request&r,uint32_t mode,uint64_t&v){return Hit(12,r,mode,v);}
''' + helper + r'''
bool Fast(std::string_view symbol,const Request&request,uint64_t&result){
''' + route + r'''
return false;}
bool Original(std::string_view symbol,const Request&request,uint64_t&result){
''' + '\n'.join(blocks) + r'''
return false;}
int main(){Request r{};
 for(auto[nid,route]:Gen5AgcHleRoutes)for(auto ok:{false,true})for(auto v:{0ULL,17ULL,UINT64_MAX}){
  handled=ok;r.integer_arguments[0]=v;r.integer_arguments[5]=v+29;
  uint64_t first=3,second=3;calls=0;
  assert(Original(nid,r,first)==ok&&calls==1);auto wanted=observed,wanted_kind=kind;
  calls=0;assert(Fast(nid,r,second)==ok&&calls==1); // Refusal MUST NOT re-enter cold handler.
  assert(first==second&&observed==wanted&&kind==wanted_kind);
  selected=false;calls=0;assert(!Fast(nid,r,second)&&calls==0);selected=true;
 }
 for(auto[nid,route]:Gen5AgcHleRoutes){assert(ClassifyGen5AgcHle(nid)==route);
  for(size_t i=0;i<11;++i){char bad[11];for(size_t j=0;j<11;++j)bad[j]=nid[j];bad[i]='?';
   uint64_t result{};calls=0;assert(ClassifyGen5AgcHle({bad,11})==Gen5AgcHleRoute::None);
   assert(!Fast({bad,11},r,result)&&!calls);}
  assert(ClassifyGen5AgcHle(nid.substr(0,10))==Gen5AgcHleRoute::None);
 }
}
''')

    def test_no_earlier_handler_shadow_and_original_lifecycle(self):
        text=(SRC/'runtime_api.cpp').read_text()
        body=support.block(text,'bool TryInvokeBuiltinHle(')
        routed=set(re.findall(r'\{"([^"]+)", Gen5AgcHleRoute::', (SRC/'gen5_agc_hle_routes.h').read_text()))
        earliest=min(body.index('"'+nid+'"') for nid in routed)
        prefix=body[:earliest]
        self.assertFalse(routed & set(re.findall(r'"([A-Za-z0-9+\-]{11})"',prefix)))
        for name in ('audio_out2_runtime.inl','font_runtime.inl','rwlock_runtime.inl',
                     'pthread_keys_runtime.inl','posix_semaphore_runtime.inl',
                     'fex_pure_rax_hle.h','gen5_thread_hle_routes.h'):
            self.assertFalse(routed & set(re.findall(r'"([A-Za-z0-9+\-]{11})"',(SRC/name).read_text())))
        for name in ('TryGuestPthreadAttributeOperation','TryGuestThreadIdOperation'):
            self.assertFalse(routed & set(re.findall(r'"([A-Za-z0-9+\-]{11})"', support.block(text,'bool '+name+'('))))
        at=body.index('GpuGuestMemoryContext::AgcHleDispatchSelected()')
        for prior in ('g_runtime.shutdown_requested.load(', 'negative_cache.thunks[negative_cache_index] ==',
                      'const auto symbol = HleSymbol(request.function);'):
            self.assertLess(body.index(prior),at)
        gate=support.block(text,'    static bool AgcHleDispatchSelected()')
        self.assertIn('ThreadHleDispatchSelected()',gate)
        self.assertIn('g_ps5_marker_title_ready.load',gate)
        self.assertIn('"diag-ps5-direct-agc-hle-scoped"',gate)
        self.assertIn('static std::atomic<int> selected{-1};',gate)


if __name__=='__main__':unittest.main()

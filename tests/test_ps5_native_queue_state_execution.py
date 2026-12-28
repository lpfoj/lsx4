"""Execute native AGC queue isolation/suspend contracts; legacy remains separate."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'src/executor/ps5_desktop/runtime_api.cpp'

class NativeQueueState(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_queue_lifetime_and_graphics_only_suspend(self):
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/agc_queue_state.h').as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 NativeAgcQueues queues;
 auto& graphics=queues.Begin(0);
 graphics.context[0x202]=0xcc0000;graphics.shader[1]=11;
 graphics.index_base=0x100000000ULL;graphics.index_capacity=77;
 graphics.index_type=1;graphics.instances=0;graphics.indirect_dispatch_base=0x200000000ULL;
 auto& compute=queues.Begin(0x20);compute.context[0x202]=0xcc0020;compute.shader[1]=22;
 assert(queues.Begin(0).context.at(0x202)==0xcc0000);
 assert(queues.Begin(0).shader.at(1)==11&&queues.Begin(0x20).shader.at(1)==22);
 assert(queues.Begin(0).instances==0&&queues.Begin(0).index_capacity==77);
 queues.SuspendGraphics();queues.SuspendGraphics(); // idempotent before next graphics work
 assert(queues.Begin(0x20).context.at(0x202)==0xcc0020);
 auto& reset=queues.Begin(0);
 assert(reset.context.empty()&&reset.shader.empty()&&reset.uconfig.empty());
 assert(!reset.index_base&&!reset.index_capacity&&!reset.index_type&&reset.instances==1&&!reset.indirect_dispatch_base);
 reset.context[0x202]=0xcc0010;assert(queues.Begin(0).context.at(0x202)==0xcc0010);
 for(unsigned q=0x20;q<0x58;q++)queues.Begin(q).shader[1]=q;
 for(unsigned q=0x20;q<0x58;q++)assert(queues.Begin(q).shader.at(1)==q);
 for(auto q:{1u,0x1fu,0x58u,0xffffffffu}){
  assert(!NativeAgcQueues::Valid(q));bool threw=false;
  try{queues.Begin(q);}catch(const std::invalid_argument&){threw=true;}assert(threw);
 }
 queues.Clear();assert(queues.Begin(0x20).shader.empty()&&queues.Begin(0).context.empty());
}
''')

    def test_real_hle_routes_preserve_legacy_and_validate_native_queue(self):
        source=SOURCE.read_text(encoding='utf-8')
        acb=execution.block(source,'bool TryAgcDriverSubmitAcb(')
        suspend=execution.block(source,'bool TryAgcSuspendPoint(')
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/agc_queue_state.h').as_posix()+'"\n'+r'''
#include <array>
#include <cassert>
#include <mutex>
namespace Lsx4::Translation{struct HleBridgeRequest{std::array<uint64_t,6> integer_arguments{};};}
bool full=false; bool UseFullGen5Graphics(){return full;}
std::mutex g_agc_submit_mutex;
struct Runtime{std::mutex mutex;Lsx4::Ps5Desktop::NativeAgcQueues agc_native_queues;} g_runtime;
uint64_t OrbisError(uint32_t error){return error;}
uint32_t seen_queue=99;uint64_t seen_packet=0;unsigned calls=0;
bool TryAgcDriverSubmitDcb(const Lsx4::Translation::HleBridgeRequest&r,uint64_t&result,uint32_t q=0){
 seen_queue=q;seen_packet=r.integer_arguments[0];calls++;result=0;return true;
}
'''+acb+'\n'+suspend+r'''
int main(){
 Lsx4::Translation::HleBridgeRequest request;uint64_t result;
 request.integer_arguments={1,0x1000,0,0,0,0};
 assert(TryAgcDriverSubmitAcb(request,result)&&!result&&seen_queue==0&&seen_packet==0x1000);
 full=true;assert(TryAgcDriverSubmitAcb(request,result)&&result==0x80020003&&calls==1);
 for(auto q:{0x20u,0x57u}){request.integer_arguments[0]=q;assert(TryAgcDriverSubmitAcb(request,result)&&!result&&seen_queue==q);}
 for(auto q:{0ULL,0x58ULL,0x100000020ULL}){request.integer_arguments[0]=q;assert(TryAgcDriverSubmitAcb(request,result)&&result==0x80020003);}
 g_runtime.agc_native_queues.Begin(0).shader[1]=1;g_runtime.agc_native_queues.Begin(0x20).shader[1]=2;
 full=false;assert(TryAgcSuspendPoint(result)&&!result);assert(g_runtime.agc_native_queues.Begin(0).shader.at(1)==1);
 full=true;assert(TryAgcSuspendPoint(result)&&!result);assert(g_runtime.agc_native_queues.Begin(0).shader.empty());
 assert(g_runtime.agc_native_queues.Begin(0x20).shader.at(1)==2);
}
''')
        dcb=execution.block(source,'bool TryAgcDriverSubmitDcb(')
        self.assertIn('const bool native_queue = UseFullGen5Graphics()',dcb)
        self.assertIn('NativeAgcQueues::Valid(queue)',dcb)
        self.assertEqual(dcb.count('agc_native_queues.Begin(queue)'),2)
        self.assertIn('} else {\n        g_runtime.agc_cx_registers = cx_registers;',dcb)
        self.assertEqual(source.count('g_runtime.agc_native_queues.Clear();'),2)
        self.assertIn('return TryAgcSuspendPoint(result);',source)

    def test_cache_suppression_is_ps5_only_explicit_and_non_destructive(self):
        source=SOURCE.read_text(encoding='utf-8')
        marker=execution.block(source,'bool Ps5PersistentCacheMarkerEnabled(')
        self.assertIn('diag-ps5-no-persistent-cache',marker)
        self.assertLess(marker.index('diag-ps5-no-persistent-cache'),marker.index('run-jit-persistent-jit-cache'))
        self.assertNotIn('remove(',marker)
        self.assertNotIn('rename(',marker)
        self.assertNotIn('PPSA21564',marker)
        self.execute(r'''
#include <filesystem>
#include <system_error>
#include <fstream>
#include <cassert>
'''+marker+r'''
int main(){
 const std::filesystem::path root="cache-diagnostic-test";
 std::filesystem::create_directory(root);
 assert(!Ps5PersistentCacheMarkerEnabled(root));
 {std::ofstream file(root/"run-jit-persistent-jit-cache",std::ios::binary);file<<"1\n";}
 assert(Ps5PersistentCacheMarkerEnabled(root));
 {std::ofstream file(root/"diag-ps5-no-persistent-cache");file<<"owned test";}
 assert(!Ps5PersistentCacheMarkerEnabled(root));
 assert(std::filesystem::file_size(root/"run-jit-persistent-jit-cache")==2);
 std::filesystem::remove(root/"diag-ps5-no-persistent-cache");
 assert(Ps5PersistentCacheMarkerEnabled(root));
 assert(!Ps5PersistentCacheMarkerEnabled({}));
 std::filesystem::remove(root/"run-jit-persistent-jit-cache");
 std::filesystem::remove(root);
}
''')

if __name__=='__main__':unittest.main()

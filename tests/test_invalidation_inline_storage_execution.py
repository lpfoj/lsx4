"""Execute the production drain with real Boost small_vector and controlled arrivals."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pm4_host_completion_order_execution import extract
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp'
PRELUDE = r'''
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <functional>
#include <iostream>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <vector>
#include <boost/container/small_vector.hpp>
#include "common/scope_exit.h"
using u32=uint32_t; using u64=uint64_t; using VAddr=uint64_t;
bool enabled=false, bounded=false;
bool ExecutorInlineInvalidationCompletionStorageEnabled(){return enabled;}
bool ExecutorBoundedGuestInvalidationDrainEnabled(){return bounded;}
thread_local bool executor_draining_guest_invalidations=false;
template<class F> bool DrainNestedGuestInvalidations(F&&,bool result){return result;}
struct Liverpool {bool terminal=false; bool IsRendererTerminal(){return terminal;}};
struct CV {int one=0,all=0;void notify_one(){++one;}void notify_all(){++all;}};
struct Rasterizer {
 struct GuestInvalidationRequest {
  VAddr addr=0;u64 size=1; bool owned=false,released=false,result=false,retry=false,complete=false;
  bool publish_gpu_images=false;
  bool(*validator)(void*,VAddr,u64,u64)=nullptr;void*validator_context=nullptr;u64 validation_token=0;
 };
 Liverpool device;Liverpool*liverpool=&device;
 std::mutex guest_invalidation_mutex;CV guest_invalidation_completion_cv;
 boost::container::small_vector<GuestInvalidationRequest*,16> pending_guest_invalidations;
 bool guest_invalidation_drain_queued=true,guest_invalidation_handoff_pending=false;
 std::atomic<bool>guest_invalidation_followup_pending{false};
 std::vector<u64>trace;std::function<void()>arrival=[]{};
 bool FailPendingGuestInvalidationsIfTerminalLocked() noexcept;
 void ReleaseNoWaitRequest(GuestInvalidationRequest*r){r->released=true;}
 bool InvalidateMemory(VAddr addr,u64 size){trace.push_back(addr);trace.push_back(size);arrival();return true;}
 bool InvalidateMemoryBeforeGuestWrite(VAddr addr,u64 size){trace.push_back(999);return InvalidateMemory(addr,size);}
 void DrainGuestInvalidationsImpl();
};
void check(bool value,const char*m){if(!value)throw std::runtime_error(m);}
'''
MAIN = r'''
int main(){try{
 for(int n:{1,6,16,17,64,65})for(int mode=0;mode<6;++mode){
  std::vector<u64>expected;
  for(bool on:{false,true}){
   enabled=on;bounded=mode==4;
   Rasterizer r;std::vector<Rasterizer::GuestInvalidationRequest>requests(n+1);
   for(int i=0;i<n;++i){auto&q=requests[i];q.addr=i*4;q.size=4;
    q.publish_gpu_images=(i%3)==0;q.owned=mode==3;
    if(mode==1){q.validator=[](void*,VAddr,u64,u64 token){return token!=0;};q.validation_token=i%2;}
    r.pending_guest_invalidations.push_back(&q);
   }
   if(mode==2||mode==4){requests[n].addr=10000;
    r.arrival=[&,once=false]()mutable{if(!once){once=true;r.pending_guest_invalidations.push_back(&requests[n]);}};
   }
   if(mode==5)r.device.terminal=true;
   r.DrainGuestInvalidationsImpl();
   check(!executor_draining_guest_invalidations,"TLS drain scope leaked");
   for(int i=0;i<n;++i){auto&q=requests[i];
    check(q.owned?q.released:q.complete,"request lost");
    if(mode==1)check(q.result==bool(i%2),"stale validator accepted");
    if(mode==5)check(!q.result&&!q.retry,"terminal success/retry");
   }
   if(mode==2){check(!requests[n].complete,"late request prematurely released");
    check(r.guest_invalidation_handoff_pending,"late handoff lost");
    r.DrainGuestInvalidationsImpl();check(requests[n].complete,"late request lost");}
   auto state=r.trace;
   for(auto&q:requests)state.insert(state.end(),{q.result,q.retry,q.complete,q.released});
   state.insert(state.end(),{u64(r.guest_invalidation_completion_cv.one),u64(r.guest_invalidation_completion_cv.all),
    r.guest_invalidation_drain_queued,r.guest_invalidation_handoff_pending,r.guest_invalidation_followup_pending.load()});
   if(!on)expected=state;else check(state==expected,"storage changed completion semantics");
  }
 }
 // The exact storage initialization in the production body is spliced here.
 for(bool on:{false,true}){enabled=on;
  using GuestInvalidationRequest=Rasterizer::GuestInvalidationRequest;
  using RequestBatch=boost::container::small_vector<GuestInvalidationRequest*,16>;
  constexpr size_t MaxRequestsPerDrain=64;
  /*STORAGE*/
  check(on?completed_requests.capacity()<64:completed_requests.capacity()>=64,"eager allocation still active");
 }
 std::cout<<"PASS 36 paired drains, ownership, terminal, validation, handoff and inline capacity\n";
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
'''


class InvalidationInlineStorage(unittest.TestCase):
    def test_production_drain_equivalence(self):
        source = SOURCE.read_text()
        body = extract(source, 'void Rasterizer::DrainGuestInvalidationsImpl(')
        storage = body[body.index('    RequestBatch completed_requests;'):body.index('    bool wake_multiple_requests')]
        code = (PRELUDE + extract(source, 'bool Rasterizer::FailPendingGuestInvalidationsIfTerminalLocked(')
                + body + MAIN.replace('/*STORAGE*/', storage))
        with tempfile.TemporaryDirectory(prefix='lsx4-inline-invalidation-') as temp:
            directory = Path(temp)
            src = directory/'test.cpp'
            exe = directory/('test.exe' if os.name == 'nt' else 'test')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            includes = [ROOT/'funnel-arm/src', ROOT/'externals/ext-boost']
            args = ([str(src), *['/I'+str(p) for p in includes], '/Fe:'+str(exe), '/Fo:'+str(directory/'test.obj')]
                    if msvc else [str(src), *['-I'+str(p) for p in includes], '-o', str(exe)])
            result = subprocess.run(cmd+args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            print(result.stdout.strip())

    def test_default_off_title_gate_and_ps5_exclusion(self):
        gate = extract(SOURCE.read_text(), 'static bool ExecutorInlineInvalidationCompletionStorageEnabled(')
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)', gate)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', gate)
        self.assertIn('MemoryPatcher::g_game_serial.empty()', gate)
        self.assertIn('run-enable-inline-invalidation-completion-storage-ab', gate)


if __name__ == '__main__':
    unittest.main()

"""Execute qualified aggregate credits without changing ONE-tail/fence safety."""
from pathlib import Path
import hashlib
import json
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_completion_recycling_execution as recycling

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'src/executor/ps5_desktop'


def before_r74_presenter(source):
    if b'Aggregate draw capacity is distinct' in source:
        from tests.test_ps5_frame_queue_aggregate_execution import before_r75_presenter
        source=before_r75_presenter(source)
    old = source
    changes = [
        ('#include "executor/ps5_desktop/gen5_frame_queue_policy.h"\n', ''),
        ('    Gen5FrameQueuePolicy frame_queue_policy{};\n', ''),
        ('    return presenter.frame_queue_policy.Fits(presenter.queued_draw_count, presenter.queued_draw_bytes,\n'
         '        draws, bytes, added_bytes, Gen5ActiveDrawLimit(presenter));',
         '    return presenter.queued_draw_count <= Gen5ActiveDrawLimit(presenter) &&\n'
         '        draws <= Gen5ActiveDrawLimit(presenter) - presenter.queued_draw_count &&\n'
         '        presenter.queued_draw_bytes <= Gen5DeferredDrawBytes &&\n'
         '        bytes <= Gen5DeferredDrawBytes - presenter.queued_draw_bytes &&\n'
         '        added_bytes <= Gen5DeferredDrawBytes - presenter.queued_draw_bytes - bytes;'),
        ('        presenter.frame_queue_policy = Gen5FrameQueuePolicy::Select(presenter.reference_combat_flow &&\n'
         '            Ps5TitleScopedDiagnosticEnabled("diag-ps5-frame-queue-budget-scoped"), frame_budget);\n', ''),
        ('            try { g_gen5_native_batch = std::make_unique<Gen5NativeBatch>(\n'
         '                std::chrono::milliseconds(presenter.frame_queue_policy.DelayMs())); }',
         '            try { g_gen5_native_batch = std::make_unique<Gen5NativeBatch>(); }'),
        ('            __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-GFX",\n'
         '                "frame-queue-policy selected=%u queue-bytes=%zu tail-bytes=%zu draw-limit=%zu native-delay-ms=%u restart-only=1",\n'
         '                unsigned(presenter.frame_queue_policy.Qualified()), presenter.frame_queue_policy.ByteLimit(),\n'
         '                Gen5DeferredDrawBytes, Gen5ActiveDrawLimit(presenter), presenter.frame_queue_policy.DelayMs());\n', ''),
    ]
    for current, previous in changes:
        assert old.count(current.encode()) == 1
        old = old.replace(current.encode(), previous.encode())
    return old


class FrameQueuePolicy(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_qualification_legacy_equivalence_and_all_overflow_boundaries(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+
            (BASE/'gen5_frame_queue_policy.h').as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){constexpr size_t M=1024u*1024u;auto high=Gen5FrameResourceBudget::Select(true,24ull*1024*M,16ull*1024*M);
 auto wide=Gen5FrameQueuePolicy::Select(true,high),off=Gen5FrameQueuePolicy::Select(false,high);
 assert(wide.Qualified()&&wide.ByteLimit()==512*M&&wide.DelayMs()==16);
 for(auto p:{off,Gen5FrameQueuePolicy{},Gen5FrameQueuePolicy::Select(true,{}),
  Gen5FrameQueuePolicy::Select(true,Gen5FrameResourceBudget::Select(true,8ull*1024*M,6ull*1024*M))}){
  assert(!p.Qualified()&&p.ByteLimit()==128*M&&p.DelayMs()==4);
  for(size_t q:{0u,1u,16u,63u,64u,65u})for(size_t n:{0u,1u,16u,64u,65u})
   for(size_t b:{size_t(0),64*M,128*M,129*M,SIZE_MAX})for(size_t a:{size_t(0),1*M,128*M,SIZE_MAX}){
    const bool old=q<=64&&n<=64-q&&b<=128*M&&a<=128*M-b;
    assert(p.Fits(q,b,n,0,a,64)==old);
   }
 }
 assert(wide.Fits(4,384*M,2,128*M,0,64));
 assert(!wide.Fits(4,384*M,2,128*M,1,64));
 assert(!wide.Fits(4,0,2,128*M+1,0,64)); // One tail still128MiB.
 assert(wide.AggregateDrawLimit(64)==256&&wide.Fits(64,0,1,0,0,64));
 assert(!wide.Fits(256,0,1,0,0,64)&&!wide.Fits(257,0,0,0,0,64));
 assert(!wide.Fits(0,0,65,0,0,64)); // Aggregate budget never enlarges ONE tail.
 assert(!wide.Fits(0,SIZE_MAX,1,1,0,64)&&!wide.Fits(0,0,1,SIZE_MAX,0,64));
 assert(!wide.Fits(0,0,1,1,SIZE_MAX,64)&&!wide.Fits(0,0,1,0,0,0));
 assert(!wide.Fits(0,0,1,0,0,65));}
''')

    def test_actual_cohort_credits_keep_owners_until_original_oldest_retirement(self):
        recycling.CompletionRecycling.execute(self, recycling.CompletionRecycling().renderer()+r'''
int main(){constexpr size_t M=1024u*1024u;Presenter p;p.queued_completion_recycling=true;
 p.frame_queue_policy=Gen5FrameQueuePolicy::Select(true,Gen5FrameResourceBudget::Select(true,24ull*1024*M,16ull*1024*M));
 std::array<std::shared_ptr<NativeProof>,4> native;
 for(unsigned i=0;i<4;++i){enqueue(p,200+i*2,64*M);enqueue(p,201+i*2,64*M);
  auto prepared=NativeProof::Prepare();native[i]=prepared.native;
  assert(TakeGen5QueuedDrawCohort(p,prepared,H<VkCommandBuffer>(19),no_outputs));prepared.resolution.Accept();}
 assert(p.queued_draw_bytes==512*M&&p.queued_draw_count==8&&owners==8);
 for(auto&n:native)assert(!n->waits);
 assert(EnsureGen5QueuedDrawCredits(p,2,128*M));
 assert(native[0]->waits==1&&!native[1]->waits&&!native[2]->waits&&!native[3]->waits);
 assert(p.queued_draw_bytes==384*M&&p.queued_draw_count==6&&owners==6&&p.queued_pressure_waits==1);
 assert(!EnsureGen5QueuedDrawCredits(p,2,128*M+1)&&!native[1]->waits);
 assert(DrainGen5QueuedDrawCohorts(p)&&!owners&&!p.queued_draw_bytes&&!p.queued_draw_count);
 for(auto&n:native)assert(n->waits==1);}
''')

    def test_exact_immediate_r73_ps4_tokens_and_only_restart_scoped_selection(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        source=(BASE/'vulkan_presenter.cpp').read_bytes();old=before_r74_presenter(source)
        manifest=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-sons-r73-20261028/source-inputs-after.json')
        self.assertEqual(hashlib.sha256(old).hexdigest(),json.loads(manifest.read_text())['src/executor/ps5_desktop/vulkan_presenter.cpp'])
        pp=GpuContentPs4Isolation();self.assertEqual(pp.preprocess(old.decode()),pp.preprocess(source.decode()))
        self.assertEqual(pp.preprocess((BASE/'gen5_frame_queue_policy.h').read_text()),[])
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-frame-queue-budget-scoped"), frame_budget)',source.decode())
        self.assertIn('if (draws > Gen5ActiveDrawLimit(presenter) || bytes > Gen5DeferredDrawBytes ||',source.decode())


if __name__=='__main__':unittest.main()

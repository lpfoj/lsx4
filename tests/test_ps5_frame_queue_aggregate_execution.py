"""Separate aggregate draws from ONE-tail/storage limits, never drop owners."""
from pathlib import Path
import hashlib
import json
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_completion_recycling_execution as recycling

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'src/executor/ps5_desktop'


def before_r75_presenter(source):
    old=source
    changes=[
        ('    if (!presenter.frame_queue_policy.Fits(presenter.queued_draw_count, presenter.queued_draw_bytes,\n'
         '            draws, bytes, added_bytes, Gen5ActiveDrawLimit(presenter))) return false;\n'
         '    // Aggregate draw capacity is distinct from the fixed number of cohort\n'
         '    // slots. Full slots MUST request the same oldest real retirement, never\n'
         '    // turn a later failed slot allocation into a fatal admission surprise.\n'
         '    return !presenter.frame_queue_policy.Qualified() || !draws ||\n'
         '        std::any_of(presenter.queued_draw_cohorts.begin(), presenter.queued_draw_cohorts.end(),\n'
         '            [](const auto& cohort) { return !cohort.occupied; });',
         '    return presenter.frame_queue_policy.Fits(presenter.queued_draw_count, presenter.queued_draw_bytes,\n'
         '        draws, bytes, added_bytes, Gen5ActiveDrawLimit(presenter));'),
        ('tail-draw-limit=%zu native-delay-ms=%u','draw-limit=%zu native-delay-ms=%u'),
        ('            __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-GFX",\n'
         '                "frame-queue-policy aggregate-draw-limit=%zu cohort-slots=%zu original-per-tail-contract=1",\n'
         '                presenter.frame_queue_policy.AggregateDrawLimit(Gen5ActiveDrawLimit(presenter)),\n'
         '                presenter.queued_draw_cohorts.size());\n',''),
    ]
    for current,previous in changes:
        assert old.count(current.encode())==1
        old=old.replace(current.encode(),previous.encode())
    return old


class FrameQueueAggregate(unittest.TestCase):
    def test_actual_full_cohort_slots_retire_oldest_instead_of_failed_admission(self):
        recycling.CompletionRecycling.execute(self,recycling.CompletionRecycling().renderer()+r'''
int main(){constexpr size_t M=1024u*1024u;Presenter p;p.queued_completion_recycling=true;
 p.frame_queue_policy=Gen5FrameQueuePolicy::Select(true,Gen5FrameResourceBudget::Select(true,24ull*1024*M,16ull*1024*M));
 std::array<std::shared_ptr<NativeProof>,Gen5DeferredDrawLimit> natives;
 for(unsigned i=0;i<natives.size();++i){enqueue(p,200+i,64);auto prepared=NativeProof::Prepare();natives[i]=prepared.native;
  assert(TakeGen5QueuedDrawCohort(p,prepared,H<VkCommandBuffer>(19),no_outputs));prepared.resolution.Accept();}
 assert(p.queued_draw_count==64&&owners==64&&!Gen5QueuedDrawCreditFits(p,1,64));
 assert(EnsureGen5QueuedDrawCredits(p,1,64)&&natives[0]->waits==1&&p.queued_draw_count==63&&owners==63);
 for(unsigned i=1;i<natives.size();++i)assert(!natives[i]->waits);
 enqueue(p,300,64);auto last=NativeProof::Prepare();assert(TakeGen5QueuedDrawCohort(p,last,H<VkCommandBuffer>(19),no_outputs));
 last.resolution.Accept();assert(p.queued_draw_count==64&&owners==64);
 assert(DrainGen5QueuedDrawCohorts(p)&&!owners&&!p.queued_draw_count&&!p.queued_draw_bytes);}
''')

    def test_exact_r74_source_and_policy_ps4_tokens_remain_absent(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        source=(BASE/'vulkan_presenter.cpp').read_bytes();old=before_r75_presenter(source)
        manifest=json.loads(Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-sons-r74-20261028/source-inputs-after.json').read_text())
        self.assertEqual(hashlib.sha256(old).hexdigest(),manifest['src/executor/ps5_desktop/vulkan_presenter.cpp'])
        pp=GpuContentPs4Isolation();self.assertEqual(pp.preprocess(old.decode()),pp.preprocess(source.decode()))
        self.assertEqual(pp.preprocess((BASE/'gen5_frame_queue_policy.h').read_text()),[])


if __name__=='__main__':unittest.main()

"""Temporary host execution while D is full; no device or acceptance claim."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from tests import test_ps5_early_draw_submission_adapter_execution as adapter_support


class ResidentFirstBatch(unittest.TestCase):
    execute = adapter_support.EarlyDrawSubmissionAdapter.execute

    def fixture(self):
        adapter = adapter_support.EarlyDrawSubmissionAdapter()
        return adapter.fixture(adapter.source()) + adapter.setup()

    def test_short_cohorts_submit_once_at_actual_publication_and_keep_all_owners(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned count=1;count<8;++count)for(bool timeline:{false,true}){
 Presenter p;setup(p);p.resident_attachment_flow=true;p.tile_pass_batch=true;
 p.early_deferred_submit_diagnostic=true;targets_committed=true;
 g_readback_batch_enabled=timeline;
 for(unsigned i=0;i<count;++i){enqueue(p,200+i);kick(p);}
 assert(!submits&&!waits&&!idle_calls&&!inflight&&owners==count);
 assert(p.early_draw_submit_first_batch_holds==count);
 assert(!p.early_draw_submission.PrefixAttempted()&&!p.early_draw_submission.AcceptedPrefix());
 for(const auto& d:p.deferred_draws)assert(!d.submitted&&!d.shared_retired_success);
 expected_live_owners=count;bool witness=false;
 assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness)&&witness);
 check_published();assert(submits==1&&submit_batches.size()==1);
 assert(submit_batches[0].size()==count+1&&waits==1&&!idle_calls&&!owners);
 for(unsigned i=0;i<count;++i)assert(submit_batches[0][i]==200+i);
 assert(accepted_ids.size()==count+1&&freed_ids.size()==count+1);
}}
''', preamble='')

    def test_batches_of_eight_keep_order_and_real_final_fence(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned count=8;count<=16;++count){
 Presenter p;setup(p);p.resident_attachment_flow=true;p.tile_pass_batch=true;
 p.early_deferred_submit_diagnostic=true;targets_committed=true;
 for(unsigned i=0;i<count;++i){enqueue(p,200+i,Gen5DeferredDrawBytes/16);kick(p);}
 assert(submits==count/8&&owners==count&&!waits&&!idle_calls);
 assert(p.early_draw_submission.AcceptedPrefix()==8*(count/8));
 for(unsigned batch=0;batch<count/8;++batch){assert(submit_batches[batch].size()==8);
  for(unsigned i=0;i<8;++i)assert(submit_batches[batch][i]==200+8*batch+i);}
 expected_live_owners=count;bool witness=false;
 assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness)&&witness);
 check_published();assert(submits==count/8+1&&!owners&&waits==1);
 assert(accepted_ids.size()==count+1&&freed_ids.size()==count+1);
}}
''', preamble='')

    def test_observer_drains_short_batch_and_rejection_keeps_original_fallback(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned count:{1u,7u,8u,16u})for(bool reject:{false,true}){
 Presenter p;setup(p);p.resident_attachment_flow=true;p.tile_pass_batch=true;
 p.early_deferred_submit_diagnostic=true;targets_committed=true;
 if(reject)fail_submit_at=1;
 for(unsigned i=0;i<count;++i){enqueue(p,200+i);kick(p);}
 assert(owners==count&&!waits&&!idle_calls&&!write_count);
 fail_submit_at=0;expected_live_owners=count;drain_results={VK_SUCCESS};
 assert(DrainGen5DeferredDraws(p)==VK_SUCCESS);
 assert(!owners&&!inflight&&busy_ids.empty()&&accepted_ids.size()==count);
 assert(submitted_order.size()==count&&!write_count&&waits+idle_calls==1);
 for(unsigned i=0;i<count;++i)assert(submitted_order[i]==200+i);
}}
''', preamble='')

    def test_off_and_optional_entrypoint_refusal_preserve_original_first_submit(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned mode=0;mode<3;++mode){
 Presenter p;setup(p);p.resident_attachment_flow=mode!=0;p.tile_pass_batch=mode!=1;
 p.early_deferred_submit_diagnostic=mode!=2;targets_committed=true;
 enqueue(p,200);kick(p);
 assert(p.early_draw_submit_first_batch_holds==0);
 assert(submits==(mode!=2));expected_live_owners=1;drain_results={VK_SUCCESS};
 assert(DrainGen5DeferredDraws(p)==VK_SUCCESS);assert(!owners&&!inflight);
}}
''', preamble='')


if __name__ == '__main__':
    unittest.main(verbosity=2)



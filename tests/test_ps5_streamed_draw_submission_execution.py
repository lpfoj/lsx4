"""Exercise real growing-prefix ownership/queue flow, including partial failure."""
import unittest
from tests.test_ps5_early_draw_submission_execution import EarlyDrawSubmissionExecution, PREAMBLE
from tests.test_ps5_early_draw_submission_adapter_execution import EarlyDrawSubmissionAdapter


class StreamedDrawSubmission(unittest.TestCase):
    execute = EarlyDrawSubmissionExecution.execute

    def test_all_bounded_streams_overlap_and_final_fence_owns_every_batch(self):
        self.execute(PREAMBLE + r'''
int main(){
 for(unsigned minimum=1;minimum<=4;++minimum)for(unsigned total=1;total<=16;++total){
  State s;Queue q;std::array<unsigned,16> all{};
  for(unsigned i=0;i<total;++i){all[i]=11+i;q.alive[all[i]]=true;}q.alive[100]=true;
  unsigned issued=0;for(unsigned count=1;count<=total;++count){
   auto commands=std::span<const unsigned>(all).first(count);
   const auto before=s.AcceptedPrefix();const auto submits=q.submits;
   auto r=s.TrySubmitGrowingPrefix(true,true,commands,count*8,minimum,[&](auto suffix)noexcept{
    assert(suffix.data()==commands.data()+before&&suffix.size()==count-before);
    return q.Submit(suffix,0);});
   if(r.attempted){assert(r.acceptance==Accept::Accepted&&s.AcceptedPrefix()==count);issued=count;
    assert(q.submits==submits+1);q.Run();assert(q.executed_count==count);}
   else assert(q.submits==submits&&s.AcceptedPrefix()==before);
   assert(!q.waits&&!q.idle_waits&&!q.retired); // actual work before final CPU prepare
   assert(!s.ResetAfterRelease(false,false));
   for(unsigned i=0;i<count;++i)assert(q.alive[all[i]]);
  }
  auto p=s.BuildPublicationPlan(std::span<const unsigned>(all).first(total),total*8,100u,110u);
  assert(p.Ready()&&p.AcceptedPrefix()==issued&&p.Commands().size()==total-issued+1);
  const auto r=s.TrySubmitFinal(p,[&](auto c,unsigned fence)noexcept{return q.Submit(c,fence);});
  assert(r.attempted&&q.fence==110&&q.count==total+1&&!q.retired);
  auto busy=s.Ownership(total,false,false,true);assert(!busy.publish&&!busy.release_prefix);
  assert(q.Wait(true)&&q.executed_count==total+1);
  for(unsigned i=0;i<total;++i)assert(q.accepted[i]==all[i]);assert(q.accepted[total]==100);
  auto retired=s.Ownership(total,true,false,true);assert(retired.publish&&retired.release_prefix);
  assert(s.ResetAfterRelease(true,false));
 }
}
''')

    def test_second_rejection_identity_change_off_and_unknown_cannot_release_prefix(self):
        self.execute(PREAMBLE + r'''
int main(){
 for(auto fail:{Accept::Rejected,Accept::DeviceLost,static_cast<Accept>(99)}){
  State s;Queue q;std::array<unsigned,4> all{11,12,13,14};for(auto c:all)q.alive[c]=true;
  auto first=s.TrySubmitGrowingPrefix(true,true,std::span<const unsigned>(all).first(1),8,2,
   [&](auto c)noexcept{return q.Submit(c,0);});assert(first.attempted&&q.count==1);
  auto bad=all;bad[0]=15;unsigned unexpected=0;
  auto reject=[&](auto)noexcept{++unexpected;return Accept::Accepted;};
  assert(!s.TrySubmitGrowingPrefix(false,true,all,32,2,reject).attempted);
  assert(!s.TrySubmitGrowingPrefix(true,false,all,32,2,reject).attempted);
  assert(s.TrySubmitGrowingPrefix(true,true,bad,32,2,reject).admission==Admission::PrefixMismatch);
  assert(s.TrySubmitGrowingPrefix(true,true,all,7,2,reject).admission==Admission::PrefixMismatch);
  assert(!s.TrySubmitGrowingPrefix(true,true,all,32,0,reject).attempted);
  assert(!s.TrySubmitGrowingPrefix(true,true,all,32,17,reject).attempted);
  assert(!unexpected&&s.AcceptedPrefix()==1&&q.alive[11]);
  auto second=s.TrySubmitGrowingPrefix(true,true,std::span<const unsigned>(all).first(3),24,2,
   [&](auto c)noexcept{assert(c.size()==2&&c[0]==12&&c[1]==13);return q.Submit(c,0,fail);});
  assert(second.attempted&&second.acceptance==fail&&s.AcceptedPrefix()==1&&q.count==1);
  assert(!s.TrySubmitGrowingPrefix(true,true,all,32,2,reject).attempted&&!unexpected);
  if(fail==Accept::Rejected){
   assert(!s.ResetAfterRelease(false,false)&&!s.Ownership(4,false,false,false).release_prefix);
   auto plan=s.BuildDrainPlan(std::span<const unsigned>(all),32,110u);assert(plan.Ready());
   assert(s.TrySubmitFinal(plan,[&](auto c,unsigned f)noexcept{
    assert(c.size()==3&&c[0]==12);return q.Submit(c,f);}).attempted);
   assert(q.Wait(true)&&q.count==4&&s.ResetAfterRelease(true,false));
  }else if(fail==Accept::DeviceLost){assert(s.DeviceLost()&&s.ResetAfterRelease(false,true));}
  else{assert(s.UnknownSubmission()&&!s.ResetAfterRelease(true,false));
   assert(!s.BuildDrainPlan(std::span<const unsigned>(all),32,110u).Ready());
   assert(s.ResetAfterRelease(false,true));}
 }
}
''')

    def test_actual_adapter_stream_failure_then_final_publishes_exact_order(self):
        adapter = EarlyDrawSubmissionAdapter()
        text = adapter.source()
        adapter.execute(adapter.fixture(text) + adapter.setup() + r'''
int main(){
 for(unsigned failed_batch:{0u,2u,3u})for(bool timeline:{false,true}){
  Presenter p;setup(p);g_readback_batch_enabled=timeline;p.early_deferred_submit_diagnostic=true;
  targets_committed=true;fail_submit_at=failed_batch;
  for(unsigned i=0;i<7;++i){enqueue(p,200+i);kick(p);}
  expected_live_owners=7;assert(owners==7&&waits==0&&idle_calls==0);
  const auto prefix=p.early_draw_submission.AcceptedPrefix();
  assert(prefix==(failed_batch==0?7u:failed_batch==2?1u:3u));
  assert(p.early_draw_submit_draws==prefix);
  // Parking the opt-in cannot discard any of these already executing batches.
  p.early_deferred_submit_diagnostic=false;kick(p);
  bool witness=false;assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness)&&witness);
  check_published();assert(!owners&&accepted_ids.size()==8&&freed_ids.size()==8);
  assert(waits==1&&idle_calls==0&&fence_coverage.size()==8);
  for(unsigned i=0;i<7;++i)assert(submitted_order[i]==200+i);
  assert(submitted_order.back()<200&&p.deferred_draws.empty());
 }
}
''', preamble='')


if __name__ == '__main__':
    unittest.main()

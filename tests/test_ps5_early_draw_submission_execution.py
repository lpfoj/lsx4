"""Execute the production bounded prefix ledger; queue/fence doubles, no device."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/gen5_early_draw_submission.h'
PREAMBLE = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + HEADER.as_posix() + '"\n' + r'''
#include <algorithm>
#include <cassert>
#include <cstdlib>
#include <new>
#include <limits>
using namespace Lsx4::Ps5Desktop;
using State=Gen5EarlyDrawSubmission<unsigned>;
using Accept=Gen5EarlySubmitAcceptance;
using Admission=Gen5EarlyDrawAdmission;
bool forbid_alloc{};
void*operator new(std::size_t n){assert(!forbid_alloc);if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}
void operator delete(void*p,std::size_t)noexcept{std::free(p);}
struct Queue {
 std::array<unsigned,40> accepted{},executed{};
 std::array<bool,128> alive{};
 std::size_t count{},executed_count{};unsigned submits{},waits{},idle_waits{},fence{};
 bool retired{},lost{};
 Accept Submit(std::span<const unsigned> commands,unsigned signal,Accept result=Accept::Accepted)noexcept{
  ++submits;
  if(result!=Accept::Accepted){lost=result==Accept::DeviceLost;return result;}
  for(auto c:commands){assert(c<alive.size()&&alive[c]);
   for(std::size_t i=0;i<count;++i)assert(accepted[i]!=c); // actual no-resubmit witness
   accepted[count++]=c;}
  fence=signal;retired=false;return result;
 }
 void Run()noexcept{while(executed_count<count){auto c=accepted[executed_count];assert(alive[c]);
  executed[executed_count++]=c;}}
 bool Wait(bool completes)noexcept{++waits;if(completes){Run();retired=true;}return retired;}
 bool Idle(bool completes)noexcept{++idle_waits;if(completes){Run();retired=true;}return retired;}
};
'''


class EarlyDrawSubmissionExecution(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_exact_refusals_identity_and_combined_bounds_no_allocations(self):
        self.execute(PREAMBLE + r'''
int main(){
 forbid_alloc=true;State s;std::array<unsigned,17> all{};
 for(unsigned i=0;i<all.size();++i)all[i]=i+1;
 unsigned calls=0;auto cb=[&](auto)noexcept{++calls;return Accept::Accepted;};
 auto try_prefix=[&](bool on,bool committed,size_t count,size_t bytes){
  return s.TrySubmitPrefix(on,committed,std::span<const unsigned>(all).first(count),bytes,cb);};
 assert(try_prefix(false,true,2,16).admission==Admission::Off&&!s.PrefixAttempted());
 assert(try_prefix(true,false,2,16).admission==Admission::OwnershipUncommitted);
 assert(try_prefix(true,true,0,0).admission==Admission::Empty);
 assert(try_prefix(true,true,17,0).admission==Admission::DrawLimit);
 assert(try_prefix(true,true,1,Gen5DeferredDrawBytes+1).admission==Admission::ByteLimit);
 assert(try_prefix(true,true,1,SIZE_MAX).admission==Admission::ByteLimit);
 all[0]=0;assert(try_prefix(true,true,2,0).admission==Admission::InvalidHandle);
 all[0]=1;all[1]=1;assert(try_prefix(true,true,2,0).admission==Admission::DuplicateCommand);
 all[1]=2;assert(!calls&&!s.PrefixAttempted()&&s.AcceptedPrefix()==0);
 assert(s.Fits(15,Gen5DeferredDrawBytes-4,4));
 assert(!s.Fits(16,0,0)&&!s.Fits(0,SIZE_MAX,0)&&!s.Fits(0,1,SIZE_MAX));
 auto r=try_prefix(true,true,2,16);assert(r.attempted&&calls==1&&s.AcceptedPrefix()==2);
 assert(try_prefix(true,true,3,24).admission==Admission::AlreadyAttempted&&calls==1);
 assert(!s.Fits(1,16,4)&&!s.Fits(2,15,4));
 assert(s.Fits(15,Gen5DeferredDrawBytes-4,4)&&!s.Fits(16,32,1));
 auto span=std::span<const unsigned>(all).first(3);
 all[0]=9;assert(s.BuildPublicationPlan(span,24,99u,100u).Admission()==Admission::PrefixMismatch);
 all[0]=1;assert(s.BuildPublicationPlan(span,15,99u,100u).Admission()==Admission::PrefixMismatch);
 assert(s.BuildPublicationPlan(span.first(1),16,99u,100u).Admission()==Admission::PrefixMismatch);
 assert(s.BuildPublicationPlan(span.first(2),17,99u,100u).Admission()==Admission::PrefixMismatch);
 assert(s.BuildPublicationPlan(span,24,0u,100u).Admission()==Admission::InvalidHandle);
 assert(s.BuildPublicationPlan(span,24,99u,0u).Admission()==Admission::InvalidHandle);
 assert(s.BuildPublicationPlan(span,24,1u,100u).Admission()==Admission::DuplicateCommand);
 all[2]=2;assert(s.BuildPublicationPlan(span,24,99u,100u).Admission()==Admission::DuplicateCommand);
 all[2]=3;auto p=s.BuildPublicationPlan(span,24,99u,100u);
 assert(p.Ready()&&p.AcceptedPrefix()==2&&p.UnsubmittedDraws()==1&&p.TotalDraws()==3);
 assert(p.Commands().size()==2&&p.Commands()[0]==3&&p.Commands()[1]==99&&p.PublicationFence()==100);
 assert(p.RequiresRetirement()&&p.IncludesPublication());
 auto full=s.BuildPublicationPlan(std::span<const unsigned>(all).first(16),Gen5DeferredDrawBytes,99u,100u);
 assert(full.Ready()&&full.Commands().size()==15&&full.TotalDraws()==16);
 assert(!s.ResetAfterRelease(false,false));forbid_alloc=false;
}
''')

    def test_actual_submit_can_complete_prefix_before_next_cpu_prepare(self):
        self.execute(PREAMBLE + r'''
int main(){
 State s;Queue q;std::array<unsigned,3> all{11,12,13};
 for(auto c:all)q.alive[c]=true;q.alive[20]=true;
 bool target_ownership_committed=false,next_cpu_prepared=false;unsigned cpu_reads=0,writes=0;
 auto prefix=[&](auto commands)noexcept{
  assert(target_ownership_committed&&!next_cpu_prepared&&commands.size()==1);
  return q.Submit(commands,0); // no fence, no wait
 };
 auto r=s.TrySubmitPrefix(true,target_ownership_committed,std::span<const unsigned>(all).first(1),8,prefix);
 assert(!r.attempted&&!q.submits&&!s.AcceptedPrefix());
 target_ownership_committed=true;
 r=s.TrySubmitPrefix(true,true,std::span<const unsigned>(all).first(1),8,prefix);
 assert(r.attempted&&r.acceptance==Accept::Accepted&&q.submits==1&&!q.waits&&!q.fence);
 q.Run();assert(q.executed_count==1&&!next_cpu_prepared); // demonstrable overlap possibility
 assert(s.Fits(1,8,8));++cpu_reads;next_cpu_prepared=true;
 // ReadAll/CPU conversion of later inputs still happens at its original point.
 assert(cpu_reads==1&&q.alive[11]);
 auto p=s.BuildPublicationPlan(std::span<const unsigned>(all),24,20u,30u);
 assert(p.Ready()&&p.Commands().size()==3&&p.Commands()[0]==12&&p.Commands()[1]==13&&p.Commands()[2]==20);
 r=s.TrySubmitFinal(p,[&](auto commands,unsigned fence)noexcept{
  assert(next_cpu_prepared&&q.alive[11]&&q.alive[12]&&q.alive[13]&&q.alive[20]);
  return q.Submit(commands,fence);
 });
 assert(r.attempted&&s.AcceptedPrefix()==3&&q.submits==2&&q.fence==30);
 auto held=s.Ownership(3,false,false,true);
 assert(held.valid&&!held.release_prefix&&!held.promote_prefix&&!held.publish);
 assert(!s.ResetAfterRelease(false,false)&&!q.retired&&!writes);
 // The unchanged final fence retires ALL earlier same-queue commands.
 assert(q.Wait(true)&&q.executed_count==4);
 std::array<unsigned,4> expected{11,12,13,20};assert(q.accepted==q.executed);
 for(unsigned i=0;i<4;++i)assert(q.executed[i]==expected[i]);
 auto done=s.Ownership(3,q.retired,false,true);
 assert(done.release_prefix&&done.release_suffix&&done.promote_prefix&&done.publish);
 std::array<unsigned char,8> guest{1,2,3,4,5,6,7,8};
 guest[7]=77; // changed padding sampled at the SAME post-fence publication point
 if(done.publish){++cpu_reads;auto fresh=guest;std::fill_n(fresh.begin(),4,9);guest=fresh;++writes;}
 assert(cpu_reads==2&&writes==1&&guest[0]==9&&guest[7]==77);
 for(auto c:all)q.alive[c]=false;q.alive[20]=false;
 assert(s.ResetAfterRelease(true,false)&&!s.AcceptedPrefix()&&!s.PrefixAttempted());
}
''')

    def test_empty_suffix_still_needs_real_retirement_and_publication_only_submit(self):
        self.execute(PREAMBLE + r'''
int main(){
 for(bool publish:{false,true}){
  State s;Queue q;std::array<unsigned,2> all{11,12};
  q.alive[11]=q.alive[12]=q.alive[20]=true;
  s.TrySubmitPrefix(true,true,std::span<const unsigned>(all),16,[&](auto c)noexcept{return q.Submit(c,0);});
  auto p=publish?s.BuildPublicationPlan(std::span<const unsigned>(all),16,20u,30u):
                 s.BuildDrainPlan(std::span<const unsigned>(all),16,30u);
  assert(p.Ready()&&p.UnsubmittedDraws()==0&&p.RequiresRetirement());
  assert(p.Commands().size()==(publish?1u:0u));
  auto held=s.Ownership(2,false,false,true);
  assert(!held.release_prefix&&!held.publish&&!held.promote_prefix&&!s.ResetAfterRelease(false,false));
  if(publish){
   auto r=s.TrySubmitFinal(p,[&](auto c,unsigned f)noexcept{assert(c.size()==1&&c[0]==20);return q.Submit(c,f);});
   assert(r.attempted&&q.submits==2&&q.fence==30&&!q.retired);
   assert(!q.Wait(false));assert(!s.Ownership(2,false,false,true).publish);
   assert(q.Wait(true));assert(s.Ownership(2,true,false,true).publish);
  }else{
   // Root adapter uses existing real queue-idle for accepted-prefix/no-tail.
   assert(q.submits==1&&!q.Idle(false));assert(!s.Ownership(2,false,false,true).release_prefix);
   assert(q.Idle(true));auto done=s.Ownership(2,true,false,true);
   assert(done.release_prefix&&done.promote_prefix&&!done.publish&&q.submits==1);
  }
  assert(s.ResetAfterRelease(true,false));
 }
}
''')

    def test_rejected_tail_never_releases_or_resubmits_accepted_prefix(self):
        self.execute(PREAMBLE + r'''
int main(){
 State s;Queue q;std::array<unsigned,3> all{11,12,13};
 for(auto c:all)q.alive[c]=true;q.alive[20]=true;
 s.TrySubmitPrefix(true,true,std::span<const unsigned>(all).first(2),16,[&](auto c)noexcept{return q.Submit(c,0);});
 auto p=s.BuildPublicationPlan(std::span<const unsigned>(all),24,20u,30u);
 auto r=s.TrySubmitFinal(p,[&](auto c,unsigned f)noexcept{assert(c.size()==2&&c[0]==13);return q.Submit(c,f,Accept::Rejected);});
 assert(r.attempted&&r.acceptance==Accept::Rejected&&s.AcceptedPrefix()==2&&q.count==2&&q.submits==2);
 auto split=s.Ownership(3,false,false,false);
 assert(split.valid&&split.accepted_prefix==2&&split.unsubmitted_suffix==1);
 assert(!split.release_prefix&&split.release_suffix&&!split.promote_prefix&&!split.publish);
 q.alive[13]=q.alive[20]=false; // rejected suffix/private publication only
 assert(q.alive[11]&&q.alive[12]&&!s.ResetAfterRelease(false,false));
 unsigned unexpected=0;
 r=s.TrySubmitFinal(p,[&](auto,unsigned)noexcept{++unexpected;return Accept::Accepted;});
 assert(!r.attempted&&r.admission==Admission::FinalAttempted&&!unexpected);
 assert(!s.BuildDrainPlan(std::span<const unsigned>(all),24,30u).Ready());
 // Rejected suffix does NOT turn queue-idle timeout/error into retirement.
 assert(!q.Idle(false)&&!s.Ownership(3,false,false,false).release_prefix);
 assert(q.Idle(true));auto safe_error=s.Ownership(3,true,false,false);
 assert(safe_error.release_prefix&&safe_error.release_suffix&&!safe_error.promote_prefix&&!safe_error.publish);
 q.alive[11]=q.alive[12]=false;assert(s.ResetAfterRelease(true,false));
 // Early rejection is an old-route fallback, not an accepted-owner receipt.
 State rejected;unsigned early_calls=0,final_calls=0;
 auto cb=[&](auto)noexcept{++early_calls;return Accept::Rejected;};
 rejected.TrySubmitPrefix(true,true,std::span<const unsigned>(all),24,cb);
 assert(!rejected.AcceptedPrefix()&&rejected.PrefixAttempted());
 assert(!rejected.TrySubmitPrefix(true,true,std::span<const unsigned>(all),24,cb).attempted&&early_calls==1);
 auto full=rejected.BuildPublicationPlan(std::span<const unsigned>(all),24,20u,30u);
 assert(full.Ready()&&full.Commands().size()==4&&full.Commands()[0]==11);
 rejected.TrySubmitFinal(full,[&](auto,unsigned)noexcept{++final_calls;return Accept::Accepted;});
 assert(final_calls==1&&rejected.AcceptedPrefix()==3);
}
''')

    def test_timeout_retired_error_device_loss_and_unknown_evidence_fail_closed(self):
        self.execute(PREAMBLE + r'''
int main(){
 std::array<unsigned,2> all{11,12};
 for(bool lost_at_prefix:{false,true}){
  State s;Queue q;q.alive[11]=q.alive[12]=q.alive[20]=true;
  s.TrySubmitPrefix(true,true,std::span<const unsigned>(all).first(1),8,[&](auto c)noexcept{
   return q.Submit(c,0,lost_at_prefix?Accept::DeviceLost:Accept::Accepted);});
  if(!lost_at_prefix){auto p=s.BuildPublicationPlan(std::span<const unsigned>(all),16,20u,30u);
   s.TrySubmitFinal(p,[&](auto c,unsigned f)noexcept{return q.Submit(c,f,Accept::DeviceLost);});}
  assert(s.DeviceLost());auto d=s.Ownership(2,false,false,true);
  assert(d.release_prefix&&d.release_suffix&&!d.promote_prefix&&!d.publish);
  assert(!s.BuildDrainPlan(std::span<const unsigned>(all),16,30u).Ready());
  assert(s.ResetAfterRelease(false,false)); // ONLY existing device-loss policy, no publication
 }
 State timeout;Queue q;q.alive[11]=q.alive[12]=q.alive[20]=true;
 timeout.TrySubmitPrefix(true,true,std::span<const unsigned>(all).first(1),8,[&](auto c)noexcept{return q.Submit(c,0);});
 auto p=timeout.BuildPublicationPlan(std::span<const unsigned>(all),16,20u,30u);
 timeout.TrySubmitFinal(p,[&](auto c,unsigned f)noexcept{
  auto acceptance=q.Submit(c,f);assert(acceptance==Accept::Accepted);assert(!q.Wait(false));
  return acceptance; // wait timeout MUST NOT be returned as submission rejection
 });
 assert(timeout.AcceptedPrefix()==2&&!q.retired);
 auto pending=timeout.Ownership(2,false,false,false);
 assert(!pending.release_prefix&&!pending.promote_prefix&&!pending.publish);
 assert(!timeout.ResetAfterRelease(false,false));
 assert(q.Idle(true));auto error=timeout.Ownership(2,true,false,false);
 assert(error.release_prefix&&!error.promote_prefix&&!error.publish);
 assert(timeout.ResetAfterRelease(true,false));
 State corrupt;
 corrupt.TrySubmitPrefix(true,true,std::span<const unsigned>(all),16,[](auto)noexcept{return static_cast<Accept>(99);});
 assert(corrupt.UnknownSubmission()&&!corrupt.BuildDrainPlan(std::span<const unsigned>(all),16,30u).Ready());
 auto unknown=corrupt.Ownership(2,false,false,true);
 assert(!unknown.release_prefix&&!unknown.release_suffix&&!unknown.promote_prefix&&!unknown.publish);
 assert(!corrupt.ResetAfterRelease(false,false));assert(corrupt.ResetAfterRelease(false,true));
 assert(!State{}.Ownership(17,false,false,false).valid);
}
''')

    def test_ps4_header_contributes_no_tokens(self):
        compiler, env, msvc = support.compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-early-draw-ps4-') as directory:
            cpp = Path(directory) / 'test.cpp'
            cpp.write_text('#include "' + HEADER.as_posix() + '"\nint preserved;')
            result = subprocess.run(compiler + (['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]),
                                    cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            tokens = re.sub(r'^\s*#pragma once\s*$', '', result.stdout, flags=re.MULTILINE)
            self.assertEqual(re.sub(r'\s+', '', tokens), 'intpreserved;')


if __name__ == '__main__':
    unittest.main()

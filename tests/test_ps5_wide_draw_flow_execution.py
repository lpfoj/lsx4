"""Execute 64-draw ownership with the unchanged default 16-draw policy."""
import unittest
from tests import test_ps5_early_draw_submission_execution as ledger
from tests import test_ps5_completion_recycling_execution as recycling
from tests import test_ps5_queued_draw_cohort_execution as cohort


class WideDrawFlow(unittest.TestCase):
    def test_actual_ledger_default_wide_publication_and_failed_reset(self):
        ledger.EarlyDrawSubmissionExecution.execute(self, ledger.PREAMBLE+r'''
int main() {
 State s;std::array<unsigned,64>commands{};
 for(unsigned i=0;i<commands.size();++i)commands[i]=i+1;
 const auto accept=[](auto)noexcept{return Accept::Accepted;};
 assert(s.TrySubmitPrefix(true,true,commands,0,accept).admission==Admission::DrawLimit);
 assert(!s.SetDrawLimit(0)&&!s.SetDrawLimit(65)&&s.SetDrawLimit(64));
 assert(s.Fits(63,Gen5DeferredDrawBytes,0)&&!s.Fits(64,0,0));
 assert(!s.Fits(1,Gen5DeferredDrawBytes,1));
 auto result=s.TrySubmitPrefix(true,true,commands,4096,accept);
 assert(result.attempted&&s.AcceptedPrefix()==64&&!s.SetDrawLimit(16));
 const auto plan=s.BuildPublicationPlan(commands,4096,99u,100u);
 assert(plan.Ready()&&plan.TotalDraws()==64&&plan.Commands().size()==1);
 assert(!s.ResetAfterRelease(false,false)&&s.ResetAfterRelease(true,false));
 assert(s.Fits(63,0,0)&&!s.Fits(64,0,0));
 assert(s.SetDrawLimit(16)&&!s.Fits(16,0,0));
 assert(s.TrySubmitPrefix(true,true,commands,0,accept).admission==Admission::DrawLimit);
}
''')

    def test_real_cohort_all_64_owners_retire_under_original_byte_and_fence_credits(self):
        fixture = recycling.CompletionRecycling().renderer().replace(
            'std::array<std::vector<std::function<void()>>,256> ops;',
            'std::array<std::vector<std::function<void()>>,1024> ops;')
        recycling.CompletionRecycling.execute(self, fixture+r'''
int main() {
 Presenter p;p.queued_completion_recycling=true;p.wide_draws=true;
 assert(p.early_draw_submission.SetDrawLimit(64));
 auto old=add(p,200,64);
 assert(p.queued_draw_count==64&&owners==64);
 assert(!Gen5QueuedDrawCreditFits(p,1,0));
 assert(!EnsureGen5QueuedDrawCredits(p,65,0)&&!old->waits);
 assert(EnsureGen5QueuedDrawCredits(p,1,0)&&old->waits==1);
 assert(!owners&&!p.queued_draw_count&&p.queued_pressure_waits==1);
 assert(p.early_draw_submission.SetDrawLimit(64));
 auto next=add(p,300,32);next->signaled=true;
 assert(EnsureGen5QueuedDrawCredits(p,64,0)&&!next->waits&&!owners);
 p.wide_draws=false;
 assert(!Gen5QueuedDrawCreditFits(p,17,0)&&!EnsureGen5QueuedDrawCredits(p,17,0));
 assert(EnsureGen5QueuedDrawCredits(p,16,0));
}
''')


if __name__ == '__main__':
    unittest.main()

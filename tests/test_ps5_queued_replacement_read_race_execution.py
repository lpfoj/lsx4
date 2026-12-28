"""Actual coordinator: a read publication arriving after batch preflight."""
import unittest
from tests import test_ps5_cpu_read_residency_execution as residency


class QueuedReplacementReadRace(unittest.TestCase):
    execute=residency.CpuReadResidency.execute

    def test_read_after_preflight_completes_old_bytes_before_queued_replacement(self):
        self.execute(residency.CpuReadResidency().fixture()+r'''
int main(){State s;auto old=s.Create(0x38);
 auto next_wait=std::make_shared<Waiter>();auto prepared=Q::Prepare(next_wait);
 auto bytes=std::make_shared<InactiveReadback>();bytes->data.fill(0x72);
 auto source=QueuedSource::Create(prepared.Producer(),bytes,std::make_shared<int>(9));
 auto job=QueuedJob::Create(s.plan,s.canonical,source);assert(job);
 Coordinator::BatchRequest request{s.canonical->range,views,4096,job,true};
 assert(s.coordinator.CanPrepareQueuedBatch({&request,1}));
 std::thread reader([&]{assert(s.coordinator.HandleCpuFault(A+1,false));});
 until([&]{return old.waiter->entered.load();});
 assert((old.ticket.gate->State()==Phase::PublishRequested ||
         old.ticket.gate->State()==Phase::Publishing)&&!s.writes);
 std::atomic<bool>entered{},finished{};Coordinator::Ticket next;
 std::thread replacement([&]{entered=true;next=s.coordinator.Prepare(s.canonical->range,views,4096,job);finished=true;});
 until([&]{return entered.load();});
 // A real readback wait is not stale content and must not become a fatal
 // partial-batch refusal. In particular, the new job cannot publish yet.
 for(unsigned i=0;i<10000;++i)std::this_thread::yield();
 assert(!finished&&!bytes->downloads&&!next_wait->waits);
 old.waiter->release=true;reader.join();replacement.join();
 assert(next&&finished&&next.version!=old.ticket.version);
 assert(old.readback->downloads==1&&s.writes==1&&!bytes->downloads);
 s.Verify(0x38);prepared.Accept();next_wait->release=true;
 assert(s.coordinator.HandleCpuFault(A+2,false));s.Verify(0x72);
 assert(!s.coordinator.IsGpuVersionCurrent(old.ticket)&&s.coordinator.IsGpuVersionCurrent(next));
 s.Close();
}
''')

    def test_real_writer_wins_after_preflight_and_is_not_treated_as_a_read(self):
        fixture=residency.CpuReadResidency().fixture().replace(
            'if(!p&&m.hold_protect', 'if(p==3u&&m.hold_protect')
        self.execute(fixture+r'''
int main(){State s;auto old=s.Create(0x38);old.waiter->release=true;
 assert(s.coordinator.HandleCpuFault(A+1,false));s.Verify(0x38);
 auto next_wait=std::make_shared<Waiter>();auto prepared=Q::Prepare(next_wait);
 auto bytes=std::make_shared<InactiveReadback>();bytes->data.fill(0x72);
 auto source=QueuedSource::Create(prepared.Producer(),bytes,std::make_shared<int>(9));
 auto job=QueuedJob::Create(s.plan,s.canonical,source);assert(job);
 Coordinator::BatchRequest request{s.canonical->range,views,4096,job,true};
 assert(s.coordinator.CanPrepareQueuedBatch({&request,1}));
 s.model.hold_protect=true;
 std::thread writer([&]{assert(s.coordinator.HandleCpuFault(A+4,true));});
 until([&]{return s.model.entered_protect.load();});
 assert(old.ticket.gate->State()==Phase::CpuWriteRequested);
 assert(!s.coordinator.Prepare(s.canonical->range,views,4096,job));
 assert(!bytes->downloads&&!next_wait->waits&&s.writes==1);
 s.model.release_protect=true;writer.join();s.memory[4]=0x99;
 assert(!s.coordinator.IsGpuVersionCurrent(old.ticket)&&s.memory[4]==0x99);
 s.Close();assert(s.memory[4]==0x99&&s.writes==1);
}
''')

    def test_failed_old_retirement_cannot_become_a_new_input_or_completion(self):
        self.execute(residency.CpuReadResidency().fixture()+r'''
int main(){State s;auto old=s.Create(0x38);old.waiter->result=Q::Retirement::DeviceLost;
 auto next_wait=std::make_shared<Waiter>();auto prepared=Q::Prepare(next_wait);
 auto bytes=std::make_shared<InactiveReadback>();bytes->data.fill(0x72);
 auto source=QueuedSource::Create(prepared.Producer(),bytes,std::make_shared<int>(9));
 auto job=QueuedJob::Create(s.plan,s.canonical,source);assert(job);
 Coordinator::BatchRequest request{s.canonical->range,views,4096,job,true};
 assert(s.coordinator.CanPrepareQueuedBatch({&request,1}));
 bool observed=true;std::thread reader([&]{observed=s.coordinator.HandleCpuFault(A+1,false);});
 until([&]{return old.waiter->entered.load();});
 std::atomic<bool>entered{},finished{};Coordinator::Ticket next;
 std::thread replacement([&]{entered=true;next=s.coordinator.Prepare(s.canonical->range,views,4096,job);finished=true;});
 until([&]{return entered.load();});
 old.waiter->release=true;reader.join();replacement.join();
 assert(!observed&&!next&&finished&&!s.reads&&!s.writes&&!bytes->downloads);
 assert(!s.coordinator.StopAfterGuestQuiescence());
 assert(s.coordinator.AbandonAfterGuestQuiescence());
}
''')


if __name__=='__main__': unittest.main()

"""Real queued authority before a non-escaping, joined canonical host write."""
import unittest
from tests import test_ps5_cpu_read_residency_execution as residency


class CanonicalHostWrite(unittest.TestCase):
    execute=residency.CpuReadResidency.execute

    def fixture(self):
        return residency.CpuReadResidency().fixture()+r'''
struct Watch {
 Coordinator* outputs{};Coordinator::Ticket ticket{};unsigned calls{};bool ok=true;
 bool RelinquishVirtual(uint64_t address,size_t bytes)noexcept {
  assert(address==A&&bytes==4096);
  assert(ticket.gate->State()==Phase::Released);
  assert(!outputs->IsGpuVersionCurrent(ticket));++calls;return ok;
 }
};
'''

    def test_real_gpu_retirement_and_full_canonical_publication_precede_writer(self):
        self.execute(self.fixture()+r'''
int main(){State s;auto w=s.Create(0x38);Watch watch{&s.coordinator,w.ticket};
 std::atomic<bool>finished{};bool ok=false;
 std::thread writer([&]{ok=Gen5PrepareCanonicalHostWrite(s.coordinator,watch,A,4096);finished=true;});
 until([&]{return w.waiter->entered.load();});
 assert(!finished&&!watch.calls&&!s.reads&&!s.writes&&!w.readback->downloads);
 w.waiter->release=true;writer.join();
 assert(ok&&finished&&watch.calls==1&&s.writes==1&&w.readback->downloads==1);
 s.Verify(0x38);assert(!s.coordinator.IsGpuVersionCurrent(w.ticket));
 // The subsequent real host write must not be overwritten by old GPU bytes.
 s.memory[3]=0x91;assert(s.coordinator.ObserveAll());
 assert(s.memory[3]==0x91&&s.writes==1);s.Close();assert(s.memory[3]==0x91);
}
''')

    def test_already_readable_version_releases_without_second_download(self):
        self.execute(self.fixture()+r'''
int main(){State s;auto w=s.Create(0x42);w.waiter->release=true;
 assert(s.coordinator.HandleCpuFault(A+1,false));s.Compact(w.ticket);s.Verify(0x42);
 assert(w.ticket.gate->State()==Phase::CpuReadable);
 Watch watch{&s.coordinator,w.ticket};
 assert(Gen5PrepareCanonicalHostWrite(s.coordinator,watch,A,4096));
 assert(watch.calls==1&&w.readback->downloads==1&&s.reads==1&&s.writes==1);
 assert(!s.coordinator.IsGpuVersionCurrent(w.ticket));s.Close();
}
''')

    def test_failed_real_retirement_never_relinquishes_or_grants_write(self):
        self.execute(self.fixture()+r'''
int main(){State s;auto w=s.Create(0x55);w.waiter->result=Q::Retirement::DeviceLost;
 Watch watch{&s.coordinator,w.ticket};std::atomic<bool>finished{};bool ok=true;
 std::thread writer([&]{ok=Gen5PrepareCanonicalHostWrite(s.coordinator,watch,A,4096);finished=true;});
 until([&]{return w.waiter->entered.load();});assert(!finished&&!watch.calls);
 w.waiter->release=true;writer.join();
 assert(!ok&&finished&&!watch.calls&&!s.reads&&!s.writes&&!w.readback->downloads);
 assert(w.ticket.gate->State()==Phase::Failed);
 assert(!s.coordinator.StopAfterGuestQuiescence());assert(s.coordinator.AbandonAfterGuestQuiescence());
}
''')


if __name__=='__main__':unittest.main()

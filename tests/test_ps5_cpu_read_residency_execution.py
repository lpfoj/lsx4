"""Execute coherent read/write ownership, not a phone FPS acceptance test.

Real queued job, canonical padding, coordinator and real producer wait contract.
No state substitution, budget increase, Vulkan completion or fake image alias.
"""
import unittest
from tests import test_ps5_gpu_output_authority_execution as authority
from tests import test_ps5_queued_output_execution as queued


class CpuReadResidency(unittest.TestCase):
    execute = authority.GpuOutputAuthority.execute

    def fixture(self):
        return queued.QueuedOutput().fixture() + r'''
struct State {
 Model model; Coordinator coordinator;
 std::array<uint8_t,4096> memory; unsigned reads{},writes{};
 std::shared_ptr<Canonical> canonical=std::make_shared<Canonical>();
 std::shared_ptr<const Plan> plan=Plan::Create({0,17,16,4,4096,1088});
 State(){memory.fill(0xa7);canonical->memory=&memory;canonical->reads=&reads;canonical->writes=&writes;
  assert(coordinator.ConfigureCpuReadResidency(true));
  assert(coordinator.Start(&model,Model::Protect,1<<20));}
 struct Work {std::shared_ptr<Waiter> waiter;Q::Preparation prepare;
  std::shared_ptr<InactiveReadback> readback;std::shared_ptr<QueuedSource> source;
  std::shared_ptr<QueuedJob> job;Coordinator::Ticket ticket;};
 Work Create(uint8_t value,bool accept=true){Work w;
  w.waiter=std::make_shared<Waiter>();w.prepare=Q::Prepare(w.waiter);
  w.readback=std::make_shared<InactiveReadback>();w.readback->data.fill(value);
  w.source=QueuedSource::Create(w.prepare.Producer(),w.readback,std::make_shared<int>(7));
  w.job=QueuedJob::Create(plan,canonical,w.source);assert(w.job);
  w.ticket=coordinator.Prepare(canonical->range,views,4096,w.job);assert(w.ticket);
  if(accept)w.prepare.Accept();return w;
 }
 void Verify(uint8_t value){for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
  assert(memory[y*256+x]==(x<68?value:0xa7));}
 void Compact(Coordinator::Ticket t){
  until([&]{coordinator.ReclaimReleased();return coordinator.OwnedBytes()<4096;});
  assert(coordinator.IsGpuVersionCurrent(t)&&!coordinator.IsGpuOwned(t));
 }
 void Close(){assert(coordinator.StopAfterGuestQuiescence());assert(!coordinator.OwnedBytes());}
};
'''

    def test_real_queued_retirement_read_keeps_version_compacts_and_write_revokes(self):
        self.execute(self.fixture() + r'''
int main(){State s;auto w=s.Create(0x38);const auto before=s.coordinator.OwnedBytes();
 std::atomic<bool> completed{};
 std::thread reader([&]{assert(s.coordinator.HandleCpuFault(A+1,false));completed=true;});
 until([&]{return w.waiter->entered.load();});assert(!completed&&!s.reads&&!s.writes);
 assert(!w.readback->downloads&&w.waiter->waits==1);
 w.waiter->release=true;reader.join();s.Verify(0x38);
 assert(w.ticket.gate->State()==Phase::CpuReadable&&!s.coordinator.IsGpuOwned(w.ticket));
 assert(s.coordinator.IsGpuVersionCurrent(w.ticket)&&s.reads==1&&s.writes==1);
 assert(s.model.operations[s.model.count-1].rights==1&&s.model.operations[s.model.count-2].rights==1);
 for(unsigned n=0;n<100;++n)assert(s.coordinator.HandleCpuFault(B+3,false));
 assert(w.readback->downloads==1&&w.waiter->waits==1&&s.reads==1);
 s.Compact(w.ticket);assert(s.coordinator.OwnedBytes()<before);
 assert(!s.coordinator.HandleCpuFault(B+1,true)); // Original read-only alias.
 assert(s.coordinator.IsGpuVersionCurrent(w.ticket));
 assert(s.coordinator.HandleCpuFault(A+4,true));
 assert(!s.coordinator.IsGpuVersionCurrent(w.ticket));
 s.memory[4]=0x96;assert(s.coordinator.ObserveAll());s.Close();
 assert(w.readback->downloads==1); // Never republish stale GPU pixels over CPU.
}
''')

    def test_commit_waits_for_real_pending_read_without_releasing_writes(self):
        self.execute(self.fixture() + r'''
int main(){State s;auto w=s.Create(0x38);
 std::thread reader([&]{assert(s.coordinator.HandleCpuFault(A+1,false));});
 until([&]{return w.waiter->entered.load();});
 assert(!s.coordinator.IsGpuVersionCurrent(w.ticket));
 std::atomic<bool>entered{},completed{};bool current{};
 std::thread commit([&]{entered=true;current=s.coordinator.AwaitGpuVersionCurrent(w.ticket);completed=true;});
 until([&]{return entered.load();});for(unsigned i=0;i<1000;++i)std::this_thread::yield();
 assert(!completed&&!s.reads&&!s.writes&&!w.readback->downloads);
 w.waiter->release=true;reader.join();commit.join();
 assert(current&&completed&&s.coordinator.IsGpuVersionCurrent(w.ticket));
 assert(w.ticket.gate->State()==Phase::CpuReadable&&w.readback->downloads==1);
 s.Verify(0x38);assert(s.model.operations[s.model.count-1].rights==1);
 assert(s.coordinator.HandleCpuFault(A+4,true));s.memory[4]=0x91;
 assert(!s.coordinator.AwaitGpuVersionCurrent(w.ticket)&&s.memory[4]==0x91);
 s.Close();
}
''')

    def test_commit_wait_never_accepts_replaced_version_or_failed_retirement(self):
        self.execute(self.fixture() + r'''
int main(){
 {State s;auto first=s.Create(0x31);first.waiter->release=true;
  assert(s.coordinator.HandleCpuFault(A,false));s.Compact(first.ticket);
  auto next=s.Create(0x62);next.waiter->release=true;
  assert(!s.coordinator.AwaitGpuVersionCurrent(first.ticket));
  assert(s.coordinator.AwaitGpuVersionCurrent(next.ticket));s.Close();}
 {State s;auto work=s.Create(0x44,false);work.prepare.DeviceLost();
  assert(!s.coordinator.HandleCpuFault(A,false));
  assert(!s.coordinator.AwaitGpuVersionCurrent(work.ticket));
  assert(!s.coordinator.StopAfterGuestQuiescence());assert(s.coordinator.AbandonAfterGuestQuiescence());}
}
''')

    def test_actual_runtime_pending_read_is_not_a_fatal_stale_input(self):
        self.execute(queued.QueuedOutput().runtime_fixture() + r'''
int main(){Model model;assert(g_ps5_gpu_outputs.ConfigureCpuReadResidency(true));
 start(model);GpuGuestMemoryContext context;
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 auto waiter1=std::make_shared<Waiter>(),waiter2=std::make_shared<Waiter>();
 auto p1=Q::Prepare(waiter1),p2=Q::Prepare(waiter2);
 auto rb=std::make_shared<InactiveReadback>();rb->data.fill(0x39);
 Gen5QueuedOutputRequest first,next;std::array<uint8_t,4096> initial;
 assert(context.CapturePrivateProducer(&context,base,initial,first.producer));first.plan=next.plan=plan;
 first.source=QSource::Create(p1.Producer(),rb,std::make_shared<int>(1));
 next.source=QSource::Create(p2.Producer(),std::make_shared<InactiveReadback>(),std::make_shared<int>(2));
 Gen5ProtectedOutputTicket old_ticket,new_ticket;
 assert(context.CommitQueuedOutputs(&context,{&first,1},{&old_ticket,1})==Gen5DeferOutputResult::Protected);p1.Accept();
 assert(context.InheritPrivateProducer(&context,old_ticket,next.producer));
 std::thread reader([&]{assert(g_ps5_gpu_outputs.HandleCpuFault(base,false));});
 until([&]{return waiter1->entered.load();});
 std::atomic<bool>entered{},done{};Gen5DeferOutputResult result;
 std::thread commit([&]{entered=true;result=context.CommitQueuedOutputs(&context,{&next,1},{&new_ticket,1});done=true;});
 until([&]{return entered.load();});for(unsigned i=0;i<1000;++i)std::this_thread::yield();
 assert(!done&&!rb->downloads);waiter1->release=true;reader.join();commit.join();
 assert(result!=Gen5DeferOutputResult::Fatal&&rb->downloads==1);
 if(result==Gen5DeferOutputResult::Fallback){
  until([&]{result=context.CommitQueuedOutputs(&context,{&next,1},{&new_ticket,1});return result==Gen5DeferOutputResult::Protected;});}
 assert(new_ticket);p2.Accept();waiter2->release=true;
 assert(g_ps5_gpu_outputs.ObserveAll()&&g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_compact_exact_family_replacement_rearms_all_aliases_before_new_version(self):
        self.execute(self.fixture() + r'''
int main(){State s;auto first=s.Create(0x31);first.waiter->release=true;
 assert(s.coordinator.HandleCpuFault(A,false));s.Compact(first.ticket);
 auto next=s.Create(0x62);assert(!s.coordinator.IsGpuVersionCurrent(first.ticket));
 assert(s.coordinator.IsGpuOwned(next.ticket)&&s.coordinator.IsGpuVersionCurrent(next.ticket));
 assert(s.model.operations[s.model.count-1].rights==0&&s.model.operations[s.model.count-2].rights==0);
 assert(s.reads==1&&first.readback->downloads==1&&!next.readback->downloads);
 next.waiter->release=true;assert(s.coordinator.HandleCpuFault(B,false));s.Verify(0x62);
 assert(s.reads==2&&next.readback->downloads==1);s.Compact(next.ticket);
 assert(s.coordinator.ObserveVirtual(A,4096));assert(!s.coordinator.IsGpuVersionCurrent(next.ticket));
 assert(s.coordinator.RevokeReleasedVirtual(A,4096));s.Close();
}
''')

    def test_write_racing_readonly_rearm_waits_for_real_new_producer(self):
        self.execute(self.fixture() + r'''
int main(){State s;auto first=s.Create(0x31);first.waiter->release=true;
 assert(s.coordinator.HandleCpuFault(A,false));s.Compact(first.ticket);
 s.model.hold_protect=true;s.model.entered_protect=false;s.model.release_protect=false;
 std::atomic<bool> prepared{},written{};State::Work second;
 std::thread owner([&]{second=s.Create(0x53,false);prepared=true;});
 until([&]{return s.model.entered_protect.load();});
 std::thread cpu([&]{assert(s.coordinator.HandleCpuFault(A+3,true));written=true;});
 until([&]{return first.ticket.gate->State()==Phase::ReplacementRequested;});
 assert(!s.coordinator.IsGpuVersionCurrent(first.ticket)&&!written);
 s.model.release_protect=true;owner.join();assert(prepared&&!written);
 second.prepare.Accept();until([&]{return second.waiter->entered.load();});
 assert(!written&&second.waiter->waits==1);second.waiter->release=true;cpu.join();
 assert(written&&!s.coordinator.IsGpuVersionCurrent(second.ticket));s.Verify(0x53);s.Close();
}
''')

    def test_partial_readonly_rearm_failure_is_fatal_not_canonical_fallback(self):
        self.execute(self.fixture() + r'''
int main(){State s;auto first=s.Create(0x31);first.waiter->release=true;
 assert(s.coordinator.HandleCpuFault(A,false));s.Compact(first.ticket);
 auto waiter=std::make_shared<Waiter>();auto prep=Q::Prepare(waiter);
 auto rb=std::make_shared<InactiveReadback>();rb->data.fill(0x53);
 auto src=QueuedSource::Create(prep.Producer(),rb,std::make_shared<int>(7));
 auto job=QueuedJob::Create(s.plan,s.canonical,src);
 s.model.fail_at=s.model.count+2;
 assert(!s.coordinator.Prepare(s.canonical->range,views,4096,job));
 assert(s.coordinator.Failed()&&first.ticket.gate->State()==Phase::Failed);
 assert(!s.coordinator.IsGpuVersionCurrent(first.ticket)&&s.reads==1&&s.writes==1);
 prep.Reject();s.model.fail_at=0;
 assert(!s.coordinator.StopAfterGuestQuiescence());assert(s.coordinator.AbandonAfterGuestQuiescence());
}
''')

    def test_failed_native_producer_never_grants_readonly_version(self):
        self.execute(self.fixture() + r'''
int main(){State s;auto w=s.Create(0x38);w.waiter->result=Q::Retirement::DeviceLost;
 w.waiter->release=true;
 assert(!s.coordinator.HandleCpuFault(A,false));
 assert(!s.coordinator.IsGpuVersionCurrent(w.ticket)&&!s.reads&&!s.writes&&!w.readback->downloads);
 assert(!s.coordinator.StopAfterGuestQuiescence());assert(s.coordinator.AbandonAfterGuestQuiescence());
}
''')

    def test_configuration_is_restart_only_and_original_contract_stays_dirty_only(self):
        self.execute(authority.GpuOutputAuthority().coordinator_source() + r'''
int main(){Model m;Coordinator c;std::atomic<unsigned> n{};
 assert(c.Start(&m,Model::Protect,4096));assert(!c.ConfigureCpuReadResidency(true));
 auto t=c.Prepare(range,views,4096,job(n));assert(t&&c.IsGpuOwned(t));
 assert(c.HandleCpuFault(A,false));assert(!c.IsGpuOwned(t)&&!c.IsGpuVersionCurrent(t));
 assert(t.gate->State()==Phase::Released&&c.StopAfterGuestQuiescence());
 assert(c.ConfigureCpuReadResidency(true));assert(c.Start(&m,Model::Protect,4096));
 assert(!c.ConfigureCpuReadResidency(false));
 struct ReadJob:PublishJob {bool RetainsGpuVersionOnCpuRead()const noexcept override{return true;}};
 auto selected=std::make_shared<ReadJob>();selected->publications=&n;
 t=c.Prepare(range,views,4096,selected);
 assert(c.HandleCpuFault(A,false));assert(t.gate->State()==Phase::CpuReadable);
 assert(!c.IsGpuOwned(t)&&c.IsGpuVersionCurrent(t));assert(c.StopAfterGuestQuiescence());
}
''')

    def test_actual_atomic_runtime_inherits_after_read_but_rejects_write_before_commit(self):
        self.execute(queued.QueuedOutput().runtime_fixture() + r'''
int main(){Model model;assert(g_ps5_gpu_outputs.ConfigureCpuReadResidency(true));
 start(model);GpuGuestMemoryContext context;
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 auto w1=std::make_shared<Waiter>(),w2=std::make_shared<Waiter>(),w3=std::make_shared<Waiter>();
 auto p1=Q::Prepare(w1),p2=Q::Prepare(w2),p3=Q::Prepare(w3);w1->release=w2->release=true;
 auto rb1=std::make_shared<InactiveReadback>(),rb2=std::make_shared<InactiveReadback>();
 rb1->data.fill(0x39);rb2->data.fill(0x51);
 Gen5QueuedOutputRequest first,next,third;std::array<uint8_t,4096> initial;
 assert(context.CapturePrivateProducer(&context,base,initial,first.producer));
 first.plan=next.plan=third.plan=plan;
 first.source=QSource::Create(p1.Producer(),rb1,std::make_shared<int>(1));
 next.source=QSource::Create(p2.Producer(),rb2,std::make_shared<int>(2));
 third.source=QSource::Create(p3.Producer(),std::make_shared<InactiveReadback>(),std::make_shared<int>(3));
 Gen5ProtectedOutputTicket t1,t2,t3;
 assert(context.CommitQueuedOutputs(&context,{&first,1},{&t1,1})==Gen5DeferOutputResult::Protected);p1.Accept();
 assert(g_ps5_gpu_outputs.HandleCpuFault(base,false));
 assert(context.InheritPrivateProducer(&context,t1,next.producer));
 assert(!g_ps5_gpu_outputs.IsGpuOwned({static_cast<Gate*>(const_cast<void*>(t1.gate)),t1.version}));
 assert(context.CommitQueuedOutputs(&context,{&next,1},{&t2,1})==Gen5DeferOutputResult::Protected);p2.Accept();
 assert(t1.version!=t2.version&&rb1->downloads==1&&!rb2->downloads);
 assert(g_ps5_gpu_outputs.HandleCpuFault(base,false)&&rb2->downloads==1);
 for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
  assert(Gen5ProtectedCanonicalIo::bytes[y*256+x]==(x<68?0x51:0xa5));
 assert(context.InheritPrivateProducer(&context,t2,third.producer));
 assert(g_ps5_gpu_outputs.HandleCpuFault(base+4,true));Gen5ProtectedCanonicalIo::bytes[4]=0x91;
 const auto before=model.count;
 assert(context.CommitQueuedOutputs(&context,{&third,1},{&t3,1})==Gen5DeferOutputResult::Fatal);
 assert(!t3&&model.count==before&&Gen5ProtectedCanonicalIo::bytes[4]==0x91);
 Gen5PrivateOutputMappings::ProducerReceipt refused;
 assert(!context.InheritPrivateProducer(&context,t2,refused));
 p3.Reject();assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')


if __name__ == '__main__':
    unittest.main()

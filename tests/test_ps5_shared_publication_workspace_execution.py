"""Actual queued publication with one preallocated, fixed-budget workspace."""
import unittest
from tests import test_ps5_cpu_read_residency_execution as residency
from tests import test_ps5_queued_output_execution as queued


class SharedPublicationWorkspace(unittest.TestCase):
    execute=residency.CpuReadResidency.execute

    def fixture(self):
        cpp=residency.CpuReadResidency().fixture()
        cpp=cpp.replace('\nstruct State {',
            '\nusing Lsx4::Ps5Desktop::Gen5CanonicalPublicationWorkspace;\nstruct State {',1)
        cpp=cpp.replace(' State(){memory.fill',
            ' std::shared_ptr<Gen5CanonicalPublicationWorkspace> workspace=Gen5CanonicalPublicationWorkspace::Create(4096);\n State(){memory.fill')
        cpp=cpp.replace('Start(&model,Model::Protect,1<<20)',
            'Start(&model,Model::Protect,(1<<20)-workspace->OwnedBytes())')
        cpp=cpp.replace('QueuedJob::Create(plan,canonical,w.source)',
            'QueuedJob::Create(plan,canonical,w.source,nullptr,workspace)')
        return cpp

    def test_shared_retired_publications_use_fresh_padding_and_exact_charges(self):
        self.execute(self.fixture()+r'''
int main(){State s;auto first=s.Create(0x38);first.waiter->release=true;
 auto normal=QueuedJob::EstimateOwnedBytes(*s.plan,*first.source);
 auto shared=QueuedJob::EstimateOwnedBytes(*s.plan,*first.source,s.workspace);
 assert(normal==shared+4096&&first.job->OwnedBytes()==shared);
 assert(s.coordinator.OwnedBytes()+s.workspace->OwnedBytes()<=(1<<20));
 assert(s.coordinator.HandleCpuFault(A+1,false));s.Verify(0x38);
 assert(s.coordinator.HandleCpuFault(A+1,true));s.memory[99]=0x69;
 auto second=s.Create(0x72);second.waiter->release=true;
 assert(s.coordinator.HandleCpuFault(A+2,false));
 assert(s.memory[99]==0x69&&s.memory[3]==0x72&&s.reads==2&&s.writes==2);
 assert(first.readback->downloads==1&&second.readback->downloads==1);
 assert(s.coordinator.OwnedBytes()+s.workspace->OwnedBytes()<=(1<<20));s.Close();
}
''')

    def test_shared_workspace_never_substitutes_real_retirement(self):
        self.execute(self.fixture()+r'''
int main(){State s;auto w=s.Create(0x44);std::atomic<bool>done{};
 std::thread reader([&]{assert(s.coordinator.HandleCpuFault(A+1,false));done=true;});
 until([&]{return w.waiter->entered.load();});
 assert(!done&&!s.reads&&!s.writes&&!w.readback->downloads);
 w.waiter->release=true;reader.join();s.Verify(0x44);s.Close();
}
''')

    def test_failed_read_poison_cannot_publish_previous_workspace_contents(self):
        cpp=self.fixture().replace(
            '++*reads;std::copy(memory->begin(),memory->end(),v.begin());return true;',
            '++*reads;std::copy_n(memory->begin(),16,v.begin());return false;')
        self.execute(cpp+r'''
int main(){State s;assert(s.workspace->WithScratch(4096,[](auto out)noexcept{
 std::fill(out.begin(),out.end(),0x19);return true;}));
 auto w=s.Create(0x44);w.waiter->release=true;
 assert(!s.coordinator.HandleCpuFault(A+1,false));assert(s.reads==1&&!s.writes);
 for(auto b:s.memory)assert(b==0xa7);
 assert(w.ticket.gate->State()==Phase::Failed);
 assert(!s.coordinator.StopAfterGuestQuiescence());assert(s.coordinator.AbandonAfterGuestQuiescence());
}
''')

    def test_concurrent_workspace_borrow_is_exclusive_through_consumer_return(self):
        self.execute(self.fixture()+r'''
int main(){auto space=Gen5CanonicalPublicationWorkspace::Create(32768);assert(space);
 std::atomic<bool>entered{},release{},second_started{},second_entered{};
 std::thread first([&]{assert(space->WithScratch(32768,[&](auto out)noexcept{
  std::fill(out.begin(),out.end(),0x37);entered=true;
  until([&]{return release.load();});for(auto b:out)assert(b==0x37);return true;}));});
 until([&]{return entered.load();});
 std::thread second([&]{second_started=true;assert(space->WithScratch(32768,[&](auto out)noexcept{
  second_entered=true;for(auto b:out)assert(b==0x37);
  std::fill(out.begin(),out.end(),0x64);return true;}));});
 until([&]{return second_started.load();});
 for(unsigned n=0;n<10000;++n)std::this_thread::yield();assert(!second_entered);
 release=true;first.join();second.join();assert(second_entered);
 assert(space->WithScratch(32768,[](auto out)noexcept{
  for(auto b:out)assert(b==0x64);return true;}));
}
''')

    def test_invalid_or_undersized_preallocation_refuses_before_any_gate(self):
        self.execute(self.fixture()+r'''
int main(){assert(!Gen5CanonicalPublicationWorkspace::Create(0));
 assert(!Gen5CanonicalPublicationWorkspace::Create(Gen5CanonicalPublicationWorkspace::MaxBytes+1));
 State s;auto waiter=std::make_shared<Waiter>();auto prep=Q::Prepare(waiter);
 auto rb=std::make_shared<InactiveReadback>();auto source=QueuedSource::Create(prep.Producer(),rb,std::make_shared<int>(1));
 auto small=Gen5CanonicalPublicationWorkspace::Create(4095);assert(small);
 assert(!QueuedJob::EstimateOwnedBytes(*s.plan,*source,small));
 assert(!QueuedJob::Create(s.plan,s.canonical,source,nullptr,small));
 assert(!s.model.count&&!s.reads&&!s.writes&&!rb->downloads);
 assert(!small->WithScratch(4096,[](auto)noexcept{assert(false);return true;}));
 prep.Reject();s.Close();
}
''')

    def test_actual_runtime_commit_uses_shared_job_and_original_budget_minus_fixed_charge(self):
        cpp=queued.QueuedOutput().runtime_fixture().replace(
            'Start(&model,protect,1<<20)',
            'Start(&model,protect,(1<<20)-g_ps5_queued_publication_workspace->OwnedBytes())')
        self.execute(cpp+r'''
int main(){Model model;g_ps5_queued_publication_workspace=Gen5CanonicalPublicationWorkspace::Create(4096);
 assert(g_ps5_queued_publication_workspace);start(model);GpuGuestMemoryContext context;
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 auto waiter=std::make_shared<Waiter>();auto prep=Q::Prepare(waiter);
 auto rb=std::make_shared<InactiveReadback>();rb->data.fill(0x51);
 Gen5QueuedOutputRequest request;std::array<uint8_t,4096>initial;
 assert(context.CapturePrivateProducer(&context,base,initial,request.producer));request.plan=plan;
 request.source=QSource::Create(prep.Producer(),rb,std::make_shared<int>(1));
 Gen5ProtectedOutputTicket ticket;
 assert(context.CommitQueuedOutputs(&context,{&request,1},{&ticket,1})==Gen5DeferOutputResult::Protected);
 assert(g_ps5_gpu_outputs.OwnedBytes()+g_ps5_queued_publication_workspace->OwnedBytes()<=(1<<20));
 prep.Accept();waiter->release=true;assert(g_ps5_gpu_outputs.ObserveVirtual(base,4096));
 for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
  assert(Gen5ProtectedCanonicalIo::bytes[y*256+x]==(x<68?0x51:0xa5));
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')


if __name__=='__main__':unittest.main()

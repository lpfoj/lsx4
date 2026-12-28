"""Separate immutable delayed-fault history from live GPU job/data credits.

Actual production coordinator/authority, with only the existing explicit host
mailbox/protection and publication seams. No device run or FPS claim.
"""
import unittest
from pathlib import Path
from tests import test_ps5_gpu_output_authority_execution as authority
from tests import test_ps5_queued_output_execution as queued


class OutputTopologyHistory(unittest.TestCase):
    execute = authority.GpuOutputAuthority.execute

    def fixture(self):
        return authority.GpuOutputAuthority().coordinator_source() + r'''
struct Shape {
 Gate::Range range;
 std::array<Gate::View,1> views;
 explicit Shape(unsigned i):range{0x100000+uint64_t(i)*0x10000,4096,0,1000+i},
  views{{{range.address,4096,0,range.physical_owner,3,false}}}{}
};
struct ReadJob:PublishJob {
 bool RetainsGpuVersionOnCpuRead()const noexcept override{return true;}
 // Fixture-only complete-output family. Original Gate still checks ALL exact
 // topology/range/busy/phase rules; real queued-job coverage is tested below it.
 bool FullySupersedesQueued(const Coordinator::Job& old)const noexcept override{
  return dynamic_cast<const ReadJob*>(&old)!=nullptr;
 }
};
auto read_job(std::atomic<unsigned>& publications){auto p=std::make_shared<ReadJob>();p->publications=&publications;return p;}
'''

    def test_cold_canonical_release_makes_room_without_gpu_publication_or_evicting_proposed_inputs(self):
        self.execute(self.fixture() + r'''
int main(){Model model;Coordinator c;std::atomic<unsigned> publications{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16));
 assert(c.Start(&model,Model::Protect,1<<20));
 std::array<Coordinator::Ticket,4> old;
 for(unsigned i=0;i<4;++i){Shape s(i);old[i]=c.Prepare(s.range,s.views,4096,read_job(publications));assert(old[i]);
  assert(c.HandleCpuFault(s.range.address+7,false));assert(c.IsGpuVersionCurrent(old[i]));}
 Shape input(0),fresh(4);auto replacement=read_job(publications),work=read_job(publications);
 std::array<Coordinator::BatchRequest,2> batch{{{input.range,input.views,4096,replacement},
  {fresh.range,fresh.views,4096,work}}};
 assert(c.CanPrepareQueuedBatch(batch));
 assert(publications==4&&c.TopologyStats().cold_read_releases==1); // ZERO extra GPU/canonical publications.
 assert(c.IsGpuVersionCurrent(old[0])&&!c.IsGpuVersionCurrent(old[1]));
 assert(c.IsGpuVersionCurrent(old[2])&&c.IsGpuVersionCurrent(old[3]));
 assert(old[1].gate->State()==Phase::Released&&c.HandleCpuFault(Shape(1).range.address+3,true));
 auto newest=c.Prepare(fresh.range,fresh.views,4096,work);assert(newest&&c.IsGpuVersionCurrent(newest));
 assert(c.HandleCpuFault(fresh.range.address+9,false)&&publications==5);
 assert(c.ObserveAll()&&c.StopAfterGuestQuiescence());
}
''')

    def test_history_pressure_never_publishes_dirty_gpu_jobs_or_masks_failed_alias_restore(self):
        self.execute(self.fixture() + r'''
int main(){for(bool fail_restore:{false,true}){Model model;Coordinator c;std::atomic<unsigned> publications{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16));
 assert(c.Start(&model,Model::Protect,1<<20));
 std::array<Coordinator::Ticket,4> old;
 for(unsigned i=0;i<4;++i){Shape s(i);old[i]=c.Prepare(s.range,s.views,4096,read_job(publications));assert(old[i]);
  if(fail_restore)assert(c.HandleCpuFault(s.range.address+7,false));}
 Shape next(4);auto work=read_job(publications);
 std::array<Coordinator::BatchRequest,1> batch{{{next.range,next.views,4096,work}}};
 const auto before=model.count;
 if(fail_restore)model.fail_restore=true;
 assert(!c.CanPrepareQueuedBatch(batch));
 if(!fail_restore){assert(!publications&&model.count==before&&!c.Failed());
  assert(!old[0].gate->ReleaseCanonicalReadVersionAndWait()); // Dirty route explicitly forbidden.
  for(auto& t:old)assert(c.IsGpuVersionCurrent(t));
  assert(c.ObserveAll()&&c.StopAfterGuestQuiescence());
 }else{assert(c.Failed()&&publications==4);model.fail_restore=false;
  assert(!c.StopAfterGuestQuiescence()&&c.AbandonAfterGuestQuiescence());}
}}
''')

    def test_release_transport_failure_poison_is_not_a_recoverable_slot_refusal(self):
        cpp=self.fixture().replace('struct Mailbox {','bool fail_release_wait{};\nstruct Mailbox {',1)
        old='static bool Wait(void*,const std::atomic<Phase>*p,Phase old)noexcept{\n  if(p->load()==old)std::this_thread::yield();return true;}'
        self.assertEqual(cpp.count(old),1)
        cpp=cpp.replace(old,old.replace('  if(p->load()',
            '  if(fail_release_wait&&old==Phase::CpuWriteRequested)return false;\n  if(p->load()'),1)
        self.execute(cpp+r'''
int main(){Model model;Coordinator c;std::atomic<unsigned> publications{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16));
 assert(c.Start(&model,Model::Protect,1<<20));
 for(unsigned i=0;i<4;++i){Shape s(i);assert(c.Prepare(s.range,s.views,4096,read_job(publications)));
  assert(c.HandleCpuFault(s.range.address+7,false));}
 Shape next(4);auto work=read_job(publications);
 std::array<Coordinator::BatchRequest,1>batch{{{next.range,next.views,4096,work}}};
 fail_release_wait=true;assert(!c.CanPrepareQueuedBatch(batch));
 assert(c.Failed()&&publications==4); // No ordinary CPU fallback after a failed wait/notification.
 fail_release_wait=false;assert(!c.StopAfterGuestQuiescence()&&c.AbandonAfterGuestQuiescence());
}
''')

    def test_actual_runtime_cold_release_restore_failure_is_fatal_before_new_native_acceptance(self):
        cpp = queued.QueuedOutput().runtime_fixture().replace(
            'alignas(4096) std::array<uint8_t,16384>guest;',
            'alignas(4096) std::array<uint8_t,32768>guest;')
        self.execute(cpp + r'''
int main(){Model model;
 assert(g_ps5_gpu_outputs.ConfigureCpuReadResidency(true));
 assert(g_ps5_gpu_outputs.ConfigureTopologyHistory(16));start(model);
 g_runtime.mappings.value.bytes=guest.size();Gen5ProtectedCanonicalIo::bytes.assign(guest.size(),0xa5);
 GpuGuestMemoryContext context;auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});assert(plan);
 for(unsigned i=0;i<4;++i){auto waiter=std::make_shared<Waiter>();waiter->release=true;auto p=Q::Prepare(waiter);
  auto rb=std::make_shared<InactiveReadback>();rb->data.fill(uint8_t(0x30+i));
  Gen5QueuedOutputRequest r;r.plan=plan;r.source=QSource::Create(p.Producer(),rb,std::make_shared<int>(1));
  std::array<uint8_t,4096> initial;
  assert(context.CapturePrivateProducer(&context,base+i*4096,initial,r.producer));
  Gen5ProtectedOutputTicket ticket;
  assert(context.CommitQueuedOutputs(&context,{&r,1},{&ticket,1})==Gen5DeferOutputResult::Protected);p.Accept();
  assert(g_ps5_gpu_outputs.HandleCpuFault(base+i*4096,false)&&rb->downloads==1);
 }
 auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);auto rb=std::make_shared<InactiveReadback>();
 Gen5QueuedOutputRequest r;r.plan=plan;r.source=QSource::Create(p.Producer(),rb,std::make_shared<int>(5));
 std::array<uint8_t,4096>initial;assert(context.CapturePrivateProducer(&context,base+4*4096,initial,r.producer));
 model.fail_restore=true;Gen5ProtectedOutputTicket ticket;
 assert(context.CommitQueuedOutputs(&context,{&r,1},{&ticket,1})==Gen5DeferOutputResult::Fatal);
 assert(!ticket&&!rb->downloads&&g_ps5_gpu_outputs.Failed());
 p.Reject();model.fail_restore=false;
 assert(!g_ps5_gpu_outputs.StopAfterGuestQuiescence()&&g_ps5_gpu_outputs.AbandonAfterGuestQuiescence());
}
''')

    def test_runtime_selection_uses_same_strict_resident_switch_and_never_other_titles(self):
        runtime = (Path(__file__).resolve().parents[1] / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        begin = runtime.index('            const bool cpu_read_residency = g_ps5_marker_title')
        end = runtime.index('            if (g_ps5_output_io', begin)
        self.execute(r'''
#include <cassert>
#include <string>
std::string g_ps5_marker_title;
bool queued{},read_residency{},buffers{};
namespace Lsx4::Ps5Desktop {
bool Ps5TitleScopedDiagnosticEnabled(const char* name){
 const std::string marker{name};
 if(marker=="diag-ps5-queued-output-flow-scoped")return queued;
 if(marker=="diag-ps5-cpu-read-residency-scoped")return read_residency;
 if(marker=="diag-ps5-exact-inherited-handoff-scoped")return false;
 assert(marker=="diag-ps5-resident-buffer-flow-scoped");return buffers;
}}
bool selection(){
''' + runtime[begin:end] + r'''
 return topology_history;
}
int main(){for(unsigned mode=0;mode<8;++mode)for(bool target:{false,true}){
 queued=bool(mode&1);read_residency=bool(mode&2);buffers=bool(mode&4);
 g_ps5_marker_title=target?"PPSA28997":"PPSA03061";
 assert(selection()==(target&&mode==7));
}}
''')

    def test_actual_256_live_job_instantiation_crosses_a_270_address_scene_boundary_without_extra_gpu_jobs(self):
        cpp=self.fixture().replace('Gen5GpuOutputCoordinator<Mailbox,4>',
                                   'Gen5GpuOutputCoordinator<Mailbox,256>')
        cpp=cpp.replace('std::array<Operation,512> operations','std::array<Operation,4096> operations')
        self.execute(cpp+r'''
int main(){for(bool history:{false,true}){Model model;Coordinator c;std::atomic<unsigned> publications{};
 if(history)assert(c.ConfigureTopologyHistory(512));
 assert(c.Start(&model,Model::Protect,16<<20));
 for(unsigned i=0;i<270;++i){Shape s(i);auto work=job(publications);
  std::array<Coordinator::BatchRequest,1>batch{{{s.range,s.views,4096,work}}};
  if(!history&&i==256){assert(!c.CanPrepareQueuedBatch(batch)&&!c.OwnedBytes());break;}
  assert(c.CanPrepareQueuedBatch(batch));auto t=c.Prepare(s.range,s.views,4096,work);assert(t);
  assert(c.ObserveVirtual(s.range.address,4096));c.ReclaimReleased();
 }
 auto stats=c.TopologyStats();assert(stats.live_job_limit==256&&!stats.live_jobs);
 assert(stats.used==(history?270:256)&&publications==stats.used);
 assert(c.StopAfterGuestQuiescence());
}}
''')

    def test_real_old_four_tombstone_lock_in_and_opt_in_new_scene_without_overwriting_it(self):
        self.execute(self.fixture() + r'''
int main(){for(bool history:{false,true}){
 Model model;Coordinator c;std::atomic<unsigned> publications{};
 if(history)assert(c.ConfigureTopologyHistory(16));
 const auto configured=c.TopologyStats();
 assert(configured.capacity==(history?16:4)&&configured.live_job_limit==4&&!configured.used);
 assert(c.Start(&model,Model::Protect,1<<20));
 std::array<Coordinator::Ticket,8> tickets;
 unsigned accepted{};
 for(unsigned i=0;i<8;++i){Shape shape(i);auto work=job(publications);
  std::array<Coordinator::BatchRequest,1> batch{{{shape.range,shape.views,4096,work}}};
  const auto before=model.count;
  if(!history&&i==4){
   // Reproduced old source failure with NO remaining GPU data or busy job.
   assert(!c.CanPrepareQueuedBatch(batch)&&!c.Prepare(shape.range,shape.views,4096,work));
   assert(model.count==before&&c.OwnedBytes()==0&&c.TopologyStats().used==4);break;
  }
  assert(c.CanPrepareQueuedBatch(batch));
  tickets[i]=c.Prepare(shape.range,shape.views,4096,work);assert(tickets[i]);++accepted;
  assert(c.ObserveVirtual(shape.range.address,4096));c.ReclaimReleased();
  assert(!c.IsGpuVersionCurrent(tickets[i]));
  for(unsigned old=0;old<=i;++old){Shape earlier(old);
   assert(tickets[old].gate->PhysicalRange()==earlier.range);
   assert(c.HandleCpuFault(earlier.range.address+7,true)); // Delayed PRE-restore fault.
  }
 }
 assert(accepted==(history?8:4)&&publications==accepted);
 assert(c.TopologyStats().live_jobs==0&&c.OwnedBytes()==configured.metadata_bytes);
 assert(c.StopAfterGuestQuiescence());
 assert(c.TopologyStats().used==0); // Only real quiescence resets alias records.
}}
''')

    def test_history_never_buys_extra_live_jobs_or_exceeds_original_total_memory_budget(self):
        self.execute(self.fixture() + r'''
int main(){Model model;Coordinator c;std::atomic<unsigned> publications{};
 assert(c.ConfigureTopologyHistory(16));const auto metadata=c.TopologyStats().metadata_bytes;
 assert(metadata&&!c.Start(&model,Model::Protect,metadata));
 assert(c.Start(&model,Model::Protect,metadata+8192));
 assert(!c.ConfigureTopologyHistory(32));
 std::array<Coordinator::Ticket,4> tickets;
 for(unsigned i=0;i<4;++i){Shape shape(i);tickets[i]=c.Prepare(shape.range,shape.views,4096,job(publications));assert(tickets[i]);}
 assert(c.TopologyStats().live_jobs==4&&c.OwnedBytes()==metadata+4096);
 Shape fifth(4);auto work=job(publications);
 std::array<Coordinator::BatchRequest,1> batch{{{fifth.range,fifth.views,4096,work}}};
 const auto before=model.count;
 assert(!c.CanPrepareQueuedBatch(batch)&&!c.Prepare(fifth.range,fifth.views,4096,work));
 assert(model.count==before&&!publications); // No gate, wait, dropped job or hidden eviction.
 Shape first(0);assert(c.ObserveVirtual(first.range.address,4096));c.ReclaimReleased();
 assert(c.CanPrepareQueuedBatch(batch));assert(c.Prepare(fifth.range,fifth.views,4096,work));
 auto huge=job(publications);huge->bytes=8193;
 assert(!c.Prepare(Shape(5).range,Shape(5).views,4096,huge));
 assert(c.ObserveAll()&&c.StopAfterGuestQuiescence());
 assert(c.OwnedBytes()==metadata&&c.TopologyStats().live_jobs==0);
 assert(c.ConfigureTopologyHistory(4)&&c.OwnedBytes()==0);
}
''')

    def test_whole_batch_refuses_before_first_gate_at_live_or_immutable_history_capacity(self):
        self.execute(self.fixture() + r'''
int main(){Model model;Coordinator c;std::atomic<unsigned> publications{};
 assert(c.ConfigureTopologyHistory(8)&&c.Start(&model,Model::Protect,1<<20));
 std::array<Shape,5> shapes{Shape(0),Shape(1),Shape(2),Shape(3),Shape(4)};
 std::array<Coordinator::BatchRequest,5> large;
 for(unsigned i=0;i<5;++i)large[i]={shapes[i].range,shapes[i].views,4096,job(publications)};
 assert(!c.CanPrepareQueuedBatch(large)&&!model.count); // Live bound is still4, not8.
 for(unsigned i=0;i<8;++i){Shape shape(i);auto t=c.Prepare(shape.range,shape.views,4096,job(publications));
  assert(t&&c.ObserveVirtual(shape.range.address,4096));c.ReclaimReleased();}
 Shape new_scene(8);auto work=job(publications);
 std::array<Coordinator::BatchRequest,1> batch{{{new_scene.range,new_scene.views,4096,work}}};
 const auto before=model.count;
 assert(c.TopologyStats().used==8&&!c.CanPrepareQueuedBatch(batch));
 assert(!c.Prepare(new_scene.range,new_scene.views,4096,work)&&model.count==before);
 // Existing exact topology remains reusable even with its entire history full.
 Shape first(0);auto old=first.range;
 auto exact=c.Prepare(first.range,first.views,4096,job(publications));assert(exact);
 assert(exact.gate->PhysicalRange()==old&&c.ObserveAll()&&c.StopAfterGuestQuiescence());
}
''')

    def test_revoked_tombstones_stay_revoked_and_original_alias_host_exposure_refusals_remain(self):
        self.execute(self.fixture() + r'''
int main(){Model model;Coordinator c;std::atomic<unsigned> publications{};
 assert(c.ConfigureTopologyHistory(16)&&c.Start(&model,Model::Protect,1<<20));
 Shape first(0);auto old=c.Prepare(first.range,first.views,4096,job(publications));assert(old);
 assert(c.ObserveVirtual(first.range.address,4096)&&c.RevokeReleasedVirtual(first.range.address,4096));
 c.ReclaimReleased();assert(old.gate->State()==Phase::Revoked&&!c.HandleCpuFault(first.range.address+8,false));
 Shape exposed(1);exposed.views[0].host_exposed=true;
 assert(!c.Prepare(exposed.range,exposed.views,4096,job(publications)));
 Shape executable(2);executable.views[0].protection=7;
 assert(!c.Prepare(executable.range,executable.views,4096,job(publications)));
 Shape fresh(3);auto current=c.Prepare(fresh.range,fresh.views,4096,job(publications));assert(current);
 assert(old.gate->State()==Phase::Revoked&&!c.IsGpuVersionCurrent(old));
 assert(c.HandleCpuFault(fresh.range.address+5,true)&&publications==2);
 assert(c.ObserveAll()&&c.StopAfterGuestQuiescence());
}
''')


if __name__ == '__main__':
    unittest.main()

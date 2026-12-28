"""Exact runtime dependencies for a distinct canonical topology handoff.

Production coordinator, first-owner receipts, queued jobs and runtime commit run
with the existing explicit host protection/native/canonical-I/O seams. No phone,
real Vulkan-device execution, GPU performance or gameplay acceptance is implied.
"""
from pathlib import Path
import unittest
from tests import test_ps5_canonical_topology_handoff_execution as canonical
from tests import test_ps5_output_topology_history_execution as history


ROOT = Path(__file__).resolve().parents[1]


class ExactInheritedHandoff(unittest.TestCase):
    execute = history.OutputTopologyHistory.execute

    def fixture(self):
        return history.OutputTopologyHistory().fixture() + r'''
struct OtherJob:ReadJob {
 bool FullySupersedesQueued(const Coordinator::Job&)const noexcept override{return false;}
};
void witness(Coordinator::BatchRequest& r,Coordinator::Ticket t,const void* identity){
 r.inherits_gpu_input=true;r.mapping_owner=7;r.mapping_identity=identity;
 r.inherited={t,r.range,7,identity};
}
'''

    def test_mixed_disjoint_batch_is_default_off_and_selected_release_preserves_real_gpu_input(self):
        self.execute(self.fixture() + r'''
int main(){for(bool enabled:{false,true}){Model m;Coordinator c;std::atomic<unsigned> pubs{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16));
 assert(c.ConfigureExactInheritedCanonicalHandoff(enabled)&&c.Start(&m,Model::Protect,1<<20));
 assert(!c.ConfigureExactInheritedCanonicalHandoff(!enabled));
 Shape a(0),b(1);auto old=c.Prepare(a.range,a.views,4096,read_job(pubs));assert(old);
 auto input=c.Prepare(b.range,b.views,4096,read_job(pubs));assert(input);
 assert(c.HandleCpuFault(a.range.address+3,false)&&pubs==1);
 auto different=std::make_shared<OtherJob>();different->publications=&pubs;
 std::array<Coordinator::BatchRequest,2> batch{{{a.range,a.views,4096,different},
  {b.range,b.views,4096,read_job(pubs)}}};
 witness(batch[1],input,&b);const auto before=m.count;
 assert(c.CanPrepareQueuedBatch(batch)==enabled);
 if(!enabled){assert(m.count==before&&c.IsGpuVersionCurrent(old));}
 else{
  assert(!c.IsGpuVersionCurrent(old)&&c.IsGpuVersionCurrent(input)&&pubs==1);
  assert(c.ExactInheritedCanonicalHandoffs()==1);
  for(auto& r:batch)assert(c.Prepare(r.range,r.inventory,r.page,r.job));
 }
 assert(c.ObserveAll()&&c.StopAfterGuestQuiescence());
 assert(c.ConfigureExactInheritedCanonicalHandoff(false));
}}
''')

    def test_missing_partial_stale_or_wrong_mapping_witness_never_releases_canonical_owner(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned bad=0;bad<11;++bad){Model m;Coordinator c;std::atomic<unsigned> pubs{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16));
 assert(c.ConfigureExactInheritedCanonicalHandoff(true)&&c.Start(&m,Model::Protect,1<<20));
 Shape a(0),b(1);auto old=c.Prepare(a.range,a.views,4096,read_job(pubs));assert(old);
 auto input=c.Prepare(b.range,b.views,4096,read_job(pubs));assert(input);
 assert(c.HandleCpuFault(a.range.address+3,false));
 auto different=std::make_shared<OtherJob>();different->publications=&pubs;
 std::array<Coordinator::BatchRequest,2> batch{{{a.range,a.views,4096,different},
  {b.range,b.views,4096,read_job(pubs)}}};
 witness(batch[1],input,&b);auto& w=batch[1].inherited;
 if(bad==0)w={};
 if(bad==1)++w.ticket.version;
 if(bad==2)w.range.bytes/=2;
 if(bad==3)++w.range.physical_owner;
 if(bad==4)w.mapping_owner++;
 if(bad==5)w.mapping_identity=&a;
 if(bad==6)batch[1].mapping_owner=0;
 if(bad==7)batch[1].mapping_identity=nullptr;
 if(bad==8)w.ticket.gate=old.gate;
 if(bad==9){assert(c.HandleCpuFault(b.range.address+3,true));}
 if(bad==10){assert(c.ObserveVirtual(b.range.address,b.range.bytes));
  assert(c.RevokeReleasedVirtual(b.range.address,b.range.bytes));}
 const auto before=m.count,downloads=pubs.load();
 assert(!c.CanPrepareQueuedBatch(batch)&&m.count==before&&pubs==downloads);
 assert(c.IsGpuVersionCurrent(old)&&!c.ExactInheritedCanonicalHandoffs());
 assert(c.ObserveAll()&&c.StopAfterGuestQuiescence());
}}
''')

    def test_same_input_dependency_and_physical_or_virtual_alias_stay_refused(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned alias=0;alias<3;++alias){Model m;Coordinator c;std::atomic<unsigned> pubs{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16));
 assert(c.ConfigureExactInheritedCanonicalHandoff(true)&&c.Start(&m,Model::Protect,1<<20));
 Shape a(0),b(1);
 if(alias==1){b.range.physical_owner=a.range.physical_owner;b.views[0].physical_owner=a.range.physical_owner;}
 if(alias==2){b.range.address=a.range.address;b.views[0].address=a.range.address;}
 auto old=c.Prepare(a.range,a.views,4096,read_job(pubs));assert(old);
 assert(c.HandleCpuFault(a.range.address+3,false));
 auto different=std::make_shared<OtherJob>();different->publications=&pubs;
 std::array<Coordinator::BatchRequest,2>batch{{{a.range,a.views,4096,different},
  {b.range,b.views,4096,read_job(pubs)}}};
 // Self-input is a REAL exact ticket, never permission to release its gate.
 if(alias==0){batch[0].inherits_gpu_input=true;witness(batch[0],old,&a);}
 else{
  // Conflicting physical/VA inventories must refuse before any gate changes.
  // Do not forge a second authority for bytes already protected by the first.
  witness(batch[1],old,&b);
 }
 const auto before=m.count;assert(!c.CanPrepareQueuedBatch(batch));
 assert(m.count==before&&pubs==1&&c.IsGpuVersionCurrent(old)&&!c.ExactInheritedCanonicalHandoffs());
 assert(c.ObserveAll()&&c.StopAfterGuestQuiescence());
}}
''')

    def test_actual_live_dependency_virtual_alias_is_not_released_as_unrelated(self):
        self.execute(self.fixture() + r'''
int main(){Model m;Coordinator c;std::atomic<unsigned>pubs{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16));
 assert(c.ConfigureExactInheritedCanonicalHandoff(true)&&c.Start(&m,Model::Protect,1<<20));
 Shape a(0),b(1);auto old=c.Prepare(a.range,a.views,4096,read_job(pubs));assert(old);
 assert(c.HandleCpuFault(a.range.address+3,false));
 // Explicit invalid cross-inventory seam: the exact input authority has a
 // sibling VA alias intersecting A even though its physical owner differs.
 // Production private inventory cannot create this; coordinator still refuses.
 std::array<Gate::View,2> bv{{b.views[0],{a.range.address,4096,0,b.range.physical_owner,3,false}}};
 auto input=c.Prepare(b.range,bv,4096,read_job(pubs));assert(input);
 auto different=std::make_shared<OtherJob>();different->publications=&pubs;
 std::array<Coordinator::BatchRequest,2>batch{{{a.range,a.views,4096,different},
  {b.range,bv,4096,read_job(pubs)}}};witness(batch[1],input,&b);
 const auto before=m.count;assert(!c.CanPrepareQueuedBatch(batch));
 assert(m.count==before&&pubs==1&&c.IsGpuVersionCurrent(old)&&c.IsGpuVersionCurrent(input));
 assert(!c.ExactInheritedCanonicalHandoffs()&&c.ObserveAll()&&c.StopAfterGuestQuiescence());
}
''')

    def test_original_actual_runtime_self_inherited_negative_remains_unchanged_when_selected(self):
        generated = []
        fixture = canonical.CanonicalTopologyHandoff()
        fixture.execute = generated.append
        fixture.test_actual_runtime_gpu_inherited_receipt_cannot_be_invalidated_by_canonical_transition()
        self.assertEqual(len(generated), 1)
        before = 'assert(g_ps5_gpu_outputs.ConfigureTopologyHistory(16));start(model);'
        self.assertEqual(generated[0].count(before), 1)
        self.execute(generated[0].replace(before,
            'assert(g_ps5_gpu_outputs.ConfigureTopologyHistory(16));'
            'assert(g_ps5_gpu_outputs.ConfigureExactInheritedCanonicalHandoff(true));start(model);', 1))

    def test_actual_runtime_remap_reusing_registry_cookie_stays_fatal_before_any_release(self):
        from tests import test_ps5_queued_output_execution as queued
        generated = []
        fixture = queued.QueuedOutput()
        fixture.execute = generated.append
        fixture.test_actual_runtime_stale_snapshot_receipt_is_fatal_not_new_owner_fallback()
        before = 'int main(){Model model;start(model);'
        self.assertEqual(len(generated), 1)
        self.assertEqual(generated[0].count(before), 1)
        self.execute(generated[0].replace(before,
            'int main(){Model model;'
            'assert(g_ps5_gpu_outputs.ConfigureExactInheritedCanonicalHandoff(true));start(model);', 1))

    def test_existing_later_stale_receipt_stays_fatal_before_selected_canonical_release(self):
        generated = []
        fixture = canonical.CanonicalTopologyHandoff()
        fixture.execute = generated.append
        fixture.test_actual_runtime_later_stale_receipt_precedes_any_canonical_transition()
        before = 'assert(g_ps5_gpu_outputs.ConfigureTopologyHistory(16));start(model);'
        self.assertEqual(len(generated), 1)
        self.assertEqual(generated[0].count(before), 1)
        self.execute(generated[0].replace(before,
            'assert(g_ps5_gpu_outputs.ConfigureTopologyHistory(16));'
            'assert(g_ps5_gpu_outputs.ConfigureExactInheritedCanonicalHandoff(true));start(model);', 1))

    def test_selected_alias_restore_failure_is_fatal_without_downloading_disjoint_input(self):
        self.execute(self.fixture() + r'''
int main(){Model m;Coordinator c;std::atomic<unsigned>pubs{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16));
 assert(c.ConfigureExactInheritedCanonicalHandoff(true)&&c.Start(&m,Model::Protect,1<<20));
 Shape a(0),b(1);auto old=c.Prepare(a.range,a.views,4096,read_job(pubs));assert(old);
 auto input=c.Prepare(b.range,b.views,4096,read_job(pubs));assert(input);
 assert(c.HandleCpuFault(a.range.address+3,false));
 auto different=std::make_shared<OtherJob>();different->publications=&pubs;
 std::array<Coordinator::BatchRequest,2>batch{{{a.range,a.views,4096,different},
  {b.range,b.views,4096,read_job(pubs)}}};witness(batch[1],input,&b);
 m.fail_restore=true;assert(!c.CanPrepareQueuedBatch(batch)&&c.Failed()&&pubs==1);
 // The original fatal worker poisons ALL dirty gates, including B. Neither
 // that fail-closed poison nor its timing is GPU completion/publication.
 assert(input.gate->PhysicalRange()==b.range&&!c.ExactInheritedCanonicalHandoffs());
 assert(input.gate->State()==Phase::GpuOwned||input.gate->State()==Phase::Failed);
 m.fail_restore=false;assert(!c.StopAfterGuestQuiescence()&&c.AbandonAfterGuestQuiescence());
}
''')

    def test_later_budget_inventory_and_job_failure_precede_all_canonical_releases(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned bad=0;bad<3;++bad){Model m;Coordinator c;std::atomic<unsigned> pubs{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16));
 assert(c.ConfigureExactInheritedCanonicalHandoff(true)&&c.Start(&m,Model::Protect,1<<20));
 Shape a(0),b(1);auto old=c.Prepare(a.range,a.views,4096,read_job(pubs));assert(old);
 auto input=c.Prepare(b.range,b.views,4096,read_job(pubs));assert(input);
 assert(c.HandleCpuFault(a.range.address+3,false));
 auto different=std::make_shared<OtherJob>();different->publications=&pubs;
 std::array<Coordinator::BatchRequest,2>batch{{{a.range,a.views,4096,different},
  {b.range,b.views,4096,read_job(pubs)}}};witness(batch[1],input,&b);
 if(bad==0)std::static_pointer_cast<ReadJob>(batch[1].job)->bytes=1<<20;
 if(bad==1)b.views[0].host_exposed=true;
 if(bad==2)batch[1].job.reset();
 const auto before=m.count;assert(!c.CanPrepareQueuedBatch(batch));
 assert(m.count==before&&pubs==1&&c.IsGpuVersionCurrent(old)&&c.IsGpuVersionCurrent(input));
 assert(!c.ExactInheritedCanonicalHandoffs()&&c.ObserveAll()&&c.StopAfterGuestQuiescence());
}}
''')

    def test_actual_runtime_mixed_image_shape_and_disjoint_gpu_epoch_commits_without_extra_download(self):
        self.execute(canonical.CanonicalTopologyHandoff().runtime_fixture() + r'''
int main(){Model model;assert(g_ps5_gpu_outputs.ConfigureCpuReadResidency(true));
 assert(g_ps5_gpu_outputs.ConfigureTopologyHistory(16));
 assert(g_ps5_gpu_outputs.ConfigureExactInheritedCanonicalHandoff(true));start(model);
 GpuGuestMemoryContext context;auto w=std::make_shared<Waiter>();w->release=true;auto p=Q::Prepare(w);
 auto image=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 std::array<Gen5QueuedOutputRequest,2> first;std::array<Gen5ProtectedOutputTicket,2> old;
 std::array<std::shared_ptr<InactiveReadback>,2> readbacks;
 for(unsigned i=0;i<2;++i){std::array<uint8_t,4096> initial;
  assert(context.CapturePrivateProducer(&context,base+i*4096,initial,first[i].producer));
  readbacks[i]=std::make_shared<InactiveReadback>();readbacks[i]->data.fill(0x39+i);
  first[i].plan=image;first[i].source=QSource::Create(p.Producer(),readbacks[i],std::make_shared<int>(i));}
 assert(context.CommitQueuedOutputs(&context,first,old)==Gen5DeferOutputResult::Protected);p.Accept();
 assert(g_ps5_gpu_outputs.HandleCpuFault(base+3,false)&&readbacks[0]->downloads==1&&!readbacks[1]->downloads);
 auto w2=std::make_shared<Waiter>();w2->release=true;auto p2=Q::Prepare(w2);
 std::array<Gen5QueuedOutputRequest,2> next;std::array<Gen5ProtectedOutputTicket,2> outputs;
 std::array<uint8_t,4096> initial;
 assert(context.CapturePrivateProducer(&context,base,initial,next[0].producer));
 next[0].plan=Gen5CanonicalImageUpdate::Create({0,256,4,4,4096,4096});
 next[0].source=Gen5QueuedBytesSource::Create(p2.Producer(),std::vector<uint8_t>(4096,0x58));
 assert(context.InheritPrivateProducer(&context,old[1],next[1].producer));
 next[1].plan=image;auto rb2=std::make_shared<InactiveReadback>();rb2->data.fill(0x6a);
 next[1].source=QSource::Create(p2.Producer(),rb2,std::make_shared<int>(3));
 assert(context.CommitQueuedOutputs(&context,next,outputs)==Gen5DeferOutputResult::Protected);
 assert(outputs[0]&&outputs[1]&&!g_ps5_gpu_outputs.IsGpuVersionCurrent({
  const_cast<Gate*>(static_cast<const Gate*>(old[0].gate)),old[0].version}));
 assert(g_ps5_gpu_outputs.ExactInheritedCanonicalHandoffs()==1);
 assert(readbacks[0]->downloads==1&&!readbacks[1]->downloads&&!rb2->downloads);p2.Accept();
 assert(g_ps5_gpu_outputs.HandleCpuFault(base+3,true));
 for(unsigned i=0;i<4096;++i)assert(Gen5ProtectedCanonicalIo::bytes[i]==0x58);
 assert(g_ps5_gpu_outputs.HandleCpuFault(base+4096+3,true));
 for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
  assert(Gen5ProtectedCanonicalIo::bytes[4096+y*256+x]==(x<68?0x6a:0xa5));
 assert(readbacks[0]->downloads==1&&!readbacks[1]->downloads&&rb2->downloads==1);
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_job_allocation_failure_keeps_entire_mixed_batch_unarmed(self):
        generated = []
        fixture = ExactInheritedHandoff()
        fixture.execute = generated.append
        fixture.test_actual_runtime_mixed_image_shape_and_disjoint_gpu_epoch_commits_without_extra_download()
        seam = 'assert(context.CommitQueuedOutputs(&context,next,outputs)==Gen5DeferOutputResult::Protected);'
        self.assertEqual(len(generated), 1)
        self.assertEqual(generated[0].count(seam), 1)
        prefix = generated[0].split(seam, 1)[0]


        prefix = prefix.replace('int main(){', r'''
#include <cstdlib>
std::atomic<unsigned> fail_after{};
void* operator new(std::size_t n){
 if(fail_after.load()&&fail_after.fetch_sub(1)==1)throw std::bad_alloc{};
 if(auto p=std::malloc(n))return p;throw std::bad_alloc{};
}
void operator delete(void* p)noexcept{std::free(p);}
void operator delete(void* p,std::size_t)noexcept{std::free(p);}
int main(){''', 1)
        self.execute(prefix + r'''
 const auto before=model.count;fail_after=3;
 assert(context.CommitQueuedOutputs(&context,next,outputs)==Gen5DeferOutputResult::Fallback);
 assert(!fail_after&&model.count==before&&!outputs[0]&&!outputs[1]);
 assert(g_gen5_queued_commit_refusals[5]==1); // Actual queued-job allocation branch.
 for(const auto& t:old)assert(g_ps5_gpu_outputs.IsGpuVersionCurrent({
  const_cast<Gate*>(static_cast<const Gate*>(t.gate)),t.version}));
 assert(!g_ps5_gpu_outputs.ExactInheritedCanonicalHandoffs());
 assert(readbacks[0]->downloads==1&&!readbacks[1]->downloads&&!rb2->downloads);
 p2.Reject();assert(g_ps5_gpu_outputs.ObserveAll()&&g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_runtime_selector_is_strict_sons_restart_only_and_wiring_uses_actual_receipt(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        self.assertIn('const bool exact_inherited_handoff = topology_history && g_ps5_marker_title == "PPSA28997" &&', source)
        self.assertIn('"diag-ps5-exact-inherited-handoff-scoped"', source)
        self.assertIn('ConfigureExactInheritedCanonicalHandoff(exact_inherited_handoff)', source)
        self.assertIn('input.version},producer.Range(),input.mapping_owner,producer.MetadataPin().get()', source)
        self.assertIn('batch[i].mapping_identity = mappings[i].get()', source)

    def test_actual_selection_requires_all_four_switches_and_exact_sons_title(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        begin = source.index('            const bool cpu_read_residency = g_ps5_marker_title')
        end = source.index('            if (g_ps5_output_io', begin)
        self.execute(r'''
#include <cassert>
#include <string>
std::string g_ps5_marker_title;
unsigned enabled;
namespace Lsx4::Ps5Desktop {
bool Ps5TitleScopedDiagnosticEnabled(const char* name){
 const std::string marker{name};
 if(marker=="diag-ps5-queued-output-flow-scoped")return enabled&1;
 if(marker=="diag-ps5-cpu-read-residency-scoped")return enabled&2;
 if(marker=="diag-ps5-resident-buffer-flow-scoped")return enabled&4;
 assert(marker=="diag-ps5-exact-inherited-handoff-scoped");return enabled&8;
}}
bool selected(){
''' + source[begin:end] + r'''
 return exact_inherited_handoff;
}
int main(){for(enabled=0;enabled<16;++enabled)
 for(const char* title:{"PPSA28997","PPSA03061","PPSA02929","","PPSA289970"}){
  g_ps5_marker_title=title;assert(selected()==(enabled==15&&g_ps5_marker_title=="PPSA28997"));
 }}
''')


if __name__ == '__main__':
    unittest.main()

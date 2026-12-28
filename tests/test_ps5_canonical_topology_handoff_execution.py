"""Production CPU-canonical -> distinct queued topology transition, no phone.

Real runtime receipt/commit and original queued jobs execute. Permission and
canonical transfer are explicit host seams, not actual GPU/FPS acceptance.
"""
import unittest
from tests import test_ps5_output_topology_history_execution as history
from tests import test_ps5_queued_output_execution as queued


class CanonicalTopologyHandoff(unittest.TestCase):
    execute = history.OutputTopologyHistory.execute

    def test_published_prefix_precedes_first_protection_and_keeps_delayed_fault_tombstones(self):
        cpp=history.OutputTopologyHistory().fixture()
        cpp=cpp.replace('struct Mailbox {','std::atomic<bool> signal_wait_entered{};\nstruct Mailbox {',1)
        cpp=cpp.replace('static bool Wait(void*,const std::atomic<Phase>*p,Phase old)noexcept{',
                        'static bool Wait(void*,const std::atomic<Phase>*p,Phase old)noexcept{signal_wait_entered=true;',1)
        self.execute(cpp+r'''
int main(){Model model;Coordinator c;std::atomic<unsigned> publications{};
 assert(c.ConfigureTopologyHistory(2048));
 assert(!c.TopologyStats().published_records&&c.Start(&model,Model::Protect,8<<20));
 Shape first(0);model.hold_protect=true;Coordinator::Ticket ticket;
 std::thread prepare([&]{ticket=c.Prepare(first.range,first.views,4096,job(publications));});
 while(!model.entered_protect)std::this_thread::yield();
 // Normal owner is paused INSIDE first protection, not before registration.
 // Signal must already find the newly published record and cancel it safely.
 std::atomic<bool> fault_done{};std::thread fault([&]{
  assert(c.HandleCpuFault(first.range.address+3,true));fault_done=true;});
 // Wait for the fault to request cancellation before allowing protection out.
 // It cannot complete until the normal owner restores the prepared aliases.
 while(!signal_wait_entered)std::this_thread::yield();
 assert(!fault_done);model.release_protect=true;
 prepare.join();fault.join();assert(fault_done);
 assert(c.TopologyStats().published_records==1);
 if(ticket)assert(c.ObserveVirtual(first.range.address,4096));
 for(unsigned i=1;i<12;++i){Shape s(i);auto t=c.Prepare(s.range,s.views,4096,job(publications));
  assert(t&&c.HandleCpuFault(s.range.address+7,true));c.ReclaimReleased();}
 auto stats=c.TopologyStats();assert(stats.capacity==2048&&stats.published_records==12);
 assert(stats.used==12&&!stats.live_jobs);
 for(unsigned i=0;i<12;++i)assert(c.HandleCpuFault(Shape(i).range.address+3,true));
 assert(c.StopAfterGuestQuiescence()&&!c.TopologyStats().published_records);
 assert(c.Start(&model,Model::Protect,8<<20)&&c.StopAfterGuestQuiescence());
}
''')

    def test_canonical_cross_family_transition_is_opt_in_and_never_dirty_gpu_or_gpu_inherited(self):
        self.execute(history.OutputTopologyHistory().fixture()+r'''
struct OtherJob:PublishJob{bool FullySupersedesQueued(const Coordinator::Job&)const noexcept override{return false;}};
int main(){for(unsigned scenario=0;scenario<4;++scenario){Model model;Coordinator c;std::atomic<unsigned> pubs{};
 assert(c.ConfigureCpuReadResidency(true));if(scenario!=0)assert(c.ConfigureTopologyHistory(16));
 assert(c.Start(&model,Model::Protect,1<<20));Shape s(0);
 auto old=c.Prepare(s.range,s.views,4096,read_job(pubs));assert(old);
 if(scenario!=1)assert(c.HandleCpuFault(s.range.address+3,false));
 auto different=std::make_shared<OtherJob>();different->publications=&pubs;
 std::array<Coordinator::BatchRequest,1> batch{{{s.range,s.views,4096,different,scenario==2}}};
 const auto before=model.count;const auto observed=pubs.load();
 if(scenario!=3){assert(!c.CanPrepareQueuedBatch(batch));assert(model.count==before&&pubs==observed);
  assert(c.IsGpuVersionCurrent(old)&&!c.TopologyStats().canonical_topology_releases);
 }else{assert(c.CanPrepareQueuedBatch(batch)&&pubs==observed&&!c.IsGpuVersionCurrent(old));
  assert(c.TopologyStats().canonical_topology_releases==1);
  auto next=c.Prepare(s.range,s.views,4096,different);assert(next&&c.IsGpuVersionCurrent(next));
 }
 assert(c.ObserveAll()&&c.StopAfterGuestQuiescence());
}}
''')

    def test_whole_batch_topology_or_budget_failure_never_releases_first_canonical_owner(self):
        self.execute(history.OutputTopologyHistory().fixture()+r'''
struct OtherJob:PublishJob{};
int main(){for(unsigned scenario=0;scenario<4;++scenario){Model model;Coordinator c;std::atomic<unsigned>pubs{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16)&&c.Start(&model,Model::Protect,1<<20));
 Shape first(0),later(1);auto old=c.Prepare(first.range,first.views,4096,read_job(pubs));assert(old);
 assert(c.HandleCpuFault(first.range.address+7,false));c.ReclaimReleased();
 auto a=std::make_shared<OtherJob>();a->publications=&pubs;
 auto b=job(pubs);if(scenario==0)b->bytes=1<<20;
 if(scenario==1)later.views[0].host_exposed=true;
 if(scenario==2)later.range.physical_owner=first.range.physical_owner;
 if(scenario==3)later.range.address=first.range.address; // Incoming VA alias conflict.
 std::array<Coordinator::BatchRequest,2>batch{{{first.range,first.views,4096,a},{later.range,later.views,4096,b}}};
 const auto before=model.count;assert(!c.CanPrepareQueuedBatch(batch));
 assert(c.IsGpuVersionCurrent(old)&&pubs==1&&model.count==before&&!c.Failed());
 assert(!c.TopologyStats().canonical_topology_releases);
 assert(c.ObserveAll()&&c.StopAfterGuestQuiescence());
}}
''')

    def test_partial_physical_overlap_releases_only_canonical_owner_and_retains_all_alias_tombstones(self):
        self.execute(history.OutputTopologyHistory().fixture()+r'''
int main(){for(bool canonical:{false,true}){Model model;Coordinator c;std::atomic<unsigned>pubs{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16)&&c.Start(&model,Model::Protect,1<<20));
 auto old=c.Prepare(range,views,4096,read_job(pubs));assert(old);
 if(canonical)assert(c.HandleCpuFault(B+7,false));
 Gate::Range half{A+4096,4096,4096,71};auto work=read_job(pubs);
 std::array<Coordinator::BatchRequest,1>batch{{{half,views,4096,work}}};
 if(!canonical){assert(!c.CanPrepareQueuedBatch(batch)&&!pubs&&c.IsGpuVersionCurrent(old));}
 else{assert(c.CanPrepareQueuedBatch(batch)&&pubs==1&&!c.IsGpuVersionCurrent(old));
  auto next=c.Prepare(half,views,4096,work);assert(next&&next.gate!=old.gate);
  assert(old.gate->PhysicalRange()==range&&old.gate->Aliases().size()==2);
  assert(c.HandleCpuFault(B+4096+3,false)&&pubs==2); // Active new owner FIRST.
  assert(c.HandleCpuFault(B+3,false)&&pubs==2); // Delayed old sibling read fault.
  assert(!c.HandleCpuFault(B+3,true)); // Original READ-ONLY alias stays READ-ONLY.
 }
 assert(c.ObserveAll()&&c.StopAfterGuestQuiescence());
}}
''')

    def runtime_fixture(self):
        cpp=queued.QueuedOutput().runtime_fixture()


        old='std::copy(b.begin(),b.end(),bytes.begin()+range.physical);return true;'
        self.assertEqual(cpp.count(old),1)
        return cpp.replace(old,'std::copy(b.begin(),b.end(),bytes.begin()+range.physical);'
                           'memcpy(reinterpret_cast<void*>(range.address),b.data(),b.size());return true;',1)

    def test_actual_runtime_image_to_raw_buffer_shape_handoff_preserves_original_job_geometry_guard(self):
        self.execute(self.runtime_fixture()+r'''
int main(){Model model;assert(g_ps5_gpu_outputs.ConfigureCpuReadResidency(true));
 assert(g_ps5_gpu_outputs.ConfigureTopologyHistory(16));start(model);GpuGuestMemoryContext context;
 auto waiter=std::make_shared<Waiter>();waiter->release=true;auto p=Q::Prepare(waiter);
 auto rb=std::make_shared<InactiveReadback>();rb->data.fill(0x39);
 Gen5QueuedOutputRequest image;std::array<uint8_t,4096> initial;
 image.plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 image.source=QSource::Create(p.Producer(),rb,std::make_shared<int>(1));
 assert(context.CapturePrivateProducer(&context,base,initial,image.producer));
 Gen5ProtectedOutputTicket old;assert(context.CommitQueuedOutputs(&context,{&image,1},{&old,1})==Gen5DeferOutputResult::Protected);
 p.Accept();assert(g_ps5_gpu_outputs.HandleCpuFault(base+3,false)&&rb->downloads==1);
 Gen5QueuedOutputRequest buffer;auto w2=std::make_shared<Waiter>();w2->release=true;auto p2=Q::Prepare(w2);
 buffer.plan=Gen5CanonicalImageUpdate::Create({0,256,4,4,4096,4096});assert(buffer.plan);
 buffer.source=Gen5QueuedBytesSource::Create(p2.Producer(),std::vector<uint8_t>(4096,0x58));
 assert(context.CapturePrivateProducer(&context,base,initial,buffer.producer));
 for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)assert(initial[y*256+x]==(x<68?0x39:0xa5));
 using Job=Gen5QueuedOutputJob<Ps5OutputCoordinator,Gen5ProtectedCanonicalIo::Receipt>;
 auto pin=image.producer.MetadataPin();auto receipt=Gen5ProtectedCanonicalIo::AdmitPrivate(g_ps5_output_io,image.producer.Range(),pin);
 auto oldjob=Job::Create(image.plan,receipt,image.source),newjob=Job::Create(buffer.plan,receipt,buffer.source);
 assert(oldjob&&newjob&&!newjob->FullySupersedesQueued(*oldjob)); // Predicate remains STRICT.
 Gen5ProtectedOutputTicket next;
 assert(context.CommitQueuedOutputs(&context,{&buffer,1},{&next,1})==Gen5DeferOutputResult::Protected);
 assert(next&&rb->downloads==1&&g_ps5_gpu_outputs.TopologyStats().canonical_topology_releases==1);
 p2.Accept();assert(g_ps5_gpu_outputs.HandleCpuFault(base+3,true));
 for(unsigned i=0;i<8192;++i)assert(Gen5ProtectedCanonicalIo::bytes[i]==(i<4096?0x58:0xa5));
 assert(rb->downloads==1&&g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_canonical_handoff_failed_original_alias_restore_is_fatal_not_cpu_fallback(self):
        self.execute(history.OutputTopologyHistory().fixture()+r'''
struct OtherJob:PublishJob{};
int main(){Model model;Coordinator c;std::atomic<unsigned>pubs{};
 assert(c.ConfigureCpuReadResidency(true)&&c.ConfigureTopologyHistory(16)&&c.Start(&model,Model::Protect,1<<20));
 Shape s(0);auto old=c.Prepare(s.range,s.views,4096,read_job(pubs));assert(old);
 assert(c.HandleCpuFault(s.range.address+7,false));c.ReclaimReleased();
 auto work=std::make_shared<OtherJob>();work->publications=&pubs;
 std::array<Coordinator::BatchRequest,1>batch{{{s.range,s.views,4096,work}}};
 model.fail_restore=true;assert(!c.CanPrepareQueuedBatch(batch)&&c.Failed()&&pubs==1);
 model.fail_restore=false;assert(!c.StopAfterGuestQuiescence()&&c.AbandonAfterGuestQuiescence());
}
''')

    def test_actual_runtime_later_stale_receipt_precedes_any_canonical_transition(self):
        self.execute(self.runtime_fixture()+r'''
int main(){Model model;assert(g_ps5_gpu_outputs.ConfigureCpuReadResidency(true));
 assert(g_ps5_gpu_outputs.ConfigureTopologyHistory(16));start(model);GpuGuestMemoryContext context;
 auto w=std::make_shared<Waiter>();w->release=true;auto p=Q::Prepare(w);auto rb=std::make_shared<InactiveReadback>();
 Gen5QueuedOutputRequest first;std::array<uint8_t,4096>initial;
 first.plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 first.source=QSource::Create(p.Producer(),rb,std::make_shared<int>(1));
 assert(context.CapturePrivateProducer(&context,base,initial,first.producer));Gen5ProtectedOutputTicket old;
 assert(context.CommitQueuedOutputs(&context,{&first,1},{&old,1})==Gen5DeferOutputResult::Protected);
 p.Accept();assert(g_ps5_gpu_outputs.HandleCpuFault(base+3,false));
 auto w2=std::make_shared<Waiter>();auto p2=Q::Prepare(w2);std::array<Gen5QueuedOutputRequest,2>batch;
 for(unsigned i=0;i<2;++i){batch[i].plan=Gen5CanonicalImageUpdate::Create({0,256,4,4,4096,4096});
  batch[i].source=Gen5QueuedBytesSource::Create(p2.Producer(),std::vector<uint8_t>(4096,0x58));
  assert(context.CapturePrivateProducer(&context,base+i*4096,initial,batch[i].producer));}
 assert(g_ps5_output_mappings.Expose(base+4096,1));std::array<Gen5ProtectedOutputTicket,2>outputs;
 const auto before=model.count;
 assert(context.CommitQueuedOutputs(&context,batch,outputs)==Gen5DeferOutputResult::Fatal);
 assert(model.count==before&&!outputs[0]&&!outputs[1]&&rb->downloads==1);
 assert(!g_ps5_gpu_outputs.TopologyStats().canonical_topology_releases);
 p2.Reject();assert(g_ps5_gpu_outputs.ObserveAll()&&g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_gpu_inherited_receipt_cannot_be_invalidated_by_canonical_transition(self):
        self.execute(self.runtime_fixture()+r'''
int main(){Model model;assert(g_ps5_gpu_outputs.ConfigureCpuReadResidency(true));
 assert(g_ps5_gpu_outputs.ConfigureTopologyHistory(16));start(model);GpuGuestMemoryContext context;
 auto w=std::make_shared<Waiter>();w->release=true;auto p=Q::Prepare(w);auto rb=std::make_shared<InactiveReadback>();
 Gen5QueuedOutputRequest first;std::array<uint8_t,4096>initial;
 first.plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 first.source=QSource::Create(p.Producer(),rb,std::make_shared<int>(1));
 assert(context.CapturePrivateProducer(&context,base,initial,first.producer));Gen5ProtectedOutputTicket old;
 assert(context.CommitQueuedOutputs(&context,{&first,1},{&old,1})==Gen5DeferOutputResult::Protected);
 p.Accept();assert(g_ps5_gpu_outputs.HandleCpuFault(base+3,false));
 auto w2=std::make_shared<Waiter>();auto p2=Q::Prepare(w2);Gen5QueuedOutputRequest next;
 next.plan=Gen5CanonicalImageUpdate::Create({0,256,4,4,4096,4096});
 next.source=Gen5QueuedBytesSource::Create(p2.Producer(),std::vector<uint8_t>(4096,0x58));
 assert(context.InheritPrivateProducer(&context,old,next.producer)&&next.producer.InitialGpuTicket());
 Gen5ProtectedOutputTicket output;const auto before=model.count;
 assert(context.CommitQueuedOutputs(&context,{&next,1},{&output,1})==Gen5DeferOutputResult::Fallback);
 assert(!output&&model.count==before&&rb->downloads==1&&!g_ps5_gpu_outputs.Failed());
 assert(!g_ps5_gpu_outputs.TopologyStats().canonical_topology_releases);
 p2.Reject();assert(g_ps5_gpu_outputs.ObserveAll()&&g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_partial_canonical_transition_keeps_all_old_sibling_and_padding_bytes(self):
        cpp=self.runtime_fixture().replace('std::array<uint8_t,1088> data{};',
                                          'std::array<uint8_t,2176> data{};')
        self.execute(cpp+r'''
int main(){Model model;assert(g_ps5_gpu_outputs.ConfigureCpuReadResidency(true));
 assert(g_ps5_gpu_outputs.ConfigureTopologyHistory(16));start(model);GpuGuestMemoryContext context;
 auto w=std::make_shared<Waiter>();w->release=true;auto p=Q::Prepare(w);auto rb=std::make_shared<InactiveReadback>();
 rb->data.fill(0x39);Gen5QueuedOutputRequest image;std::array<uint8_t,8192>initial;
 image.plan=Gen5CanonicalImageUpdate::Create({0,17,32,4,8192,2176});assert(image.plan);
 image.source=QSource::Create(p.Producer(),rb,std::make_shared<int>(1));
 assert(context.CapturePrivateProducer(&context,base,initial,image.producer));Gen5ProtectedOutputTicket old;
 assert(context.CommitQueuedOutputs(&context,{&image,1},{&old,1})==Gen5DeferOutputResult::Protected);
 p.Accept();assert(g_ps5_gpu_outputs.HandleCpuFault(base+3,false));
 auto original=Gen5ProtectedCanonicalIo::bytes;
 auto w2=std::make_shared<Waiter>();w2->release=true;auto p2=Q::Prepare(w2);Gen5QueuedOutputRequest buffer;
 buffer.plan=Gen5CanonicalImageUpdate::Create({0,256,4,4,4096,4096});
 buffer.source=Gen5QueuedBytesSource::Create(p2.Producer(),std::vector<uint8_t>(4096,0x58));
 std::array<uint8_t,4096>half;
 assert(context.CapturePrivateProducer(&context,base+4096,half,buffer.producer));
 Gen5ProtectedOutputTicket next;
 assert(context.CommitQueuedOutputs(&context,{&buffer,1},{&next,1})==Gen5DeferOutputResult::Protected);
 assert(next.gate!=old.gate&&rb->downloads==1);p2.Accept();
 assert(g_ps5_gpu_outputs.HandleCpuFault(base+4096+3,true));
 for(unsigned i=0;i<8192;++i)assert(Gen5ProtectedCanonicalIo::bytes[i]==(i<4096?original[i]:0x58));
 assert(rb->downloads==1&&g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_invalid_new_inventory_does_not_publish_empty_reserved_suffix_records(self):
        self.execute(history.OutputTopologyHistory().fixture()+r'''
int main(){Model model;Coordinator c;std::atomic<unsigned>pubs{};
 assert(c.ConfigureTopologyHistory(2048)&&c.Start(&model,Model::Protect,8<<20));
 Shape s(0);s.views[0].host_exposed=true;
 for(unsigned i=0;i<32;++i)assert(!c.Prepare(s.range,s.views,4096,job(pubs)));
 assert(!c.TopologyStats().published_records&&!model.count&&!pubs);
 assert(c.StopAfterGuestQuiescence());
}
''')

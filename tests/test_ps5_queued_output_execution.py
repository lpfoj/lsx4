"""Execute the distinct queued-producer contract; NOT renderer/FPS acceptance.

No phone launch. Real production owner/coordinator/retile/readback implementations
are used. Native fence/PFN outcomes are controlled explicitly, never inferred from
queue acceptance or a refcount. Renderer integration/aggregate-owner gates remain.
"""
from pathlib import Path
import unittest
from tests import test_ps5_gpu_output_authority_execution as authority
from tests import test_ps5_deferred_output_job_execution as deferred
from tests import test_ps5_lazy_gpu_readback_execution as lazy
from tests import test_ps5_pending_retile_wiring_execution as vulkan
from tests import test_ps5_protected_output_integration_execution as protected
from tests import test_exact_snapshot_retry_execution as extract

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'src/executor/ps5_desktop'


def include(name):
    return '\n#include "' + (BASE / name).as_posix() + '"\n'


WAIT = r'''
#include <atomic>
#include <cassert>
#include <thread>
#include <chrono>
#include <vector>
using Q=Lsx4::Ps5Desktop::Gen5QueuedProducer;
struct Waiter final:Q::Waiter {
 std::atomic<unsigned> waits{},drains{};
 std::atomic<bool> entered{},release{};
 Q::Retirement result=Q::Retirement::Retired;
 Q::Retirement run()noexcept{entered=true;
  auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
  while(!release){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
  return result;
 }
 Q::Retirement WaitAccepted()noexcept override{++waits;return run();}
 Q::Retirement DrainRejectedPrefix()noexcept override{++drains;return run();}
 size_t OwnedMetadataBytes()const noexcept override{return sizeof(*this);}
};
template<class P>void until(P predicate){
 auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!predicate()){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
}
'''


class QueuedOutput(unittest.TestCase):
    execute = authority.GpuOutputAuthority.execute

    def producer(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n' + include('gen5_queued_producer.h') + WAIT

    def fixture(self):
        return deferred.DeferredOutputJob().fixture() + include('gen5_queued_output_job.h') + WAIT + r'''
struct InactiveReadback {
 std::array<uint8_t,1088> data{};unsigned activations{},downloads{},freezes{};
 bool ready{},failed{},frozen{};size_t charge=sizeof(*this);bool size_bad{};
 size_t LinearBytes()const noexcept{return data.size();}
 size_t OwnedBytes()const noexcept{return charge;}
 bool ActivateAfterRetirement(bool retired)noexcept{
  assert(retired&&!frozen);++activations;ready=!failed;return ready;}
 bool ConsumeRetired(void*ctx,Lsx4::Ps5Desktop::Gen5QueuedOutputSource::Consumer consume)noexcept{
  assert(ready);++downloads;if(failed)return false;
  return consume(ctx,std::span<const uint8_t>(data).first(size_bad?1087:1088));}
 bool FreezeForDeviceClose()noexcept{assert(ready);++freezes;frozen=true;charge=0;return !failed;}
};
using QueuedSource=Lsx4::Ps5Desktop::Gen5QueuedReadback<InactiveReadback>;
using QueuedJob=Lsx4::Ps5Desktop::Gen5QueuedOutputJob<Coordinator,Canonical>;
'''

    def test_acceptance_is_not_retirement_and_all_observers_share_exact_one_real_wait(self):
        self.execute(self.producer() + r'''
int main(){auto waiter=std::make_shared<Waiter>();auto preparation=Q::Prepare(waiter);
 assert(preparation);auto producer=preparation.Producer();assert(!producer->CanReleaseResources());
 std::atomic<unsigned> entered{},finished{};std::vector<std::thread> threads;
 for(unsigned i=0;i<16;++i)threads.emplace_back([&]{++entered;assert(producer->AwaitRetirement());++finished;});
 until([&]{return entered==16;});assert(!finished&&!waiter->waits&&!waiter->drains);
 assert(producer->CurrentStatus()==Q::Status::Preparing);
 preparation.Accept();until([&]{return waiter->entered.load();});
 assert(!finished&&waiter->waits==1&&!waiter->drains&&!producer->CanReleaseResources());
 assert(producer->CurrentStatus()==Q::Status::Waiting);
 waiter->release=true;for(auto&t:threads)t.join();
 assert(finished==16&&producer->CurrentStatus()==Q::Status::Retired&&producer->CanReleaseResources());
 assert(producer->AwaitRetirement()&&waiter->waits==1);preparation.Reject();
 assert(producer->AwaitRetirement()); // Moved/resolved handle cannot overwrite success.
}
''')

    def test_every_preparation_exit_wakes_and_rejected_prefix_retires_without_publishing(self):
        self.execute(self.producer() + r'''
int main(){for(unsigned prefix=0;prefix<2;++prefix){
 auto waiter=std::make_shared<Waiter>();std::shared_ptr<Q> producer;
 std::thread observer;std::atomic<bool>finished{},entered{};
 {auto p=Q::Prepare(waiter);producer=p.Producer();if(prefix)p.NoteAcceptedPrefix();
  observer=std::thread([&]{entered=true;assert(!producer->AwaitRetirement());finished=true;});
  until([&]{return entered.load();});assert(!finished);
 } // Real RAII rejection, including a fallible setup path after accepted prefix.
 if(prefix){until([&]{return waiter->entered.load();});assert(!finished&&!producer->CanReleaseResources());}
 waiter->release=true;observer.join();assert(finished&&producer->CanReleaseResources());
 assert(waiter->drains==prefix&&!waiter->waits);
 assert(producer->CurrentStatus()==(prefix?Q::Status::RejectedPrefixRetired:Q::Status::Rejected));
 }
 // Move assignment must resolve the abandoned older preparation, not strand it.
 auto waiter=std::make_shared<Waiter>();auto a=Q::Prepare(waiter),b=Q::Prepare(waiter);
 auto old=a.Producer();a=std::move(b);assert(!old->AwaitRetirement()&&old->CanReleaseResources());
 auto current=a.Producer();a.Reject();assert(!current->AwaitRetirement());
}
''')

    def test_wait_failure_is_not_resource_release_and_device_loss_is_not_publication(self):
        self.execute(self.producer() + r'''
int main(){for(bool prefix:{false,true})for(auto result:{Q::Retirement::Failed,Q::Retirement::FailedRetired,Q::Retirement::DeviceLost}){
 auto waiter=std::make_shared<Waiter>();waiter->release=true;waiter->result=result;
 auto p=Q::Prepare(waiter);auto producer=p.Producer();
 if(prefix){p.NoteAcceptedPrefix();p.Reject();}else p.Accept();
 assert(!producer->AwaitRetirement());assert(!producer->AwaitRetirement());
 assert(producer->CanReleaseResources()==(result!=Q::Retirement::Failed));
 assert(waiter->drains==unsigned(prefix)&&waiter->waits==unsigned(!prefix));
 assert(producer->CurrentStatus()==(result==Q::Retirement::DeviceLost?Q::Status::DeviceLost:
  result==Q::Retirement::FailedRetired?Q::Status::FailedRetired:Q::Status::Failed));
 }
 auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);auto producer=p.Producer();
 p.DeviceLost();assert(!producer->AwaitRetirement()&&producer->CanReleaseResources());
 assert(!waiter->waits&&!waiter->drains);assert(!Q::Prepare({}));
}
''')

    def test_cpu_fault_before_acceptance_waits_independently_then_preserves_every_padding_byte(self):
        self.execute(self.fixture() + r'''
int main(){Model m;Coordinator c;assert(c.Start(&m,Model::Protect,1<<20));
 std::array<uint8_t,4096>memory;memory.fill(0xa7);unsigned reads{},writes{};
 auto io=std::make_shared<Canonical>();io->memory=&memory;io->reads=&reads;io->writes=&writes;
 auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);auto producer=p.Producer();
 auto readback=std::make_shared<InactiveReadback>();readback->data.fill(0x39);
 auto image=std::make_shared<int>(17);std::weak_ptr<int>weak=image;
 auto source=QueuedSource::Create(producer,readback,image);assert(source);image.reset();
 auto plan=Plan::Create({0,17,16,4,4096,1088});assert(plan);
 auto job=QueuedJob::Create(plan,io,source);assert(job);
 auto ticket=c.Prepare(io->range,views,4096,job);assert(ticket);
 assert(c.IsGpuOwned(ticket)&&!readback->activations&&!readback->downloads&&!reads&&!writes);
 std::mutex runtime_like;std::atomic<bool>entered{},observed{};
 std::thread cpu([&]{std::lock_guard lock{runtime_like};entered=true;
  assert(c.HandleCpuFault(A+9,true));observed=true;});
 until([&]{return entered.load();});assert(!observed);
 p.Accept();until([&]{return waiter->entered.load();});
 assert(!observed&&!readback->activations&&!readback->downloads&&!reads&&!writes&&!weak.expired());
 waiter->release=true;cpu.join();assert(observed&&waiter->waits==1);
 assert(readback->activations==1&&readback->downloads==1&&reads==1&&writes==1);
 for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)assert(memory[y*256+x]==(x<68?0x39:0xa7));
 const auto charge=source->OwnedBytes();assert(charge>readback->OwnedBytes());
 assert(source->FreezeForDeviceClose()&&weak.expired());
 assert(source->OwnedBytes()==charge); // Credit cannot race/mutate after setup.
 assert(source->ConsumeAfterRetirement(nullptr,[](void*,auto bytes)noexcept{return bytes.size()==1088;}));
 assert(readback->activations==1); // Frozen CPU source must not reactivate dead Vulkan objects.
 assert(c.StopAfterGuestQuiescence());
}
''')

    def test_rejected_or_failed_queued_producer_never_downloads_or_writes_canonical(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned scenario=0;scenario<6;++scenario){
 Model m;Coordinator c;assert(c.Start(&m,Model::Protect,1<<20));
 std::array<uint8_t,4096>memory;memory.fill(0xa7);unsigned reads{},writes{};
 auto io=std::make_shared<Canonical>();io->memory=&memory;io->reads=&reads;io->writes=&writes;
 auto waiter=std::make_shared<Waiter>();waiter->release=true;
 auto p=Q::Prepare(waiter);auto producer=p.Producer();
 auto readback=std::make_shared<InactiveReadback>();readback->data.fill(0x39);
 auto source=QueuedSource::Create(producer,readback,std::make_shared<int>(17));
 auto plan=Plan::Create({0,17,16,4,4096,1088});auto job=QueuedJob::Create(plan,io,source);assert(job);
 auto ticket=c.Prepare(io->range,views,4096,job);assert(ticket);
 if(scenario==0)p.Reject();
 if(scenario==1){p.NoteAcceptedPrefix();p.Reject();}
 if(scenario==2){waiter->result=Q::Retirement::Failed;p.Accept();}
 if(scenario==3){waiter->result=Q::Retirement::DeviceLost;p.Accept();}
 if(scenario==4){readback->size_bad=true;p.Accept();}
 if(scenario==5){waiter->result=Q::Retirement::FailedRetired;p.Accept();}
 assert(!c.ObserveVirtual(A+1,1));assert(!reads&&!writes);
 if(scenario!=4)assert(!readback->activations&&!readback->downloads);
 for(auto value:memory)assert(value==0xa7);
 assert(!c.StopAfterGuestQuiescence());assert(c.AbandonAfterGuestQuiescence());
 }
}
''')

    def test_new_job_keeps_aggregate_publication_budget_and_does_not_replace_retired_family(self):
        self.execute(self.fixture() + r'''
int main(){Model m;Coordinator c;std::array<uint8_t,4096>memory;memory.fill(0xa7);
 unsigned reads{},writes{},downloads{};
 auto io=std::make_shared<Canonical>();io->memory=&memory;io->reads=&reads;io->writes=&writes;
 auto plan=Plan::Create({0,17,16,4,4096,1088});auto waiter=std::make_shared<Waiter>();
 auto p=Q::Prepare(waiter);auto rb=std::make_shared<InactiveReadback>();
 auto source=QueuedSource::Create(p.Producer(),rb,std::make_shared<int>(1));assert(source);
 assert(!QueuedSource::Create({},rb,std::make_shared<int>(1)));
 assert(!QueuedSource::Create(p.Producer(),rb,{}));
 auto work=QueuedJob::Create(plan,io,source);assert(work&&work->OwnedBytes()>source->OwnedBytes());
 assert(c.Start(&m,Model::Protect,work->OwnedBytes()-1));
 assert(!c.Prepare(io->range,views,4096,work));assert(!m.count&&!reads&&!writes);
 assert(c.StopAfterGuestQuiescence());
 auto oldsource=std::make_shared<Source>();oldsource->downloads=&downloads;
 auto old=Actual::Create(true,plan,io,oldsource);assert(old);
 assert(!Actual::Create(false,plan,io,oldsource)); // Old retired-only contract unchanged.
 assert(!work->FullySupersedes(*old)&&!old->FullySupersedes(*work));
 assert(!work->FullySupersedes(*work)&&work->FullySupersedesQueued(*work));
 assert(!work->FullySupersedesQueued(*old)&&!old->FullySupersedesQueued(*work));
 rb->charge=SIZE_MAX;assert(!QueuedSource::Create(p.Producer(),rb,std::make_shared<int>(1)));
 assert(!QueuedJob::Create({},io,source));assert(!QueuedJob::Create(plan,{},source));
 p.Reject();
}
''')

    def test_failed_producer_closes_actual_inactive_readback_only_after_concrete_cleanup(self):
        generated=[]
        fixture=lazy.LazyGpuReadback()
        fixture.execute=generated.append
        fixture.test_real_owner_deferred_submit_errors_freeze_and_private_command_pool()
        preamble=generated[0].split('int main(){',1)[0]
        vulkan.PendingRetileWiring.execute(self,preamble+include('gen5_queued_output_job.h')+r'''
struct CleanupWaiter final:Gen5QueuedProducer::Waiter {
 unsigned waits{},closes{};bool cleanup{};
 Gen5QueuedProducer::Retirement WaitAccepted()noexcept override{++waits;return Gen5QueuedProducer::Retirement::Failed;}
 Gen5QueuedProducer::Retirement DrainRejectedPrefix()noexcept override{return WaitAccepted();}
 size_t OwnedMetadataBytes()const noexcept override{return sizeof(*this);}
 bool CloseForDeviceCleanup()noexcept override{++closes;return cleanup;}
};
using Wrapped=Gen5QueuedReadback<Readback>;
int main(){std::mutex queue;VkPhysicalDeviceMemoryProperties props{};props.memoryTypeCount=1;
 props.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 auto image=std::make_shared<int>(8);std::weak_ptr<int>weak=image;
 auto rb=Readback::PrepareForRetiredProducer(Api{},queue,H<VkDevice>(1),H<VkQueue>(2),3,
  props,image,H<VkImage>(8),16,16,1024);assert(rb&&!submits&&live==4);
 auto waiter=std::make_shared<CleanupWaiter>();auto prep=Gen5QueuedProducer::Prepare(waiter);auto producer=prep.Producer();
 auto wrapped=Wrapped::Create(producer,rb,image);assert(wrapped);image.reset();prep.Accept();
 assert(!wrapped->FreezeForDeviceClose()&&waiter->waits==1&&waiter->closes==1&&live==4&&!weak.expired()&&!submits);
 assert(!wrapped->NativeObjectsClosed());
 assert(producer->CurrentStatus()==Gen5QueuedProducer::Status::Failed&&!producer->CanReleaseResources());
 waiter->cleanup=true;
 assert(!wrapped->FreezeForDeviceClose()&&waiter->waits==1&&waiter->closes==2&&!live&&weak.expired()&&!submits&&!waits);
 assert(wrapped->NativeObjectsClosed());
 dead=true;assert(!wrapped->FreezeForDeviceClose()&&waiter->closes==2);
 assert(!wrapped->ConsumeAfterRetirement(nullptr,[](void*,auto)noexcept{assert(false);return true;}));
 assert(producer->CurrentStatus()==Gen5QueuedProducer::Status::Failed&&!producer->AwaitRetirement());
 wrapped.reset();rb.reset();assert(!live&&!submits);
}
''')

    def test_actual_private_producer_receipt_survives_unrelated_churn_but_never_va_aba_or_escape(self):
        self.execute(self.producer() + include('gen5_private_output_mappings.h') + r'''
using M=Lsx4::Ps5Desktop::Gen5PrivateOutputMappings;
int main(){constexpr uint64_t A=0x100000000ull,N=65536;M maps;
 assert(maps.AddNewPrivate(A,N,7,4096));
 auto first=maps.CaptureProducer(A+4096,8192,7,4096);assert(first);
 assert(first.Range().address==A+4096&&first.Range().bytes==8192&&first.Range().physical==4096);
 assert(first.RegistryOwner()==7&&first.MetadataPin());assert(maps.RevalidateProducer(first,7));
 assert(!maps.RevalidateProducer(first,8));assert(!maps.RevalidateProducer({},7));
 assert(!maps.CaptureProducer(A+1,4096,7,4096));assert(!maps.CaptureProducer(A,1,7,4096));
 assert(!maps.CaptureProducer(A,4096,7,8192));assert(!maps.CaptureProducer(A,4096,8,4096));
 assert(!maps.CaptureProducer(UINT64_MAX-4095,8192,7,4096));
 assert(maps.AddNewPrivate(A+N,N,8,4096));assert(maps.RevalidateProducer(first,7));
 assert(maps.Expose(A+32768,8));assert(maps.RevalidateProducer(first,7));
 assert(maps.Expose(A+8192,1));assert(!maps.RevalidateProducer(first,7));
 maps.Exclude(A,N);maps.Erase(A,N);assert(maps.AddNewPrivate(A,N,7,4096));
 auto replacement=maps.CaptureProducer(A+4096,8192,7,4096);assert(replacement);
 assert(!maps.RevalidateProducer(first,7)); // Even a reused registry cookie cannot alias the old pin.
 assert(first.Range().physical_owner!=replacement.Range().physical_owner);
 assert(maps.RevalidateProducer(replacement,7));maps.ExcludeAll();assert(!maps.RevalidateProducer(replacement,7));
 maps.ClearAfterQuiescence();assert(maps.AddNewPrivate(A,N,7,4096));
 assert(!maps.RevalidateProducer(replacement,7));
 assert(!maps.CaptureProducer(A,8192,7,16384));assert(maps.CaptureProducer(A,16384,7,16384));
}
''')

    def test_real_inactive_vulkan_readback_only_submits_after_real_producer_fence(self):


        generated = []
        fixture = lazy.LazyGpuReadback()
        fixture.execute = generated.append
        fixture.test_real_owner_deferred_submit_errors_freeze_and_private_command_pool()
        preamble = generated[0].split('int main(){', 1)[0]
        source = preamble + include('gen5_queued_output_job.h') + WAIT + r'''
using Wrapped=Lsx4::Ps5Desktop::Gen5QueuedReadback<Readback>;
int main(){std::mutex queue;VkPhysicalDeviceMemoryProperties props{};props.memoryTypeCount=1;
 props.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 auto image=std::make_shared<int>(8);std::weak_ptr<int>weak=image;
 auto rb=Readback::PrepareForRetiredProducer(Api{},queue,H<VkDevice>(1),H<VkQueue>(2),3,
  props,image,H<VkImage>(8),16,16,1024);assert(rb&&!submits&&live==4);
 auto waiter=std::make_shared<Waiter>();auto prep=Q::Prepare(waiter);auto producer=prep.Producer();
 auto wrapped=Wrapped::Create(producer,rb,image);image.reset();assert(wrapped&&!weak.expired());
 std::atomic<bool>complete{};
 std::thread cpu([&]{assert(wrapped->ConsumeAfterRetirement(nullptr,[](void*,auto data)noexcept{
  assert(!inflight&&data.data()==backing.data()&&data.size()==1024);
  for(auto value:data)assert(value==0x39);return true;}));complete=true;});
 prep.Accept();until([&]{return waiter->entered.load();});
 assert(!complete&&!submits&&!waits&&!weak.expired()&&live==4);
 waiter->release=true;cpu.join();assert(complete&&submits==1&&waits==1&&waiter->waits==1);
 assert(wrapped->FreezeForDeviceClose()&&!live&&weak.expired());dead=true;
 assert(wrapped->ConsumeAfterRetirement(nullptr,[](void*,auto data)noexcept{
  assert(data.data()!=backing.data());for(auto v:data)assert(v==0x39);return true;}));
 wrapped.reset();rb.reset();assert(!live&&submits==1);dead=false;
}
'''
        vulkan.PendingRetileWiring.execute(self, source)

    def runtime_fixture(self):
        cpp = protected.ProtectedOutputIntegration().runtime_fixture()
        runtime = (BASE / 'runtime_api.cpp').read_text()
        header = (BASE / 'vulkan_presenter.h').read_text()

        additions = (include('gen5_queued_output_job.h') + 'namespace Lsx4::Ps5Desktop {\n' + extract.block(
            header, 'struct Gen5QueuedOutputRequest {') + ';\n' +
            next(line for line in header.splitlines() if line.startswith(
                'inline constexpr std::size_t Gen5MaxQueuedOutputs')) + '\n}\n')
        cpp = cpp.replace('using namespace Lsx4::Ps5Desktop;', additions +
                          'using namespace Lsx4::Ps5Desktop;', 1)


        topology_counter = next(line for line in runtime.splitlines()
                                if line.startswith('std::array<std::atomic<std::uint64_t>,11> g_gen5_output_topology_coverage'))
        cpp = cpp.replace('using Ps5OutputCoordinator=Coordinator;',
                          next(line for line in runtime.splitlines() if line.startswith(
                              'std::shared_ptr<Lsx4::Ps5Desktop::Gen5CanonicalPublicationWorkspace> g_ps5_queued_publication_workspace'))+
                          '\n'+topology_counter + '\n' + next(line for line in runtime.splitlines()
                          if line.startswith('std::array<std::atomic<std::uint64_t>,3> g_gen5_canonical_handoff_coverage')) +
                          '\nusing Ps5OutputCoordinator=Coordinator;', 1)
        methods = '\n'.join(extract.block(runtime, name) for name in (
            '    static bool CapturePrivateProducer(',
            '    static bool InheritPrivateProducer(',
            '    static Lsx4::Ps5Desktop::Gen5DeferOutputResult CommitQueuedOutputs('))
        cpp = cpp.replace('class GpuGuestMemoryContext{public:',
                          'class GpuGuestMemoryContext{public:\n' + methods, 1)


        cpp = cpp.replace('std::copy(bytes.begin(),bytes.end(),b.begin());return true;',
            'if(range.physical+b.size()>bytes.size())return false;'
            'std::copy_n(bytes.begin()+range.physical,b.size(),b.begin());return true;', 1)
        cpp = cpp.replace('bytes.assign(b.begin(),b.end());return true;',
            'if(range.physical+b.size()>bytes.size())return false;'
            'std::copy(b.begin(),b.end(),bytes.begin()+range.physical);return true;', 1)
        return cpp + WAIT + r'''
struct InactiveReadback {
 std::array<uint8_t,1088> data{};std::atomic<unsigned>activations{},downloads{};
 size_t LinearBytes()const noexcept{return data.size();}
 size_t OwnedBytes()const noexcept{return sizeof(*this);}
 bool ActivateAfterRetirement(bool retired)noexcept{assert(retired);++activations;return true;}
 bool ConsumeRetired(void*ctx,Gen5QueuedOutputSource::Consumer consume)noexcept{
  ++downloads;return consume(ctx,data);}
 bool FreezeForDeviceClose()noexcept{return true;}
};
using QSource=Gen5QueuedReadback<InactiveReadback>;
alignas(4096) std::array<uint8_t,16384>guest;
const auto base=reinterpret_cast<uint64_t>(guest.data());
void start(Model&model,decltype(&Model::Protect) protect=&Model::Protect){
 assert(g_ps5_gpu_outputs.Start(&model,protect,1<<20));
 g_runtime.mappings.value.address=base;
 assert(g_ps5_output_mappings.AddNewPrivate(base,guest.size(),7,4096));
 guest.fill(0x71);Gen5ProtectedCanonicalIo::bytes.assign(8192,0xa5);
}
'''

    def test_actual_runtime_captures_first_owner_and_arms_all_outputs_in_one_lock_epoch(self):
        self.execute(self.runtime_fixture() + r'''
int main(){Model model;start(model);GpuGuestMemoryContext context;
 auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);auto producer=p.Producer();
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});assert(plan);
 std::array<Gen5QueuedOutputRequest,2> requests;std::array<Gen5ProtectedOutputTicket,2>tickets;
 std::array<std::shared_ptr<InactiveReadback>,2>readbacks;
 for(unsigned i=0;i<2;++i){std::array<uint8_t,4096> initial{};
  assert(context.CapturePrivateProducer(&context,base+i*4096,initial,requests[i].producer));
  for(auto value:initial)assert(value==0x71);
  requests[i].plan=plan;readbacks[i]=std::make_shared<InactiveReadback>();readbacks[i]->data.fill(0x39+i);
  requests[i].source=QSource::Create(producer,readbacks[i],std::make_shared<int>(i));
 }
 assert(context.CommitQueuedOutputs(&context,requests,tickets)==Gen5DeferOutputResult::Protected);
 assert(tickets[0]&&tickets[1]&&tickets[0].mapping_owner==7&&tickets[1].mapping_owner==7);
 assert(model.count==2&&g_ps5_immutable_pages.calls==2&&!readbacks[0]->activations&&!readbacks[1]->activations);
 std::atomic<bool>entered{},observed{};
 std::thread cpu([&]{std::lock_guard lock{g_runtime.mutex};entered=true;
  assert(g_ps5_gpu_outputs.HandleCpuFault(base+9,true));observed=true;});
 until([&]{return entered.load();});p.Accept();until([&]{return waiter->entered.load();});
 assert(!observed&&!readbacks[0]->downloads&&!readbacks[1]->downloads);
 waiter->release=true;cpu.join();assert(observed);
 assert(g_ps5_gpu_outputs.ObserveVirtual(base+4096,4096));assert(waiter->waits==1);
 for(unsigned slot=0;slot<2;++slot)for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
  assert(Gen5ProtectedCanonicalIo::bytes[slot*4096+y*256+x]==(x<68?0x39+slot:0xa5));
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_stale_snapshot_receipt_is_fatal_not_new_owner_fallback(self):
        self.execute(self.runtime_fixture() + r'''
int main(){Model model;start(model);GpuGuestMemoryContext context;
 std::array<uint8_t,4096> initial{};Gen5QueuedOutputRequest request;
 assert(context.CapturePrivateProducer(&context,base,initial,request.producer));
 auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);
 request.plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 request.source=QSource::Create(p.Producer(),std::make_shared<InactiveReadback>(),std::make_shared<int>(1));
 const auto old_physical=request.producer.Range().physical_owner;
 g_ps5_output_mappings.Exclude(base,guest.size());g_ps5_output_mappings.Erase(base,guest.size());
 // Deliberately reuse even the registry cookie: private backing identity must
 // still reject old pixels. The NEW flush context is perfectly admitted.
 assert(g_ps5_output_mappings.AddNewPrivate(base,guest.size(),7,4096));
 GpuGuestMemoryContext later;Gen5ProtectedOutputTicket ticket;
 auto result=later.CommitQueuedOutputs(&later,{&request,1},{&ticket,1});
 assert(result==Gen5DeferOutputResult::Fatal&&!ticket&&!model.count);
 Gen5PrivateOutputMappings::ProducerReceipt replacement;
 assert(later.CapturePrivateProducer(&later,base,initial,replacement));
 assert(replacement.Range().physical_owner!=old_physical);
 assert(!g_ps5_immutable_pages.calls);for(auto v:Gen5ProtectedCanonicalIo::bytes)assert(v==0xa5);
 p.Reject();assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_batch_budget_refuses_before_first_gate_but_never_hides_later_stale_owner(self):
        self.execute(self.runtime_fixture()+r'''
int main(){Model model;start(model);GpuGuestMemoryContext context;
 auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);auto producer=p.Producer();
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});assert(plan);
 std::array<Gen5QueuedOutputRequest,2>requests;std::array<Gen5ProtectedOutputTicket,2>tickets;
 for(unsigned i=0;i<2;++i){std::array<uint8_t,4096>initial;
  assert(context.CapturePrivateProducer(&context,base+i*4096,initial,requests[i].producer));
  requests[i].plan=plan;requests[i].source=QSource::Create(producer,std::make_shared<InactiveReadback>(),std::make_shared<int>(i));
 }
 using Job=Gen5QueuedOutputJob<Ps5OutputCoordinator,Gen5ProtectedCanonicalIo::Receipt>;
 const auto each=Job::EstimateOwnedBytes(*plan,*requests[0].source);assert(each);
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
 assert(g_ps5_gpu_outputs.Start(&model,Model::Protect,2*each-1));
 assert(g_ps5_gpu_outputs.AvailableBytesForBatch()==2*each-1);
 assert(context.CommitQueuedOutputs(&context,requests,tickets)==Gen5DeferOutputResult::Fallback);
 assert(!model.count&&!g_ps5_immutable_pages.calls&&!tickets[0]&&!tickets[1]);
 assert(!g_ps5_gpu_outputs.Failed());
 assert(g_ps5_output_mappings.Expose(base+4096,1));
 assert(context.CommitQueuedOutputs(&context,requests,tickets)==Gen5DeferOutputResult::Fatal);
 assert(!model.count&&!g_ps5_immutable_pages.calls&&!tickets[0]&&!tickets[1]);
 p.Reject();assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_slot_pressure_refuses_entire_batch_before_first_gate(self):
        fixture=self.runtime_fixture().replace('alignas(4096) std::array<uint8_t,16384>guest;',
            'alignas(4096) std::array<uint8_t,32768>guest;')
        self.execute(fixture+r'''
int main(){Model model;start(model);g_runtime.mappings.value.bytes=guest.size();GpuGuestMemoryContext context;
 auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);auto producer=p.Producer();
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});assert(plan);
 std::array<Gen5QueuedOutputRequest,5>requests;std::array<Gen5ProtectedOutputTicket,5>tickets;
 for(unsigned i=0;i<5;++i){std::array<uint8_t,4096>initial;
  assert(context.CapturePrivateProducer(&context,base+i*4096,initial,requests[i].producer));
  requests[i].plan=plan;requests[i].source=QSource::Create(producer,std::make_shared<InactiveReadback>(),std::make_shared<int>(i));
 }
 // This fixture's ORIGINAL coordinator has only4 slots, despite ample bytes.
 assert(context.CommitQueuedOutputs(&context,requests,tickets)==Gen5DeferOutputResult::Fallback);
 assert(!model.count&&!g_ps5_immutable_pages.calls&&!g_ps5_gpu_outputs.Failed());
 for(const auto&t:tickets)assert(!t);
 p.Reject();assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_revisited_gpu_output_never_forces_old_download_or_cpu_snapshot(self):
        self.execute(self.runtime_fixture() + r'''
int main(){Model model;start(model);GpuGuestMemoryContext context;
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 auto waiter1=std::make_shared<Waiter>(),waiter2=std::make_shared<Waiter>();
 auto p1=Q::Prepare(waiter1),p2=Q::Prepare(waiter2);
 auto producer1=p1.Producer();
 auto rb1=std::make_shared<InactiveReadback>(),rb2=std::make_shared<InactiveReadback>();
 rb1->data.fill(0x39);rb2->data.fill(0x55);
 Gen5QueuedOutputRequest first,next;std::array<uint8_t,4096> initial;
 assert(context.CapturePrivateProducer(&context,base,initial,first.producer));
 first.plan=next.plan=plan;first.source=QSource::Create(p1.Producer(),rb1,std::make_shared<int>(1));
 next.source=QSource::Create(p2.Producer(),rb2,std::make_shared<int>(2));
 Gen5ProtectedOutputTicket old_ticket,new_ticket;
 assert(context.CommitQueuedOutputs(&context,{&first,1},{&old_ticket,1})==Gen5DeferOutputResult::Protected);
 p1.Accept(); // Still NOT retired; no fake source may download now.
 assert(context.InheritPrivateProducer(&context,old_ticket,next.producer));
 assert(next.producer.InitialGpuTicket().version==old_ticket.version);
 assert(!rb1->activations&&!rb1->downloads&&!waiter1->waits);
 assert(context.CommitQueuedOutputs(&context,{&next,1},{&new_ticket,1})==Gen5DeferOutputResult::Protected);
 assert(new_ticket.version!=old_ticket.version);
 assert(!context.CheckProtectedOutput(&context,old_ticket)&&context.CheckProtectedOutput(&context,new_ticket));
 waiter2->release=true;p2.Accept();assert(g_ps5_gpu_outputs.ObserveVirtual(base,4096));
 assert(rb2->downloads==1&&!rb1->downloads&&!waiter1->waits);
 for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
  assert(Gen5ProtectedCanonicalIo::bytes[y*256+x]==(x<68?0x55:0xa5));
 // The renderer's independent batch registry must ALSO retire the old accepted
 // producer/pinned input before reaping it. The replaced CPU job is NOT a fence.
 waiter1->release=true;assert(producer1->AwaitRetirement()&&waiter1->waits==1&&!rb1->downloads);
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_cpu_observation_invalidates_inherited_gpu_initial_state_before_commit(self):
        self.execute(self.runtime_fixture() + r'''
int main(){Model model;start(model);GpuGuestMemoryContext context;
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 auto waiter1=std::make_shared<Waiter>(),waiter2=std::make_shared<Waiter>();
 auto p1=Q::Prepare(waiter1),p2=Q::Prepare(waiter2);waiter1->release=true;
 auto rb=std::make_shared<InactiveReadback>();rb->data.fill(0x39);
 Gen5QueuedOutputRequest first,next;std::array<uint8_t,4096> initial;
 assert(context.CapturePrivateProducer(&context,base,initial,first.producer));first.plan=next.plan=plan;
 first.source=QSource::Create(p1.Producer(),rb,std::make_shared<int>(1));
 next.source=QSource::Create(p2.Producer(),std::make_shared<InactiveReadback>(),std::make_shared<int>(2));
 Gen5ProtectedOutputTicket old_ticket,new_ticket;
 assert(context.CommitQueuedOutputs(&context,{&first,1},{&old_ticket,1})==Gen5DeferOutputResult::Protected);p1.Accept();
 assert(context.InheritPrivateProducer(&context,old_ticket,next.producer));
 assert(g_ps5_gpu_outputs.ObserveVirtual(base,4096)); // CPU may now write newer canonical bytes.
 Gen5ProtectedCanonicalIo::bytes[4]=0x91;const auto before=model.count;
 assert(context.CommitQueuedOutputs(&context,{&next,1},{&new_ticket,1})==Gen5DeferOutputResult::Fatal);
 assert(!new_ticket&&model.count==before&&Gen5ProtectedCanonicalIo::bytes[4]==0x91);
 Gen5PrivateOutputMappings::ProducerReceipt refused;
 assert(!context.InheritPrivateProducer(&context,old_ticket,refused)&&!refused);
 p2.Reject();assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_partial_gate_failure_cannot_use_old_cpu_fallback(self):
        self.execute(self.runtime_fixture() + r'''
int main(){Model model;start(model,[](void*c,uint64_t a,size_t n,uint32_t rights)noexcept{
 if(a==base+4096&&!rights)return false;return Model::Protect(c,a,n,rights);
 });GpuGuestMemoryContext context;
 auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 std::array<Gen5QueuedOutputRequest,2> requests;std::array<Gen5ProtectedOutputTicket,2>tickets;
 for(unsigned i=0;i<2;++i){std::array<uint8_t,4096> initial{};
  assert(context.CapturePrivateProducer(&context,base+i*4096,initial,requests[i].producer));
  requests[i].plan=plan;requests[i].source=QSource::Create(p.Producer(),std::make_shared<InactiveReadback>(),std::make_shared<int>(i));
 }
 const auto result=context.CommitQueuedOutputs(&context,requests,tickets);
 assert(result==Gen5DeferOutputResult::Fatal&&tickets[0]&&!tickets[1]);
 p.Reject();assert(!g_ps5_gpu_outputs.ObserveVirtual(base,4096));
 assert(!waiter->waits&&!waiter->drains);for(auto v:Gen5ProtectedCanonicalIo::bytes)assert(v==0xa5);
 assert(!g_ps5_gpu_outputs.StopAfterGuestQuiescence());assert(g_ps5_gpu_outputs.AbandonAfterGuestQuiescence());
}
''')

    def test_actual_runtime_refuses_unknown_snapshot_rights_aliases_and_entire_batch_before_arm(self):
        self.execute(self.runtime_fixture() + r'''
int main(){Model model;start(model);GpuGuestMemoryContext context;
 auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);
 std::array<uint8_t,4096> initial{};Gen5PrivateOutputMappings::ProducerReceipt receipt;
 for(unsigned scenario=0;scenario<6;++scenario){
  g_ps5_outputs_admit=scenario!=0;g_runtime.shutdown_requested=scenario==1;
  context.admitted_generation_=scenario==2?6:7;
  g_runtime.mappings.value.protection=scenario==3?1:3;
  Snapshot snapshot;if(scenario==4){snapshot.ranges.push_back({base+1,std::vector<uint8_t>(1)});
   g_active_submit_resource_snapshot=&snapshot;}
  if(scenario==5)assert(g_ps5_output_mappings.Expose(base,1));
  assert(!context.CapturePrivateProducer(&context,base,initial,receipt)&&!receipt);
  g_active_submit_resource_snapshot=nullptr;
 }
 g_ps5_output_mappings.Exclude(base,guest.size());g_ps5_output_mappings.Erase(base,guest.size());
 assert(g_ps5_output_mappings.AddNewPrivate(base,guest.size(),7,4096));
 std::array<Gen5QueuedOutputRequest,2>requests;
 assert(context.CapturePrivateProducer(&context,base,initial,requests[0].producer));
 requests[0].plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 requests[0].source=QSource::Create(p.Producer(),std::make_shared<InactiveReadback>(),std::make_shared<int>(1));
 requests[1]=requests[0];std::array<Gen5ProtectedOutputTicket,2>tickets;
 assert(context.CommitQueuedOutputs(&context,requests,tickets)==Gen5DeferOutputResult::Fallback);
 assert(!model.count&&!g_ps5_immutable_pages.calls&&!tickets[0]&&!tickets[1]);
 requests[1].plan.reset();
 assert(context.CommitQueuedOutputs(&context,requests,tickets)==Gen5DeferOutputResult::Fallback&&!model.count);
 p.Reject();assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_headers_have_no_ps4_definitions(self):
        self.execute(include('gen5_queued_producer.h') + include('gen5_queued_output_job.h') +
                     include('gen5_queued_image_cache.h') +
                     include('gen5_private_output_mappings.h') + 'int main(){}\n')


if __name__ == '__main__':
    unittest.main()

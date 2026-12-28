"""Production private-map admission + immutable-image ownership, no game launches."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_gpu_output_authority_execution as authority

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'src/executor/ps5_desktop'
def include(name):
    return '#include "' + (BASE/name).as_posix() + '"\n'

class ProtectedOutputIntegration(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_actual_final_release_defer_fallback_fatal_and_readonly_image_handoff(self):
        from tests import test_ps5_joint_publication_wiring_execution as joint
        fixture=joint.JointPublicationWiring()
        code=fixture.publisher_fixture().replace('address==1000','address==0x10000')
        fixture.execute(code+r'''
unsigned defer_calls{};Gen5DeferOutputResult requested;std::vector<uint8_t>captured;
Gen5DeferOutputResult defer(void*,uint64_t address,std::shared_ptr<const Gen5CanonicalImageUpdate>plan,
 std::span<const uint8_t>linear,Gen5ProtectedOutputTicket&ticket){
 assert(retired&&!inflight&&address==0x10000&&plan&&linear.size()==linear_color.size());
 ++defer_calls;if(requested==Gen5DeferOutputResult::Protected){captured.assign(linear.begin(),linear.end());
  ticket={reinterpret_cast<void*>(1),1,address,plan->Geometry().guest_bytes,7};}return requested;
}
bool validate(void*,const Gen5ProtectedOutputTicket&t){return t.version==1;}
int main(){
 g_driver_dispatch.vkDestroyImageView=vkDestroyImageView;g_driver_dispatch.vkDestroyImage=vkDestroyImage;
 g_driver_dispatch.vkFreeMemory=vkFreeMemory;
 for(unsigned scenario=0;scenario<8;++scenario){
  Presenter p;p.wait_semaphores=timeline_wait;p.pending_retile_diagnostic=false;
  p.joint_publication_diagnostic=false;p.protected_output=scenario!=1;
  p.render_capture=scenario==6;canonical_hook=nullptr;defer_hook=defer;validate_hook=validate;
  requested=scenario==2?Gen5DeferOutputResult::Fallback:scenario==3?Gen5DeferOutputResult::Fatal:Gen5DeferOutputResult::Protected;
  expected_owners=0;mode=scenario==4?50:41;drain_results.clear();drain_index=0;
  next_id=1;creates=submits=dispatches=color_cpu=read_count=write_count=htile_count=defer_calls=0;
  owners=cache_returns=buffer_returns=allocates=maps=binds=fence_creates=cb_creates=begins=ends=pools=sets=waits=queue_idles=0;
  inflight=retired=false;for(auto&op:ops)op.clear();for(auto&a:allocations)a.clear();
  g_pending_colors={};auto&pending=g_pending_colors;pending.active=pending.dirty=true;pending.device=p.device;
  pending.mask=1;pending.width=pending.height=128;
  auto&c=pending.slots[0];c.address=0x10000;c.image=H<VkImage>(100);c.memory=H<VkDeviceMemory>(100);
  c.view=H<VkImageView>(100);c.allocation_bytes=65536;c.tile=27;c.element_bytes=4;c.guest_size=c.linear_size=65536;
  auto&created=c.sampled_creation;created.admitted=true;created.generation=1;
  created.image={VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,nullptr,0,VK_IMAGE_TYPE_2D,VK_FORMAT_R8G8B8A8_UNORM,
   {128,128,1},1,1,VK_SAMPLE_COUNT_1_BIT,VK_IMAGE_TILING_OPTIMAL,
   VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT,
   VK_SHARING_MODE_EXCLUSIVE,0,nullptr,VK_IMAGE_LAYOUT_UNDEFINED};
  created.view={VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,nullptr,0,c.image,VK_IMAGE_VIEW_TYPE_2D,
   VK_FORMAT_R8G8B8A8_UNORM,{VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY,
   VK_COMPONENT_SWIZZLE_IDENTITY,VK_COMPONENT_SWIZZLE_IDENTITY},{VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1}};
  if(scenario==5)created.image.usage&=~VK_IMAGE_USAGE_SAMPLED_BIT;
  linear_color.assign(65536,0x39);fresh_color.assign(65536,0xa5);published_color.clear();captured.clear();
  Gen5PublishedColorSources sources;bool witness{};
  auto ok=PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness,true,scenario==7?nullptr:&sources);
  if(scenario==0){
   assert(ok&&witness&&sources.protected_mask==1&&!sources.sources[0]&&defer_calls==1);
   assert(!c.image&&!c.memory&&!c.view&&!c.allocation_bytes&&!pending.dirty&&pending.publishes==0);
   assert(captured==linear_color&&published_color.empty()&&!read_count&&!write_count);
   Gen5PublishedSampledKey key;assert(TryMakeGen5PublishedSampledShapeKey(
     {0x10000,128,128,27,4,VK_FORMAT_R8G8B8A8_UNORM,65536,65536},key));
   auto pin=p.protected_sampled_images.Find(key,1,[](auto&t){return t.version==1;});assert(pin);
   assert(pin->ResourceValue().image==H<VkImage>(100)&&pin->ResourceValue().retired_layout==VK_IMAGE_LAYOUT_GENERAL);
   p.protected_sampled_images.ClearLookup();assert(pin->ResourceValue().image);pin.reset();
  }else if(scenario==3||scenario==4){
   assert(!ok&&!witness&&pending.dirty&&!sources.protected_mask&&!write_count);
   assert(c.image&&defer_calls==unsigned(scenario==3)&&p.permanently_failed==(scenario==3));
  }else{
   assert(ok&&witness&&!sources.protected_mask&&pending.publishes==1&&write_count==1&&read_count==1);
   assert(c.image&&defer_calls==unsigned(scenario==2));
   auto expected=fresh_color;assert(TransformGen5GuestImage(false,linear_color,expected,27,128,128,4,true));
   assert(published_color==expected);
  }
 }
}
''')

    def test_private_mapping_exposure_owner_reuse_partial_mutation_and_bounds(self):
        self.execute(authority.PREAMBLE + include('gen5_private_output_mappings.h') + r'''
int main(){
 using M=Lsx4::Ps5Desktop::Gen5PrivateOutputMappings;M m;
 assert(!m.AddNewPrivate(A,8191,7,4096));assert(!m.AddNewPrivate(A+1,8192,7,4096));
 assert(!m.AddNewPrivate(A,8192,0,4096));assert(!m.AddNewPrivate(A,8192,7,8192));
 assert(m.AddNewPrivate(A,16384,7,4096));auto pin=m.Find(A+4096,8192,7);assert(pin);
 assert(!m.Find(A,4096,8)&&!m.Find(A-1,8192,7)&&!m.Find(A+12288,8192,7));
 assert(!m.AddNewPrivate(A+4096,4096,8,4096));
 assert(m.AddNewPrivate(B,8192,8,4096));
 assert(m.Expose(B,4));assert(!m.Find(B,4096,8));assert(m.Find(B+4096,4096,8));
 assert(m.Expose(B+1,4));assert(!m.Find(B,4096,8));assert(m.Find(B+4096,4096,8));
 assert(!m.Exclude(A-8192,8192));assert(m.Find(A,4096,7));
 assert(m.Exclude(A+4096,1));assert(!m.Find(A,4096,7));assert(m.Find(B+4096,4096,8));
 auto physical=pin->view.physical_owner;m.Erase(A+4096,1);assert(!pin->admitted);
 assert(m.AddNewPrivate(A,16384,9,4096));assert(!m.Find(A,8192,7));
 assert(m.Find(A,8192,9)->view.physical_owner!=physical);
 assert(!m.Find(UINT64_MAX-2,8,9));m.ExcludeAll();assert(!m.Find(B,8192,8));
 m.ClearAfterQuiescence();assert(!m.Find(A,8192,9));
}
''')

    def test_gpu_only_cache_requires_fresh_ticket_and_pins_survive_lookup_replacement(self):
        self.execute(authority.PREAMBLE + include('gen5_protected_sampled_cache.h') + r'''
using namespace Lsx4::Ps5Desktop;
unsigned destroys{};struct Resource{unsigned id{};};
struct Delete{void operator()(Resource&r)const noexcept{assert(r.id);++destroys;r={};}};
using Cache=Gen5ProtectedSampledCache<unsigned,Resource,Delete,2>;
int main(){Cache c;unsigned checks{};
 assert(!c.Reserve(1,0,16,{}));assert(!c.Reserve(1,1,Cache::MaxBytes+1,{}));
 auto reserved=c.Reserve(1,7,16,{});assert(reserved);Resource image{41};
 Gen5ProtectedOutputTicket t{reinterpret_cast<void*>(A),1,A,8192,7};
 c.Adopt(std::move(reserved),image,t);assert(!image.id);
 auto validate=[&](auto&candidate){++checks;return candidate.version==1;};
 assert(!c.Find(1,8,validate)&&!checks);auto pin=c.Find(1,7,validate);assert(pin&&checks==1);
 assert(pin->ResourceValue().id==41&&pin->AllocationBytes()==16);
 auto second=c.Reserve(2,7,16,{});Resource other{42};c.Adopt(std::move(second),other,t);
 assert(!c.Reserve(3,7,16,{})); // draw pin/live-owner budget, not lookup size
 c.ClearLookup();assert(destroys==1&&pin->ResourceValue().id==41);
 auto third=c.Reserve(3,7,16,{});Resource fresh{43};t.version=2;c.Adopt(std::move(third),fresh,t);
 assert(!c.Find(3,7,validate));assert(destroys==2);pin.reset();assert(destroys==3);
 auto unused=c.Reserve(4,7,16,{});unused.reset();assert(destroys==3);
}
''')

    def runtime_fixture(self):
        src=(BASE/'runtime_api.cpp').read_text()
        context=support.block(src,'class GpuGuestMemoryContext {')
        methods='\n'.join(support.block(context,n) for n in (
            '    static bool ProtectedOutputSnapshotOverlap(',
            '    static Lsx4::Ps5Desktop::Gen5DeferOutputResult DeferRetiredOutput(',
            '    static Lsx4::Ps5Desktop::Gen5DeferOutputResult DeferGpuOutput(',
            '    static bool CheckProtectedOutput(', '    bool Owns('))
        code=authority.GpuOutputAuthority().coordinator_source()
        code+=include('gen5_private_output_mappings.h')+include('gen5_protected_output_ticket.h')
        code+=include('gen5_retired_output_job.h')+include('gen5_command_job.h')
        code+=include('gen5_deferred_output_job.h')
        return code+r'''
using namespace Lsx4::Ps5Desktop;
// Transfer seam only. The real Linux permission override has separate native
// fault coverage; here the production adapter and concrete job execute intact.
namespace Lsx4::Ps5Desktop {
class Gen5ProtectedCanonicalIo {
public:
 struct Receipt{Gate::Range range;std::shared_ptr<const void> pin;
  auto&Range()const{return range;}
  bool Read(std::span<uint8_t>b)const{std::copy(bytes.begin(),bytes.end(),b.begin());return true;}
  bool Write(std::span<const uint8_t>b)const{bytes.assign(b.begin(),b.end());return true;}
 };
 static inline std::vector<uint8_t>bytes=std::vector<uint8_t>(8192,0xa5);
 static std::shared_ptr<const Receipt> AdmitPrivate(const std::shared_ptr<Gen5ProtectedCanonicalIo>&,
   Gate::Range r,std::shared_ptr<const void>p){return std::make_shared<Receipt>(Receipt{r,p});}
};
}
using Ps5OutputCoordinator=Coordinator;Ps5OutputCoordinator g_ps5_gpu_outputs;
Gen5PrivateOutputMappings g_ps5_output_mappings;
std::shared_ptr<Gen5ProtectedCanonicalIo>g_ps5_output_io=std::make_shared<Gen5ProtectedCanonicalIo>();
std::atomic<bool>g_ps5_outputs_started{true};bool g_ps5_outputs_admit=true;
struct RegisteredMapping{uint64_t address=A,bytes=16384,owner_token=7;unsigned protection=3;};
struct Registry{RegisteredMapping value;const RegisteredMapping*Find(uint64_t a,uint64_t n,unsigned p){
 return (value.protection&p)==p&&a>=value.address&&n<=value.bytes&&a-value.address<=value.bytes-n?&value:nullptr;}};
struct Runtime{std::mutex mutex;Registry mappings;std::atomic<bool>shutdown_requested{};}g_runtime;
struct Snapshot{struct Range{uint64_t address;std::vector<uint8_t>bytes;};std::vector<Range>ranges;};
Snapshot*g_active_submit_resource_snapshot{};
size_t HostPageSize(){return 4096;}
struct WatchHandoff{bool ok=true;unsigned calls{};
 bool RelinquishVirtual(uint64_t,size_t){++calls;return ok;}}g_ps5_immutable_pages;
''' + support.block(src, 'void Ps5TrackFreshPrivateOutputRegionLocked(') + r'''
class GpuGuestMemoryContext{public:
 static inline std::mutex copy_mutex_;uint64_t admitted_generation_=7;
'''+methods+r'''
};
'''

    def test_actual_runtime_defer_admission_snapshots_cpu_publication_and_aba(self):
        self.execute(self.runtime_fixture()+r'''
int main(){Model model;assert(g_ps5_gpu_outputs.Start(&model,Model::Protect,1<<20));
 assert(g_ps5_output_mappings.AddNewPrivate(A,16384,7,4096));
 GpuGuestMemoryContext context;auto plan=Gen5CanonicalImageUpdate::Create({0,63,32,4,8192,8064});assert(plan);
 std::vector<uint8_t>linear(8064,0x37);Gen5ProtectedOutputTicket ticket;
 const auto attempt=[&]{return context.DeferRetiredOutput(&context,A,plan,linear,ticket);};
 for(unsigned scenario=0;scenario<8;++scenario){
  g_ps5_outputs_admit=scenario!=0;g_runtime.shutdown_requested=scenario==1;
  context.admitted_generation_=scenario==2?0:scenario==3?6:7;
  g_runtime.mappings.value.protection=scenario==4?1:3;
  g_runtime.mappings.value.owner_token=scenario==5?8:7;
  Snapshot snapshot;Gen5CommandJob job;job.address=A+4096;job.words.resize(1);
  if(scenario==6){snapshot.ranges.push_back({A+4096,std::vector<uint8_t>(4)});g_active_submit_resource_snapshot=&snapshot;}
  if(scenario==7)g_active_gen5_command_job=&job;
  assert(attempt()==Gen5DeferOutputResult::Fallback&&!ticket&&model.count==0);
  g_active_submit_resource_snapshot=nullptr;g_active_gen5_command_job=nullptr;
 }
 g_ps5_immutable_pages.ok=false;
 assert(attempt()==Gen5DeferOutputResult::Fatal&&!ticket&&model.count==0);
 g_ps5_immutable_pages.ok=true;
 assert(attempt()==Gen5DeferOutputResult::Protected&&ticket);assert(context.CheckProtectedOutput(&context,ticket));
 linear.assign(linear.size(),0xff); // captured private readback, never borrowed
 g_runtime.mappings.value.owner_token=8;assert(!context.CheckProtectedOutput(&context,ticket));
 g_runtime.mappings.value.owner_token=7;assert(context.CheckProtectedOutput(&context,ticket));
 assert(g_ps5_gpu_outputs.ObserveVirtual(A,8192));assert(!context.CheckProtectedOutput(&context,ticket));
 for(unsigned y=0;y<32;++y)for(unsigned x=0;x<256;++x)
  assert(Gen5ProtectedCanonicalIo::bytes[y*256+x]==(x<252?0x37:0xa5));
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_lazy_source_no_download_before_observer_and_replacement(self):
        self.execute(self.runtime_fixture()+r'''
struct Source:Gen5DeferredOutputSource{
 unsigned*downloads;uint8_t value;
 size_t LinearBytes()const noexcept override{return 8064;}
 size_t OwnedBytes()const noexcept override{return 8064;}
 bool ReadRetired(std::span<uint8_t>out)noexcept override{
  ++*downloads;assert(out.size()==8064);std::fill(out.begin(),out.end(),value);return true;
 }
};
int main(){Model model;assert(g_ps5_gpu_outputs.Start(&model,Model::Protect,1<<20));
 assert(g_ps5_output_mappings.AddNewPrivate(A,16384,7,4096));GpuGuestMemoryContext context;
 auto plan=Gen5CanonicalImageUpdate::Create({0,63,32,4,8192,8064});assert(plan);
 unsigned downloads{};auto source=std::make_shared<Source>();source->downloads=&downloads;source->value=0x37;
 Gen5ProtectedOutputTicket first,latest;
 g_runtime.mappings.value.owner_token=8;
 assert(context.DeferGpuOutput(&context,A,plan,source,first)==Gen5DeferOutputResult::Fallback&&!downloads);
 g_runtime.mappings.value.owner_token=7;
 Snapshot snapshot;snapshot.ranges.push_back({A+4,std::vector<uint8_t>(4)});g_active_submit_resource_snapshot=&snapshot;
 assert(context.DeferGpuOutput(&context,A,plan,source,first)==Gen5DeferOutputResult::Fallback&&!downloads);
 g_active_submit_resource_snapshot=nullptr;
 assert(context.DeferGpuOutput(&context,A,plan,source,first)==Gen5DeferOutputResult::Protected&&!downloads);
 source=std::make_shared<Source>();source->downloads=&downloads;source->value=0x69;
 const auto protects=model.count;
 assert(context.DeferGpuOutput(&context,A,plan,source,latest)==Gen5DeferOutputResult::Protected&&!downloads);
 assert(model.count==protects&&!context.CheckProtectedOutput(&context,first)&&context.CheckProtectedOutput(&context,latest));
 for(auto v:Gen5ProtectedCanonicalIo::bytes)assert(v==0xa5);
 {const std::lock_guard renderer_observer_copy{GpuGuestMemoryContext::copy_mutex_};
  const std::lock_guard renderer_observer_runtime{g_runtime.mutex};
  assert(g_ps5_gpu_outputs.ObserveVirtual(A,8192));}
 assert(downloads==1);
 for(unsigned y=0;y<32;++y)for(unsigned x=0;x<256;++x)
  assert(Gen5ProtectedCanonicalIo::bytes[y*256+x]==(x<252?0x69:0xa5));
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_fresh_allocator_coverage_and_exact_rw_owner_admission(self):
        self.execute(self.runtime_fixture()+r'''
int main(){
 for(unsigned prot:{0u,1u,4u,5u,7u}){
  Ps5TrackFreshPrivateOutputRegionLocked(A,16384,prot);
  assert(!g_ps5_output_mappings.Find(A,4096,7));
 }
 g_ps5_outputs_admit=false;Ps5TrackFreshPrivateOutputRegionLocked(A,16384,3);
 assert(!g_ps5_output_mappings.Find(A,4096,7));g_ps5_outputs_admit=true;
 g_runtime.mappings.value.protection=7;Ps5TrackFreshPrivateOutputRegionLocked(A,16384,3);
 assert(!g_ps5_output_mappings.Find(A,4096,7));g_runtime.mappings.value.protection=3;
 Ps5TrackFreshPrivateOutputRegionLocked(A,16385,3);assert(!g_ps5_output_mappings.Find(A,4096,7));
 Ps5TrackFreshPrivateOutputRegionLocked(A,16384,3);assert(g_ps5_output_mappings.Find(A,4096,7));
 assert(!g_ps5_output_mappings.Find(A,4096,8));
}
''')
        src=(BASE/'runtime_api.cpp').read_text()
        for name in ('bool TryAllocateLibcHeap(', 'bool TryReserveVirtualRange(',
                     'bool TryMapFlexibleMemory(', 'bool TryMapDirectMemory('):

            body=support.block(src[src.rindex(name):],name)
            self.assertEqual(body.count('Ps5TrackFreshPrivateOutputRegionLocked('),1,name)
            hook=body.index('Ps5TrackFreshPrivateOutputRegionLocked(')
            self.assertLess(body.index('AllocateLowGuestRegionLocked('),hook)
            self.assertLess(body.index('RegisterMappingLocked('),hook)
            if name!='bool TryAllocateLibcHeap(':
                self.assertLess(body.index('GuestWriteU64Locked('),hook)
                self.assertLess(body.index('owned_guest_mappings.push_back'),hook)
        self.assertNotIn('Ps5TrackFreshPrivateOutputRegionLocked',support.block(src,'bool RegisterMappingLocked('))
        unmap=src[src.index('const auto found = std::ranges::find(\n                    g_runtime.owned_guest_mappings'):]
        self.assertLess(unmap.index('Ps5OutputBeforeMutationLocked'),unmap.index('owned_guest_mappings.erase'))
        self.assertLess(unmap.index('Ps5OutputBeforeMutationLocked'),unmap.index('munmap('))

    def test_actual_runtime_replaces_protected_complete_image_without_cpu_exposure(self):
        self.execute(self.runtime_fixture()+r'''
int main(){Model model;assert(g_ps5_gpu_outputs.Start(&model,Model::Protect,1<<20));
 assert(g_ps5_output_mappings.AddNewPrivate(A,16384,7,4096));GpuGuestMemoryContext context;
 auto plan=Gen5CanonicalImageUpdate::Create({0,63,32,4,8192,8064});assert(plan);
 std::vector<uint8_t>linear(8064,0x37);Gen5ProtectedOutputTicket first,latest;
 assert(context.DeferRetiredOutput(&context,A,plan,linear,first)==Gen5DeferOutputResult::Protected);
 const auto protects=model.count;linear.assign(8064,0x69);
 assert(context.DeferRetiredOutput(&context,A,plan,linear,latest)==Gen5DeferOutputResult::Protected);
 assert(model.count==protects&&!context.CheckProtectedOutput(&context,first)&&context.CheckProtectedOutput(&context,latest));
 for(auto v:Gen5ProtectedCanonicalIo::bytes)assert(v==0xa5);
 assert(g_ps5_gpu_outputs.ObserveVirtual(A,8192));
 for(unsigned y=0;y<32;++y)for(unsigned x=0;x<256;++x)
  assert(Gen5ProtectedCanonicalIo::bytes[y*256+x]==(x<252?0x69:0xa5));
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

if __name__ == '__main__':
    unittest.main()

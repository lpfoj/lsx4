"""Actual canonical publication: geometry oracle, runtime leases, publisher failures.

No phone launches. The plan is address metadata, never physical-memory authority.
"""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_pending_retile_publication_execution as oracle

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/gen5_canonical_image_update.h'
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
RUNTIME = ROOT / 'src/executor/ps5_desktop/runtime_api.cpp'
PREAMBLE = '#include "' + HEADER.as_posix() + '"\n' + oracle.PREAMBLE


class CanonicalImageUpdate(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_actual_publisher_direct_outputs_retirement_capture_and_refusal_fallback(self):
        from tests import test_ps5_joint_publication_wiring_execution as joint
        fixture = joint.JointPublicationWiring()
        fixture.execute(fixture.publisher_fixture() + r'''
unsigned direct_calls=0;bool refuse=false;
bool direct(void*,uint64_t address,const Gen5CanonicalImageUpdate&p,std::span<const uint8_t>linear,
 std::span<uint8_t>snapshot,Gen5CanonicalImageUpdate::Split split){
 assert(retired&&!inflight&&owners==0);++direct_calls;if(refuse)return false;
 auto&fresh=address==1000?fresh_color:fresh_depth;
 auto&output=address==1000?published_color:published_depth;
 output=fresh;assert(p.ValidSpans(linear,output));p.ApplyAdmitted(linear,output,split);
 if(!snapshot.empty()){assert(snapshot.size()==output.size());std::memcpy(snapshot.data(),output.data(),output.size());}
 return true;
}
int main(){
 for(unsigned scenario=0;scenario<9;++scenario){
  Presenter p;p.wait_semaphores=timeline_wait;p.pending_retile_diagnostic=false;
  p.joint_publication_diagnostic=false;p.draw_resource_recycling=true;p.canonical_image_update=true;
  canonical_hook=scenario==1?nullptr:direct;refuse=scenario==2;direct_calls=0;
  expected_owners=0;mode=scenario==3?50:scenario==4?52:scenario==5?54:41;
  if(mode==52)drain_results={VK_SUCCESS};else drain_results.clear();drain_index=0;
  next_id=1;creates=submits=dispatches=color_cpu=read_count=write_count=htile_count=0;
  owners=cache_returns=buffer_returns=allocates=maps=binds=fence_creates=cb_creates=begins=ends=pools=sets=waits=queue_idles=0;
  inflight=retired=false;for(auto&op:ops)op.clear();for(auto&a:allocations)a.clear();
  if(scenario==6)p.canonical_image_update=false;
  g_pending_colors={};auto&pending=g_pending_colors;pending.active=pending.dirty=true;pending.device=p.device;
  pending.mask=1;pending.width=640;pending.height=360;
  auto&c=pending.slots[0];c.address=1000;c.image=H<VkImage>(100);c.tile=27;c.element_bytes=4;
  c.linear_size=640*360*4;c.guest_size=Gen5GuestImageStorageBytes(640,360,27,4);c.sampled_creation.admitted=true;
  pending.depth=true;pending.depth_image.image=H<VkImage>(101);pending.depth_aspect=VK_IMAGE_ASPECT_DEPTH_BIT;
  pending.depth_addresses[0]=2000;pending.depth_tiles[0]=24;pending.depth_bytes[0]=4;pending.depth_publish[0]=true;
  pending.depth_linear_sizes[0]=c.linear_size;pending.depth_guest_sizes[0]=Gen5GuestImageStorageBytes(640,360,24,4);
  linear_color.resize(c.linear_size);linear_depth.resize(c.linear_size);fresh_color.resize(c.guest_size);
  fresh_depth.resize(pending.depth_guest_sizes[0]);
  for(size_t i=0;i<linear_color.size();++i){linear_color[i]=uint8_t(i*31u);linear_depth[i]=uint8_t(i*71u);}
  for(size_t i=0;i<fresh_color.size();++i)fresh_color[i]=uint8_t(i*5u);
  for(size_t i=0;i<fresh_depth.size();++i)fresh_depth[i]=uint8_t(i*9u);
  // Opaque/unrecognized callbacks cannot access direct canonical writes.
  auto alternate_read=+[](void*c,uint64_t a,void*o,size_t n){return read(c,a,o,n);};
  auto alternate_write=+[](void*c,uint64_t a,const void*i,size_t n){return write(c,a,i,n);};
  Gen5PublishedColorSources sources;bool witness=true;
  auto ok=PublishGen5PendingColorsLocked(p,scenario==7?alternate_read:read,
      scenario==8?alternate_write:write,nullptr,&witness,true,&sources);
  bool failed=scenario>=3&&scenario<=5;assert(ok==!failed&&witness==!failed&&!inflight);
  if(failed){assert(!direct_calls&&!p.canonical_image_stats.outputs&&pending.dirty);continue;}
  auto expected=fresh_color;assert(TransformGen5GuestImage(false,linear_color,expected,27,640,360,4,true));
  assert(published_color==expected&&sources.sources[0]&&sources.sizes[0]==expected.size());
  assert(std::memcmp(sources.sources[0].get(),expected.data(),expected.size())==0);
  expected=fresh_depth;assert(TransformGen5GuestImage(false,linear_depth,expected,24,640,360,4,true));
  assert(published_depth==expected);
  if(scenario==0){assert(direct_calls==2&&read_count==0&&write_count==0);
   assert(p.canonical_image_stats.outputs==2&&p.canonical_image_stats.active_bytes==2*c.linear_size);
   assert(p.canonical_image_stats.avoided_copy_bytes==2*(c.guest_size+pending.depth_guest_sizes[0]));}
  else {assert(read_count==2&&write_count==2&&!p.canonical_image_stats.outputs);
   assert(direct_calls==(scenario==2?2:0));}
  p.retired_graphics_commands.Clear(DestroyGen5RetiredCommands);
  p.retired_publication_buffers.Clear([&](auto&b){DestroyGen5PublicationBuffer(p,b);});
 }
}
''')

    def test_actual_old_converter_complete_active_and_padding_oracle(self):
        text = SOURCE.read_text()
        functions = '\n'.join(support.block(text, name) for name in (
            'bool GetGen5SwizzlePattern(', 'std::size_t Gen5GuestImageStorageBytes(',
            'bool TransformGen5GuestImage('))
        self.execute(PREAMBLE + functions + r'''
unsigned split_calls=0;
void split(unsigned count,unsigned granule,void*ctx,void(*body)(void*,unsigned,unsigned)){
 ++split_calls;unsigned boundary=(count/2/granule)*granule;
 // Reverse-order shares, synchronous and macro-block disjoint.
 body(ctx,boundary,count);body(ctx,0,boundary);
}
int main(){
 unsigned cases=0;Gen5CanonicalImageUpdateCache cache;
 for(unsigned mode:{0u,24u,27u})for(unsigned b:{1u,2u,4u,8u,16u})
 for(auto size:{std::pair{1u,1u},std::pair{7u,13u},std::pair{127u,129u},
               std::pair{256u,256u},std::pair{960u,540u},std::pair{960u,544u}}){
  auto[w,h]=size;size_t bytes=Gen5GuestImageStorageBytes(w,h,mode,b),linear=size_t(w)*h*b;
  Gen5CanonicalImageUpdate::Shape shape{mode,w,h,b,bytes,linear};
  auto p=cache.Find(shape);assert(p&&cache.Find(shape)==p);
  std::vector<uint8_t>src(linear+2),old(bytes+2),actual(bytes+2);
  for(size_t i=0;i<src.size();++i)src[i]=uint8_t(i*53u^(i>>9)^cases);
  for(size_t i=0;i<old.size();++i)old[i]=uint8_t(i*17u+cases*31);
  actual=old;
  std::span<const uint8_t>source{src.data()+1,linear};
  std::span<uint8_t>expected{old.data()+1,bytes},destination{actual.data()+1,bytes};
  assert(TransformGen5GuestImage(false,source,expected,mode,w,h,b,true,0,false,false,false));
  assert(p->ValidSpans(source,destination));
  p->ApplyAdmitted(source,destination,split);
  assert(actual==old); // Includes every padding byte and outside sentinels.
  assert(!p->ValidSpans({source.data(),linear-1},destination));
  assert(!p->ValidSpans(source,{destination.data(),bytes-1}));
  assert(!p->ValidSpans({destination.data(),linear},destination));
  assert(!p->ValidSpans({reinterpret_cast<const uint8_t*>(UINTPTR_MAX-linear+1),linear},destination));
  ++cases;
 }
 assert(cases==90&&split_calls);
 auto invalid=Gen5CanonicalImageUpdate::Shape{27,960,540,4,2097152,960*540*4};
 assert(!Gen5CanonicalImageUpdate::Create(invalid));
 invalid={27,1,1,3,65536,3};assert(!Gen5CanonicalImageUpdate::Create(invalid));
 invalid={27,0,1,4,65536,0};assert(!Gen5CanonicalImageUpdate::Create(invalid));
 invalid={27,16385,1,4,65536,16385*4};assert(!Gen5CanonicalImageUpdate::Create(invalid));
 invalid={27,16384,16384,4,size_t(1)<<30,size_t(1)<<30};assert(!Gen5CanonicalImageUpdate::Create(invalid));
 invalid={5,128,128,4,65536,65536};assert(!Gen5CanonicalImageUpdate::Create(invalid));
}
''')

    def test_actual_runtime_permissions_capture_aba_shutdown_and_copy_lifetime(self):
        context = support.block(RUNTIME.read_text(), 'class GpuGuestMemoryContext {')
        update = support.block(context, '    static bool UpdateCanonicalImage(')
        lease = support.block(context, '    class CopyLease {') + ';'
        owns = support.block(context, '    bool Owns(')
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n'+PREAMBLE + r'''
#include <atomic>
#include <mutex>
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2;
struct RegisteredMapping{uint64_t address{},size{},owner_token{};unsigned protection=3;};
unsigned begins{},ends{},copies{},observed{};bool lease_enabled=true;
struct GuestMappingRegistry{
 RegisteredMapping mapping;bool found=true;
 static void BeginCopy(){++begins;++copies;}
 static void EndCopy(){assert(copies);--copies;++ends;}
 const RegisteredMapping*Find(uint64_t a,size_t n,unsigned access){
  assert(access==3);return found&&(mapping.protection&access)==access&&a>=mapping.address&&
    n<=mapping.size&&a-mapping.address<=mapping.size-n?&mapping:nullptr;}
};
struct Runtime{std::mutex mutex;GuestMappingRegistry mappings;std::atomic<bool>shutdown_requested=false;}g_runtime;
namespace Lsx4::Ps5Desktop {bool Ps5TitleScopedDiagnosticEnabled(const char*){return true;}}
struct Outputs {
 unsigned observations{};bool active=true,ok=true;
 bool CurrentGpuVersionOverlaps(uint64_t,size_t){return active;}
 bool ObserveVirtual(uint64_t,size_t){++observations;assert(!copies);return ok;}
}g_ps5_gpu_outputs;
struct Immutable {
 unsigned releases{};bool ok=true;
 bool RelinquishVirtual(uint64_t,size_t){++releases;assert(!copies);return ok;}
}g_ps5_immutable_pages;
struct Snapshot{uint64_t address{};std::vector<uint8_t>bytes;
 std::span<const uint8_t>CapturedBytes(uint64_t a,size_t n){
  if(a<address||n>bytes.size()||a-address>bytes.size()-n)return {};
  return {bytes.data()+size_t(a-address),n};}};
Snapshot*g_active_submit_resource_snapshot=nullptr;
std::vector<uint8_t> observed_image;
void ObserveActiveSubmitWrite(uint64_t address,const void*bytes,size_t size){
 assert(bytes==reinterpret_cast<const void*>(address));
 assert(lease_enabled?copies==1:copies==0);++observed;
 assert(observed_image.size()==size);std::memcpy(observed_image.data(),bytes,size);
}
class GpuGuestMemoryContext{public:
 uint64_t admitted_generation_=7;
 static inline std::mutex copy_mutex_;
 static bool CopyLeaseEnabled(){return lease_enabled;}
''' + lease + owns + update + r'''
};
int main(){
 GpuGuestMemoryContext context;auto plan=Gen5CanonicalImageUpdate::Create({0,63,32,4,8192,8064});assert(plan);
 std::vector<uint8_t>guest(8192,0x94),source(8064,0x37),snapshot(8192),before;
 observed_image.resize(8192);uint64_t address=reinterpret_cast<uintptr_t>(guest.data());
 g_runtime.mappings.mapping={address,guest.size(),7,3};
 for(bool leased:{true,false}){
  lease_enabled=leased;std::fill(guest.begin(),guest.end(),0x94);
  assert(context.UpdateCanonicalImage(&context,address,*plan,source,snapshot,nullptr));
  assert(snapshot==guest&&snapshot==observed_image&&begins==ends&&!copies);
  for(unsigned y=0;y<32;++y)for(unsigned x=0;x<256;++x)assert(guest[y*256+x]==(x<252?0x37:0x94));
 }
 before=guest;auto calls=observed;
 auto refused=[&](void*ctx,uint64_t a,std::span<const uint8_t>s,std::span<uint8_t>out){
  assert(!context.UpdateCanonicalImage(ctx,a,*plan,s,out,nullptr));assert(guest==before&&observed==calls);};
 refused(nullptr,address,source,snapshot);refused(&context,0,source,snapshot);
 refused(&context,UINT64_MAX-1,source,snapshot);refused(&context,address+1,source,snapshot);
 refused(&context,address,{source.data(),source.size()-1},snapshot);
 refused(&context,address,source,{snapshot.data(),snapshot.size()-1});
 refused(&context,address,{guest.data(),source.size()},snapshot);
 refused(&context,address,source,guest);
 refused(&context,address,source,{const_cast<uint8_t*>(source.data()),8192});
 for(unsigned rights:{0u,1u,2u}){g_runtime.mappings.mapping.protection=rights;refused(&context,address,source,snapshot);}
 g_runtime.mappings.mapping.protection=3;
 for(unsigned owner:{0u,8u}){g_runtime.mappings.mapping.owner_token=owner;refused(&context,address,source,snapshot);}
 g_runtime.mappings.mapping.owner_token=7;context.admitted_generation_=0;refused(&context,address,source,snapshot);
 context.admitted_generation_=7;g_runtime.shutdown_requested=true;refused(&context,address,source,snapshot);
 g_runtime.shutdown_requested=false;
 Snapshot captured{address,guest};g_active_submit_resource_snapshot=&captured;refused(&context,address,source,snapshot);
 g_active_submit_resource_snapshot=nullptr;
 g_ps5_gpu_outputs.ok=false;refused(&context,address,source,snapshot);
 g_ps5_gpu_outputs.ok=true;g_ps5_immutable_pages.ok=false;refused(&context,address,source,snapshot);
 g_ps5_immutable_pages.ok=true;
 assert(context.UpdateCanonicalImage(&context,address,*plan,source,{},nullptr));
 assert(g_ps5_gpu_outputs.observations==5&&g_ps5_immutable_pages.releases==4);
 assert(begins==ends&&!copies&&observed==calls+1);
 assert(context.copy_mutex_.try_lock());context.copy_mutex_.unlock();
 assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock();
}
''')


if __name__ == '__main__':
    unittest.main()

"""Fresh admitted GPU uploads, not guessed equality of mutable guest memory."""
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_amm_immutable_page_watch_execution as watch
from tests import test_ps5_sampled_source_window_execution as window
from tests import test_ps5_sampled_source_window_adapter_execution as adapter

N=window.NATIVE
PRE='#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(N/'gen5_fresh_upload.h').as_posix()+'"\n#include <cassert>\n#include <cstring>\nusing namespace Lsx4::Ps5Desktop;\n'


class FreshUpload(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_dispatch_threshold_keeps_small_sources_on_original_cpu_cache(self):
        self.execute(PRE+r'''
int main(){
 static_assert(!Gen5FreshGpuSourceWorthDispatch(0));
 static_assert(!Gen5FreshGpuSourceWorthDispatch(4096));
 static_assert(!Gen5FreshGpuSourceWorthDispatch(1024*1024-1));
 static_assert(Gen5FreshGpuSourceWorthDispatch(1024*1024));
 static_assert(Gen5FreshGpuSourceWorthDispatch(4*1024*1024));
}
''')

    def runtime(self):
        body=support.block((N/'runtime_api.cpp').read_text(),'    static bool ReadSourceWindow(')
        code=window.SampledSourceWindow().runtime()
        code=code.replace('struct Coordinator{','bool gpu_parent_overlap{};\nstruct Coordinator{')
        code=code.replace('CurrentGpuVersionOverlaps(uint64_t,size_t)const{return false;}',
                          'CurrentGpuVersionOverlaps(uint64_t,size_t)const{return gpu_parent_overlap;}')
        code=code.replace('struct Capture:CapturedProofUnavailable{std::span<const uint8_t>CapturedBytes(uint64_t,size_t){return{};}};',r'''
struct Capture:CapturedProofUnavailable{std::array<uint8_t,32768>bytes{};
 std::span<const uint8_t>CapturedBytes(uint64_t a,size_t n){assert(a==base&&n==16384);return {bytes.data(),n};}};
''')
        code=code.replace('struct GpuGuestMemoryContext{',r'''
std::atomic<bool>copy_entered{},copy_release{true};
void*FreshCopy(void*d,const void*s,size_t n){copy_entered=true;
 while(!copy_release)std::this_thread::yield();return std::memcpy(d,s,n);}
struct GpuGuestMemoryContext{''')
        seam='};\nvoid begin(Model&m)'
        self.assertEqual(code.count(seam),1)
        return code.replace(seam,body.replace('std::memcpy(','FreshCopy(')+'\n'+seam,1)

    def test_protected_only_never_compares_dirty_or_exposed_input_and_off_is_original(self):
        self.execute(watch.PREAMBLE+r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;unsigned calls{};
 auto exact=[&](uint64_t a,std::span<const uint8_t>e){++calls;return !memcmp((void*)a,e.data(),e.size());};
 assert(w.CompareRegions(base,expected(16384),p,exact,true,true)==true&&calls==1);
 assert(w.CompareRegions(base,expected(16384),p,exact,true,true)==true&&calls==1);
 assert(w.HandleWriteFault(base+4096));auto protection=m.calls;
 assert(!w.CompareRegions(base,expected(16384),p,exact,true,true).has_value()&&calls==1);
 data[4097]=9;
 assert(!w.CompareRegions(base,expected(16384),p,exact,true,true).has_value()&&calls==1);
 assert(w.CompareRegions(base,expected(16384),p,exact,true,false)==false&&calls==2);
 assert(m.calls==protection&&w.Disable());}
''')

    def test_actual_runtime_mutable_sources_refuse_cache_without_a_hidden_full_compare(self):
        self.execute(self.runtime()+r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;Gen5MemoryContentProof p,q;
 fresh_upload_enabled=clean_epoch_enabled=true;
 assert(c.CompareRetained<true>(&c,base,expected(16384),p));
 auto slice=expected(16384).subspan(8192,4096);
 assert(c.CompareRetainedWindow<true>(&c,base,16384,8192,slice,q));
 assert(g_ps5_immutable_pages.HandleWriteFault(base));
 assert(g_ps5_immutable_pages.HandleWriteFault(base+8192));
 tracking=release_compare=true;auto count=comparisons.load();
 assert(!c.CompareRetained<true>(&c,base,expected(16384),p));
 assert(!c.CompareRetainedWindow<true>(&c,base,16384,8192,slice,q));
 assert(comparisons==count);
 hot=false;assert(!c.CompareRetained<true>(&c,base,expected(16384),p)&&comparisons==count);hot=true;
 fresh_upload_enabled=false;
 assert(c.CompareRetained<true>(&c,base,expected(16384),p)&&comparisons>count);
 assert(g_ps5_immutable_pages.Disable());fresh_upload_enabled=true;
 assert(!c.CompareRetained<true>(&c,base,expected(),p));}
''')

    def test_actual_window_read_full_parent_owner_gpu_overlap_capture_and_current_bytes(self):
        self.execute(self.runtime()+r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;std::array<uint8_t,4096>out;
 data[8193]=7;out.fill(0xd7);
 assert(c.ReadSourceWindow(&c,base,16384,8192,out.data(),out.size())&&out[1]==7);
 data[8193]=9;assert(c.ReadSourceWindow(&c,base,16384,8192,out.data(),out.size())&&out[1]==9);
 gpu_parent_overlap=true;out.fill(0xd7);
 assert(!c.ReadSourceWindow(&c,base,16384,8192,out.data(),out.size())&&out[1]==0xd7);
 gpu_parent_overlap=false;Capture cap;cap.bytes[8193]=12;g_active_submit_resource_snapshot=&cap;
 assert(c.ReadSourceWindow(&c,base,16384,8192,out.data(),out.size())&&out[1]==12);
 g_active_submit_resource_snapshot=nullptr;out.fill(0xd7);
 assert(!c.ReadSourceWindow(&c,base,16384,SIZE_MAX,out.data(),out.size()));
 assert(!c.ReadSourceWindow(&c,UINT64_MAX-1,16384,0,out.data(),out.size()));
 {std::lock_guard l(g_runtime.mutex);assert(g_runtime.mappings.EraseExact(base,data.size(),true));
  g_runtime.mappings.Insert({base+8192,4096,3,"slice-only-new-owner",true});}
 assert(!c.ReadSourceWindow(&c,base,16384,8192,out.data(),out.size())&&out[1]==0xd7);
 assert(g_ps5_immutable_pages.Disable());}
''')

    def test_actual_window_copy_lease_keeps_the_entire_parent_owned_until_copy_finishes(self):
        self.execute(self.runtime()+r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;std::array<uint8_t,4096>out{};
 copy_release=false;bool read{};
 std::thread reader([&]{read=c.ReadSourceWindow(&c,base,16384,8192,out.data(),out.size());});
 while(!copy_entered)std::this_thread::yield();
 std::atomic<bool>attempt{},done{};
 std::thread mutation([&]{std::lock_guard l(g_runtime.mutex);attempt=true;
  assert(g_runtime.mappings.EraseExact(base,data.size(),true));done=true;});
 while(!attempt)std::this_thread::yield();
 std::this_thread::sleep_for(std::chrono::milliseconds(20));assert(!done);
 copy_release=true;reader.join();mutation.join();assert(read&&done);
 assert(g_ps5_immutable_pages.Disable());}
''')

    def test_gpu_window_and_tail_tables_match_original_full_mip_cpu_uploader_every_byte(self):
        text=(N/'vulkan_presenter.cpp').read_text()
        funcs='\n'.join(support.block(text,n) for n in ('bool GetGen5SwizzlePattern(',
            'bool TransformGen5GuestImage(','bool UploadAgcSampledMipZero('))
        self.execute(PRE+'#include "'+(N/'agc_video_scanout.h').as_posix()+'"\n'+
            'inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}\n'
            'inline int __builtin_popcount(unsigned v){return std::popcount(v);}\n#undef LSX4_PS5_DESKTOP_PATH\n'+funcs+r'''
int main(){unsigned tested{},tails{};
 for(unsigned mode:{24u,27u})for(unsigned b:{1u,2u,4u,8u,16u})
 for(auto dims:{std::pair{32u,64u},std::pair{64u,48u},std::pair{128u,128u},std::pair{516u,259u}}){
  auto[w,h]=dims;if(size_t(w)*h*b<4096)continue;
  AgcSampledMipZero mip;if(!PlanAgcSampledMipZero(w,h,b,10,mode,mip))continue;
  Gen5FreshDetileShape s{mode,w,h,b,1,size_t(mip.total_bytes),size_t(w)*h*b,mip};
  Gen5FreshDetilePlan p;if(!MakeGen5FreshDetilePlan(s,p))continue;
  std::vector<uint8_t>parent(s.parent_bytes),ref(s.linear_bytes),actual(ref.size());
  for(size_t i=0;i<parent.size();++i)parent[i]=uint8_t(i*17+i/257);
  assert(UploadAgcSampledMipZero(mip,parent,ref,mode,w,h,b));
  for(unsigned i=0;i<actual.size();++i){auto a=Gen5DetileSourceByte(p.gpu,i);
   assert(a<p.bytes&&p.offset+a<parent.size());actual[i]=parent[p.offset+a];}
  assert(actual==ref);++tested;tails+=mip.x||mip.y;
  assert(MakeGen5GpuDetileDispatch(p.gpu,{65535,65535,65535},true));
  s.parent_bytes--;assert(!MakeGen5FreshDetilePlan(s,p));
 }
 assert(tested>20&&tails>5);
 Gen5FreshDetilePlan p;
 assert(!MakeGen5FreshDetilePlan({13,32,32,4,1,65536,4096,{}},p));
 assert(!MakeGen5FreshDetilePlan({27,32,32,4,1,65535,4096,{}},p));
 assert(!MakeGen5FreshDetilePlan({27,32,32,4,1,65536,4097,{}},p));
}
''')

    def test_plan_cache_and_negative_selection_are_bounded_metadata_not_content_authority(self):
        self.execute(PRE+r'''
int main(){Gen5FreshUploadSelection<std::array<uint64_t,2>,2>policy;
 assert(!policy.Contains({1,2}));policy.Remember({1,2});policy.Remember({3,4});
 assert(policy.Contains({1,2})&&!policy.Contains({1,3}));policy.Remember({5,6});
 assert(!policy.Contains({1,2})&&policy.Contains({5,6}));
 Gen5FreshDetilePlans cache;Gen5FreshDetilePlan p;unsigned passed{};
 for(unsigned width=32;width<1024;width+=4){
  Gen5FreshDetileShape s{27,width,128,4,1,size_t((width+127)/128)*65536,size_t(width)*128*4,{}};
  if(!cache.Resolve(s,p))continue;auto old=p.gpu.tables;
  assert(cache.Resolve(s,p)&&p.gpu.tables==old);++passed;}
 assert(passed>32&&cache.hits==passed);
 assert(!cache.Resolve({0,0,0,0,0,0,0,{}},p)&&cache.refusals);
}
''')

    def test_actual_preparation_remembers_fresh_only_after_original_producer_publication(self):
        fixture,text,gfx,common,body=adapter.SampledSourceWindowAdapter().fixture()
        seed=support.block((N.parent.parent.parent/'tests/test_ps5_sampled_source_window_adapter_execution.py').read_text(),'auto Seed(')
        fixture.execute(body+r'''
bool NeverEqual(void*,uint64_t,std::span<const uint8_t>){return false;}
'''+seed+r'''
int main(){Fixture f;f.Add();f.retain_sampled=true;f.presenter.resident_attachment_flow=true;
 f.presenter.fresh_cpu_upload_flow=true;f.presenter.graphics_sampled_shared_pins_requested=true;
 fresh_window_read_hook=+[](void*,uint64_t,size_t,size_t,void*,size_t){return true;};
 f.presenter.gpu_detile_diagnostic=f.presenter.queue_supports_compute=true;
 auto&l=f.presenter.physical_properties.limits;
 l.maxComputeWorkGroupInvocations=l.maxComputeWorkGroupSize[0]=128;
 l.maxPerStageDescriptorStorageBuffers=l.maxDescriptorSetStorageBuffers=2;
 l.maxPushConstantsSize=28;l.maxStorageBufferRange=1u<<26;
 f.pixel_program.images[0].width=f.pixel_program.images[0].height=512;
 f.images[0].element_width=f.images[0].element_height=512;
 f.images[0].guest_size=f.images[0].linear_size=1024*1024;
 f.canonical.at(0x10000).resize(1024*1024);
 ApplyGen5SharedSampledMode(f.presenter);direct_compare_hook=&NeverEqual;
 auto pin=Seed(f,false);assert(pin);g_pending_colors.dirty=true;pending_compare_overlap=true;
 auto old=reads;assert(f.Prepare());assert(reads==old&&pending_compare_publications);
 assert(f.images[0].fresh_cpu_upload&&!f.images[0].upload_prepared&&!f.images[0].retained_hit);
 auto checks=f.presenter.graphics_sampled_shared_images.stats.direct_checks;
 f.presenter.graphics_sampled_shared_images.ClearLookup();
 auto&old_source=f.images[0].fresh_source_buffer;
 vkUnmapMemory(f.presenter.device,old_source.memory);vkDestroyBuffer(f.presenter.device,old_source.buffer,nullptr);
 vkFreeMemory(f.presenter.device,old_source.memory,nullptr);old_source={};
 f.images[0].fresh_source_plan={};f.images[0].fresh_source_charge=0;f.images[0].fresh_cpu_upload=false;
 assert(f.Prepare()&&reads==old&&f.presenter.graphics_sampled_shared_images.stats.direct_checks==checks);
}
''',preamble=common)

    def test_general_readers_keep_exact_dirty_comparison_even_when_fresh_flow_selected(self):
        self.execute(self.runtime()+r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;Gen5MemoryContentProof p,q;
 fresh_upload_enabled=clean_epoch_enabled=true;
 assert(c.CompareRetained(&c,base,expected(16384),p));
 auto slice=expected(16384).subspan(8192,4096);
 assert(c.CompareRetainedWindow(&c,base,16384,8192,slice,q));
 assert(g_ps5_immutable_pages.HandleWriteFault(base));
 assert(g_ps5_immutable_pages.HandleWriteFault(base+8192));
 tracking=release_compare=true;auto count=comparisons.load();
 assert(c.CompareRetained(&c,base,expected(16384),p));
 assert(c.CompareRetainedWindow(&c,base,16384,8192,slice,q));
 assert(comparisons>count);data[8193]=9;
 assert(!c.CompareRetained(&c,base,expected(16384),p));
 assert(!c.CompareRetainedWindow(&c,base,16384,8192,slice,q));
 assert(g_ps5_immutable_pages.Disable());}
''')

    def test_unsupported_gpu_shape_keeps_original_cache_and_refused_gpu_restores_cpu_policy(self):
        fixture,text,gfx,common,body=adapter.SampledSourceWindowAdapter().fixture()
        seed=support.block((N.parent.parent.parent/'tests/test_ps5_sampled_source_window_adapter_execution.py').read_text(),'auto Seed(')
        fixture.execute(body+r'''
bool Equal(void*,uint64_t,std::span<const uint8_t>){return true;}
'''+seed+r'''
int main(){for(unsigned mode=0;mode<4;++mode){Fixture f;f.Add();f.retain_sampled=true;
 f.presenter.resident_attachment_flow=f.presenter.fresh_cpu_upload_flow=true;
 f.presenter.graphics_sampled_shared_pins_requested=true;
 fresh_window_read_hook=+[](void*,uint64_t,size_t,size_t,void*,size_t){return true;};
 f.presenter.gpu_detile_diagnostic=f.presenter.queue_supports_compute=true;
 auto&l=f.presenter.physical_properties.limits;
 l.maxComputeWorkGroupInvocations=l.maxComputeWorkGroupSize[0]=128;
 l.maxPerStageDescriptorStorageBuffers=l.maxDescriptorSetStorageBuffers=2;
 l.maxPushConstantsSize=28;l.maxStorageBufferRange=1u<<26;
 if(mode==0)f.pixel_program.images[0].tile_mode=5;
 if(mode==1)f.presenter.queue_supports_compute=false;
 if(mode==2)l.maxComputeWorkGroupInvocations=64;
 if(mode==3)l.maxPushConstantsSize=24;
 ApplyGen5SharedSampledMode(f.presenter);direct_compare_hook=&Equal;
 auto pin=Seed(f,false);assert(pin);auto reads_before=reads;
 assert(f.Prepare()&&reads==reads_before&&f.images[0].shared_pin==pin);
 assert(!f.images[0].fresh_cpu_upload&&f.images[0].upload_prepared);
}}
''',preamble=common)
        upload=support.block(text,'    const auto upload_guest_image =')
        prefix=upload[:upload.index('            std::span<const std::uint8_t> tiled;')]
        cpu=support.block(text,'bool GetGen5SwizzlePattern(')+'\n'
        cpu+=support.block(text,'bool TransformGen5GuestImage(').replace(
            'bool TransformGen5GuestImage(','bool ActualTransform(',1)
        cpu+='\nbool force_conversion_oom{};\n'
        cpu+='template<class...T>bool TransformGen5GuestImage(T&&...args){if(force_conversion_oom)throw std::bad_alloc();return ActualTransform(std::forward<T>(args)...);}\n'
        cpu+=support.block(text,'bool UploadAgcSampledMipZero(')
        self.execute(PRE+'#include "'+(N/'agc_video_scanout.h').as_posix()+'"\n'+
            'inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}\n'
            'inline int __builtin_popcount(unsigned v){return std::popcount(v);}\n'
            '#undef LSX4_PS5_DESKTOP_PATH\n'+cpu+'\n#define LSX4_PS5_DESKTOP_PATH 1\n'+r'''
struct Gen5ImageBinding{uint64_t guest_address=1;unsigned type=9,tile_mode=27,depth=1;};
struct NativeImage{bool fresh_cpu_upload=true,mutable_depth_feedback{},buffer_input_pin{},depth_sample_pin{},upload_prepared{},
 linear_upload_pin{},zero_upload_pin{};struct{bool buffer{};}linear_upload_buffer;
 struct{bool buffer{};void*map{};}fresh_source_buffer;
 Gen5FreshDetilePlan fresh_source_plan;size_t fresh_source_charge{};
 AgcSampledMipZero sampled_mip_zero;
 uint32_t element_width{},element_height{},element_bytes=4;
 size_t staging_offset{},linear_size{};};
int main(){for(bool mipped:{false,true})for(bool oom:{false,true}){
 struct{unsigned fresh_cpu_fallbacks{};bool wide_swizzle_diagnostic{};}presenter;
 struct{bool native_raster_domain=true;}draw;
 Gen5ImageBinding guest;NativeImage image;
 image.element_width=image.element_height=mipped?128:32;
 image.linear_size=size_t(image.element_width)*image.element_height*4;
 AgcSampledMipZero mip;assert(PlanAgcSampledMipZero(image.element_width,image.element_height,4,mipped?10:1,27,mip));
 image.sampled_mip_zero=mipped?mip:AgcSampledMipZero{};
 assert(MakeGen5FreshDetilePlan({27,image.element_width,image.element_height,4,1,
  size_t(mip.total_bytes),image.linear_size,image.sampled_mip_zero},image.fresh_source_plan));
 auto&plan=image.fresh_source_plan;
 std::vector<uint8_t>parent(mip.total_bytes),expected(image.linear_size),output(image.linear_size,0xd7);
 for(size_t i=0;i<parent.size();++i)parent[i]=uint8_t(i*17+i/257);
 if(mipped)assert(UploadAgcSampledMipZero(mip,parent,expected,27,image.element_width,image.element_height,4));
 else assert(TransformGen5GuestImage(true,parent,expected,27,image.element_width,image.element_height,4,true));
 std::vector<uint8_t>captured(parent.begin()+plan.offset,parent.begin()+plan.offset+plan.bytes);
 parent.assign(parent.size(),0x92); // Later target work changes the guest; fallback must NOT read this.
 image.fresh_source_buffer={true,captured.data()};
 image.fresh_source_charge=plan.bytes+plan.gpu.tables.size()*4;
 size_t gpu_detile_bytes=image.fresh_source_charge,fresh_prepared_sources=1;unsigned destroyed{};
 struct{void*map;}staging{output.data()};
 auto destroy_buffer_raw=[&](auto&buffer){assert(buffer.buffer);++destroyed;buffer={};};
 auto prepare_fresh_gpu_image=[](auto&,auto&){return false;};
'''+prefix+r'''
 return !native.fresh_cpu_upload;};
 force_conversion_oom=oom;const bool ok=upload_guest_image(guest,image);force_conversion_oom=false;
 assert(presenter.fresh_cpu_fallbacks==1);
 if(oom){assert(!ok&&image.fresh_source_buffer.buffer&&!destroyed);destroy_buffer_raw(image.fresh_source_buffer);}
 else {assert(ok&&!image.fresh_cpu_upload&&output==expected&&!image.fresh_source_buffer.buffer&&destroyed==1);
  assert(gpu_detile_bytes==0&&fresh_prepared_sources==0);}}}
''')

    def test_fresh_selector_requires_its_own_title_marker_and_latches_only_after_title_ready(self):
        text=(N/'runtime_api.cpp').read_text()
        selectors='\n'.join(support.block(text,name) for name in (
            '    static bool ShaderDependencyBatchSelected()', '    static bool FreshUploadFlowSelected()'))
        presenter=(N/'vulkan_presenter.cpp').read_text()
        start=presenter.index('        presenter.fresh_cpu_upload_flow =')
        assignment=presenter[start:presenter.index(';',start)+1]
        self.execute(r'''
#include <atomic>
#include <string>
#include <cassert>
std::atomic<bool>g_ps5_marker_title_ready{};
std::string g_ps5_marker_title="PPSA28997";
bool resident{},fresh{};
namespace Lsx4::Ps5Desktop {bool Ps5TitleScopedDiagnosticEnabled(const char*name){
 if(g_ps5_marker_title!="PPSA28997")return false;
 return std::string(name)=="diag-ps5-resident-attachment-flow-scoped"?resident:
  std::string(name)=="diag-ps5-fresh-gpu-input-scoped"?fresh:false;}}
template<unsigned Scenario>struct Context{
'''+selectors+r'''
};
using namespace Lsx4::Ps5Desktop;
struct Presenter{bool resident_attachment_flow{},fresh_cpu_upload_flow{};};
void Apply(Presenter&presenter){
'''+assignment+r'''
}
int main(){resident=fresh=true;
 assert(!Context<0>::FreshUploadFlowSelected());g_ps5_marker_title_ready=true;fresh=false;
 assert(!Context<0>::FreshUploadFlowSelected());fresh=true;
 assert(!Context<0>::FreshUploadFlowSelected());
 g_ps5_marker_title="OTHER";assert(!Context<1>::FreshUploadFlowSelected());
 g_ps5_marker_title="PPSA28997";resident=false;assert(!Context<2>::FreshUploadFlowSelected());
 resident=true;assert(Context<3>::FreshUploadFlowSelected());resident=fresh=false;
 assert(Context<3>::FreshUploadFlowSelected());
 Presenter p;p.resident_attachment_flow=true;Apply(p);assert(!p.fresh_cpu_upload_flow);
 fresh=true;Apply(p);assert(p.fresh_cpu_upload_flow);
 p.resident_attachment_flow=false;Apply(p);assert(!p.fresh_cpu_upload_flow);}
''')

    def test_fresh_source_is_captured_at_the_original_cpu_preparation_boundary(self):
        fixture,text,gfx,common,body=adapter.SampledSourceWindowAdapter().fixture()
        seed=support.block((N.parent.parent.parent/'tests/test_ps5_sampled_source_window_adapter_execution.py').read_text(),'auto Seed(')
        fixture.execute(body+r'''
bool Changed(void*,uint64_t,std::span<const uint8_t>){return false;}
'''+seed+r'''
int main(){for(unsigned fresh=0;fresh<2;++fresh){Fixture f;f.Add();f.retain_sampled=true;
 f.presenter.resident_attachment_flow=true;f.presenter.fresh_cpu_upload_flow=fresh;
 f.presenter.graphics_sampled_shared_pins_requested=true;
 f.presenter.gpu_detile_diagnostic=f.presenter.queue_supports_compute=true;
 auto&l=f.presenter.physical_properties.limits;
 l.maxComputeWorkGroupInvocations=l.maxComputeWorkGroupSize[0]=128;
 l.maxPerStageDescriptorStorageBuffers=l.maxDescriptorSetStorageBuffers=2;
 l.maxPushConstantsSize=28;l.maxStorageBufferRange=1u<<26;
 f.pixel_program.images[0].width=f.pixel_program.images[0].height=512;
 f.images[0].element_width=f.images[0].element_height=512;
 f.images[0].guest_size=f.images[0].linear_size=1024*1024;
 f.canonical.at(0x10000).assign(1024*1024,0x21);
 fresh_window_read_hook=+[](void*opaque,uint64_t a,size_t full,size_t off,void*out,size_t bytes){
  ++reads;auto&f=*static_cast<Fixture*>(opaque);auto&s=f.canonical.at(a);
  assert(full==s.size()&&off+bytes<=full);memcpy(out,s.data()+off,bytes);return true;};
 ApplyGen5SharedSampledMode(f.presenter);direct_compare_hook=&Changed;
 auto pin=Seed(f,false);assert(pin);auto old=reads;
 assert(f.Prepare());
 if(fresh)assert(reads>old&&"fresh snapshot must exist before later target work");
 else assert(reads>old&&"original CPU control must snapshot before later target work");
 f.canonical.at(0x10000).assign(1024*1024,0x92);
 if(fresh){auto&n=f.images[0];assert(n.fresh_source_buffer.map&&n.fresh_source_plan.bytes==1024*1024);
  for(size_t i=0;i<n.fresh_source_plan.bytes;++i)
   assert(static_cast<const uint8_t*>(n.fresh_source_buffer.map)[i]==0x21);}
}}
''',preamble=common)

    def test_actual_gpu_preparation_reads_fresh_into_its_owned_buffer_and_refusals_publish_nothing(self):
        text=(N/'vulkan_presenter.cpp').read_text()
        job=support.block(text,'    struct GpuDetileJob {')+';\n'
        capture=support.block(text,'    const auto prepare_fresh_gpu_source =')+';\n'
        prepare=support.block(text,'    const auto prepare_fresh_gpu_image =')+';\n'
        self.execute(PRE+support.block(text,'bool GetGen5SwizzlePattern(')+r'''
#include <unordered_set>
#include <memory>
#include <cstdarg>
using VkDeviceSize=uint64_t;
constexpr unsigned VK_BUFFER_USAGE_STORAGE_BUFFER_BIT=1,ANDROID_LOG_INFO=4;
int g_driver_dispatch{};
int __android_log_print(int,const char*,const char*,...){return 0;}
unsigned live_buffers{},allocations{},reads{};
bool create_ok=true,read_ok=true;
std::vector<uint8_t>parent;
struct NativeBuffer{std::shared_ptr<std::vector<uint8_t>>storage;void*map{};bool buffer{};};
struct NativeImage{bool fresh_cpu_upload=true,mutable_depth_feedback{};
 uint32_t element_width=64,element_height=48,element_bytes=4;
 size_t staging_offset=256,linear_size=64*48*4,guest_size{};
 AgcSampledMipZero sampled_mip_zero{};
 NativeBuffer fresh_source_buffer;Gen5FreshDetilePlan fresh_source_plan;size_t fresh_source_charge{};};
struct Gen5ImageBinding{uint64_t guest_address=0x10000;uint32_t type=9,depth=1,tile_mode=27;
 bool read=true,written{},atomic{};};
struct Gen5CompleteUploadRange{size_t offset,size;};
struct Pipeline{bool allowed=true;bool Ensure(int,int,bool){return allowed;}};
struct Caps{uint32_t maxComputeWorkGroupInvocations=128,maxComputeWorkGroupSize[3]{128,128,128};
 uint32_t maxComputeWorkGroupCount[3]{65535,65535,65535};
 uint32_t maxPerStageDescriptorStorageBuffers=2,maxDescriptorSetStorageBuffers=2,maxPushConstantsSize=28;
 size_t maxStorageBufferRange=512u*1024u*1024u,minStorageBufferOffsetAlignment=256;};
struct Presenter{struct{Caps limits;}physical_properties;
 bool fresh_pattern_upload_flow{};
 bool gpu_detile_diagnostic=true,queue_supports_compute=true,gpu_detile_rows_diagnostic=true;int device=1;
 Pipeline gpu_detile_pipeline,gpu_detile_rows_pipeline;
 Gen5FreshDetilePlans fresh_cpu_detile_plans;
 uint64_t fresh_cpu_gpu_uploads{},fresh_cpu_source_bytes{},fresh_cpu_fallbacks{};};
using VulkanGen5ReadSourceWindow=bool(*)(void*,uint64_t,size_t,size_t,void*,size_t);
VulkanGen5ReadSourceWindow read_source_window=+[](void*,uint64_t address,size_t full,size_t offset,void*out,size_t bytes){
 ++reads;assert(address==0x10000&&full==parent.size()&&offset+bytes<=full);
 if(!read_ok)return false;memcpy(out,parent.data()+offset,bytes);return true;};
'''+job+r'''
struct Fixture{Presenter presenter;struct{bool native_raster_domain=true;}draw;
 void*submitted_memory_context{};std::vector<GpuDetileJob>gpu_detile_jobs;
 size_t gpu_detile_bytes{},fresh_prepared_sources{};std::unordered_set<size_t>gpu_detile_offsets;
 bool mutate_after_capture{};
 bool Prepare(Gen5ImageBinding guest,NativeImage native){
 auto create_buffer=[](NativeBuffer&b,size_t n,unsigned usage,const void*,const auto&full){
  assert(usage==VK_BUFFER_USAGE_STORAGE_BUFFER_BIT&&full.size()==1&&full[0].offset==0&&full[0].size==n);
  ++allocations;if(!create_ok)return false;++live_buffers;
  b.storage={new std::vector<uint8_t>(n,0xd7),[](auto*p){--live_buffers;delete p;}};
  b.map=b.storage->data();b.buffer=true;return true;};
 auto destroy_buffer_raw=[](NativeBuffer&b){b.storage.reset();b.map=nullptr;b.buffer=false;};
'''+capture+prepare+r'''
 if(!prepare_fresh_gpu_source(guest,native))return false;
 if(mutate_after_capture)parent.assign(parent.size(),0xee);
 if(prepare_fresh_gpu_image(guest,native))return true;
 destroy_buffer_raw(native.fresh_source_buffer);gpu_detile_bytes-=native.fresh_source_charge;
 --fresh_prepared_sources;return false;}
};
int main(){Gen5ImageBinding guest;NativeImage image;
 assert(PlanAgcSampledMipZero(64,48,4,10,27,image.sampled_mip_zero));
 image.guest_size=image.sampled_mip_zero.total_bytes;parent.assign(image.guest_size,0x21);
 {Fixture f;assert(f.Prepare(guest,image));assert(reads==1&&live_buffers==1&&f.gpu_detile_jobs.size()==1);
  auto&first=f.gpu_detile_jobs[0];auto old=first.source.storage;auto p=first.plan;
  assert(first.fresh_source_mip.active&&first.offset==image.staging_offset);
  for(unsigned i=0;i<p.linear_bytes;++i)assert(static_cast<uint8_t*>(first.source.map)[Gen5DetileSourceByte(p,i)]==0x21);
  parent.assign(image.guest_size,0x92);image.staging_offset+=image.linear_size;
  assert(f.Prepare(guest,image)&&reads==2&&live_buffers==2);
  assert((*old)[0]==0x21&&static_cast<uint8_t*>(f.gpu_detile_jobs[1].source.map)[0]==0x92);
  assert(f.presenter.fresh_cpu_gpu_uploads==2&&f.presenter.fresh_cpu_detile_plans.hits==1);
  f.gpu_detile_jobs.clear();assert(live_buffers==1);old.reset();assert(!live_buffers);}
 {Fixture f;parent.assign(parent.size(),0x31);f.mutate_after_capture=true;
  auto count=reads;assert(f.Prepare(guest,image)&&reads==count+1);
  assert(parent[0]==0xee&&static_cast<uint8_t*>(f.gpu_detile_jobs[0].source.map)[0]==0x31);}
 for(unsigned mode=0;mode<8;++mode){Fixture f;auto g=guest;auto n=image;
  unsigned before=reads,allocated=allocations;
  if(mode==0)n.fresh_cpu_upload=false;
  if(mode==1)f.presenter.physical_properties.limits.maxComputeWorkGroupCount[0]=0;
  if(mode==2)g.tile_mode=13;
  if(mode==3)f.gpu_detile_bytes=256u*1024u*1024u;
  if(mode==4)f.presenter.gpu_detile_rows_pipeline.allowed=f.presenter.gpu_detile_pipeline.allowed=false;
  if(mode==5)create_ok=false;
  if(mode==6)read_ok=false;
  if(mode==7)f.gpu_detile_offsets.insert(n.staging_offset);
  assert(!f.Prepare(g,n)&&!live_buffers&&f.gpu_detile_jobs.empty()&&!f.presenter.fresh_cpu_gpu_uploads);
  if(mode==0||mode==2||mode==3)assert(reads==before&&allocations==allocated);
  assert(f.gpu_detile_offsets.size()==(mode==7));create_ok=read_ok=true;
 }
}
''')


if __name__=='__main__':unittest.main()

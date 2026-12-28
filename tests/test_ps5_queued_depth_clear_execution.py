"""Complete-clear overwrite admission and real runtime owner epochs, NOT FPS proof."""
import unittest
from tests import test_ps5_queued_output_execution as queued
from tests import test_exact_snapshot_retry_execution as extract
from tests import test_ps5_queued_whole_flow_execution as whole

BASE=queued.BASE


class QueuedDepthClear(unittest.TestCase):
    execute=queued.vulkan.PendingRetileWiring.execute

    def test_large_htile_source_is_exact_charged_and_waits_for_real_retirement(self):
        self.execute(queued.QueuedOutput().fixture()+r'''
using namespace Lsx4::Ps5Desktop;
int main(){auto waiter=std::make_shared<Waiter>();auto prep=Q::Prepare(waiter);
 const auto producer=prep.Producer();const size_t bytes=AgcHtileStorageBytes(1920,1080);
 assert(bytes==196608);
 assert(!Gen5QueuedBytesSource::Create(producer,std::vector<uint8_t>(bytes,0x39)));
 assert(!Gen5QueuedBytesSource::CreateHtile(producer,std::vector<uint8_t>(bytes-1),1920,1080));
 assert(!Gen5QueuedBytesSource::CreateHtile(producer,std::vector<uint8_t>(bytes),960,540));
 assert(!Gen5QueuedBytesSource::CreateHtile(producer,std::vector<uint8_t>(bytes),8193,8192));
 auto source=Gen5QueuedBytesSource::CreateHtile(producer,std::vector<uint8_t>(bytes,0x39),1920,1080);
 assert(source&&source->LinearBytes()==bytes&&source->OwnedBytes()>=bytes+producer->OwnedBytes());
 std::atomic<bool>entered{},done{};
 std::thread cpu([&]{entered=true;assert(source->ConsumeAfterRetirement(nullptr,[](void*,auto data)noexcept{
  assert(data.size()==196608);for(auto b:data)assert(b==0x39);return true;}));done=true;});
 until([&]{return entered.load();});for(unsigned i=0;i<1000;++i)std::this_thread::yield();
 assert(!done&&!waiter->waits);prep.Accept();until([&]{return waiter->entered.load();});
 assert(!done&&waiter->waits==1);waiter->release=true;cpu.join();assert(done);
 assert(Gen5QueuedBytesSource::Create(producer,std::vector<uint8_t>(65536)));
}
''')

    def test_queued_metadata_covers_full_1080p_4k_and_8k_without_new_budget_or_padding(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n'+queued.include('gen5_queued_depth_clear.h')+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main(){for(auto wh: {std::array<unsigned,2>{640,360},{960,544},{1920,1080},{3840,2160},{8192,8192}}){
 const auto bytes=AgcHtileStorageBytes(wh[0],wh[1]);
 const auto shape=Gen5QueuedHtileShape(wh[0],wh[1],bytes);
 assert(shape.width==8192&&shape.linear_bytes==bytes&&shape.guest_bytes==bytes);
 auto plan=Gen5CanonicalImageUpdate::Create(shape);assert(plan);
 std::vector<uint8_t> input(bytes),output(bytes+32,0xa7);
 for(size_t i=0;i<bytes;++i)input[i]=uint8_t(i*31u+(i>>16));
 auto dst=std::span<uint8_t>(output).subspan(16,bytes);
 assert(plan->ValidSpans(input,dst));plan->ApplyAdmitted(input,dst);
 for(size_t i=0;i<bytes;++i)assert(dst[i]==input[i]);
 for(unsigned i=0;i<16;++i)assert(output[i]==0xa7&&output[bytes+16+i]==0xa7);
 assert(!Gen5QueuedHtileShape(wh[0],wh[1],bytes-256).width);
 assert(!Gen5QueuedHtileShape(wh[0],wh[1],bytes+32768).width);
 }
 assert(AgcHtileStorageBytes(1920,1080)==196608);
 assert(!Gen5QueuedHtileShape(0,1080,196608).width);
 assert(!Gen5QueuedHtileShape(8193,8192,4194304).width);
 assert(!Gen5QueuedHtileShape(1920,1080,0).width);
}
''')

    def test_actual_whole_owner_lookup_precedes_any_cpu_clear_probe(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        lookup='if (!adopt_depth && defer_depth && presenter.queued_output_flow && !presenter.depth_upload_diagnostic) {'
        decision='depth_clear_overwrite=!depth_copy_source && !presenter.resident_depth_planes && try_depth_clear_overwrite();'
        self.assertEqual(source.count('try_depth_clear_overwrite();'),1)
        self.assertLess(source.index(lookup),source.index(decision))
        self.assertLess(source.index(decision),source.index('return reject("depth-memory-read")'))
        generated=[];fixture=whole.WholeQueuedFlow();fixture.execute=generated.append
        fixture.test_actual_depth_lookup_inherits_all_tickets_and_refuses_every_cpu_alias()
        cpp=generated[0].replace('if(depth_case==0){assert(depth_copy_source',r'''
 unsigned clear_probes{};auto try_depth_clear_overwrite=[&]{++clear_probes;return false;};
 '''+decision+r'''
 assert(clear_probes==unsigned(depth_case!=0));
 if(depth_case==0){assert(depth_copy_source''',1)
        self.assertIn('assert(clear_probes==',cpp)
        fixture.execute=whole.WholeQueuedFlow.execute.__get__(self,type(self))
        fixture.execute(cpp)

    def test_whole_fresh_htile_and_complete_footprints_are_required(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n'+queued.include('gen5_queued_depth_clear.h')+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main(){AgcDepthAttachment a;a.active=true;a.depth_address=0x100000;a.stencil_address=0x500000;
 a.htile_address=0x800000;a.width=960;a.height=540;a.depth_tile=a.stencil_tile=24;a.depth_format=3;
 AgcDepthRegisters r;r.present=(1u<<22)|(1u<<7)|(1u<<6);r.words[7]=0x3f800000;r.words[6]=0x72;
 std::vector<uint8_t> metadata(AgcHtileStorageBytes(a.width,a.height),0);
 AgcHtileUniform h;assert(!DecodeAgcHtileUniform(r,a,metadata,h)&&h.clear_depth&&h.clear_stencil);
 std::array<uint32_t,2>tiles{24,24},elements{4,1};
 std::array<size_t,2>guest{2621440,786432},linear{2073600,518400};
 auto admit=[&](){return Gen5QueuedDepthFullyCleared(a,h,true,tiles,elements,guest,linear);};
 assert(admit());
 metadata.back()=1;AgcHtileUniform refused;
 assert(DecodeAgcHtileUniform(r,a,metadata,refused)); // first-word clear is insufficient
 metadata.back()=0;
 h.clear_stencil=false;assert(!admit());assert(Gen5QueuedDepthClearMask(a,h,true,tiles,elements,guest,linear)==1);h.clear_stencil=true;
 h.clear_depth=false;assert(!admit());assert(Gen5QueuedDepthClearMask(a,h,true,tiles,elements,guest,linear)==2);h.clear_depth=true;
 --guest[0];assert(!admit());++guest[0];
 ++linear[1];assert(!admit());--linear[1];
 tiles[0]=27;assert(!admit());tiles[0]=24;
 a.stencil_address=a.depth_address+4096;assert(!admit());a.stencil_address=0x500000;
 a.htile_address=a.depth_address;assert(!admit());a.htile_address=0x800000;
 assert(!Gen5QueuedDepthFullyCleared(a,h,false,tiles,elements,guest,linear));
 a.stencil_address=0;assert(!admit());elements[1]=0;guest[1]=linear[1]=0;assert(admit());
 a.depth_address=UINT64_MAX-4095;assert(!admit());
}
''')

    def test_actual_renderer_selection_never_reads_old_planes_or_admits_an_observer_alias(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        body=extract.block(source,'const auto try_depth_clear_overwrite = [&]() -> bool {')
        snapshot=extract.block(source,'for (unsigned plane=0;!adopt_depth&&plane<2;++plane) {')


        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n'+queued.include('gen5_queued_depth_clear.h')+
                     queued.include('gen5_private_output_mappings.h')+
                     queued.include('gen5_native_depth_clear.h')+r'''
#include <cassert>
#include <vector>
#include <functional>
using namespace Lsx4::Ps5Desktop;
PFN_vkVoidFunction no_command(VkDevice,const char*){assert(false);return nullptr;}
struct {PFN_vkVoidFunction(*vkGetDeviceProcAddr)(VkDevice,const char*)=no_command;}g_driver_dispatch;
unsigned scenario{},reads{},captures{},plane_reads{};Gen5PrivateOutputMappings mappings;
size_t Gen5GuestImageStorageBytes(unsigned,unsigned,unsigned,unsigned b){return b==4?2621440:786432;}
bool capture(void*,uint64_t address,size_t bytes,Gen5PrivateOutputMappings::ProducerReceipt&out){
 ++captures;if(scenario==18&&captures==2)return false;
 out=mappings.CaptureProducer(address,bytes,7,4096);return bool(out);}
auto ResolveVulkanGen5CaptureOverwriteProducer(int,int){return scenario==10?nullptr:&capture;}
bool ReadGen5InitialColorSnapshot(bool,int,int,void*,uint64_t address,std::span<uint8_t> bytes,
 Gen5PrivateOutputMappings::ProducerReceipt&out){
 if(address!=0x800000){++plane_reads;assert(address==0x100000||address==0x500000);
  assert(bytes.size()==(address==0x100000?2621440:786432));std::fill(bytes.begin(),bytes.end(),0x63);
  out=mappings.CaptureProducer(address,bytes.size(),7,4096);return bool(out);}
 ++reads;assert(bytes.size()==65536);
 if(scenario==11)return false;
 std::fill(bytes.begin(),bytes.end(),0);
 if(scenario==12)bytes.back()=1;
 if(scenario==13)for(size_t i=0;i<bytes.size();i+=4)bytes[i]=15; // depth NOT clear
 if(scenario==25)for(size_t i=0;i<bytes.size();i+=4)bytes[i+1]=3; // actual saved clearDepth1/clearStencil0
 if(scenario==26)for(size_t i=0;i<bytes.size();i+=4){uint32_t word=0xfffff3ff;memcpy(bytes.data()+i,&word,4);}
 out=mappings.CaptureProducer(address,bytes.size(),7,4096);return bool(out);}
int main(){for(scenario=0;scenario<27;++scenario){reads=captures=plane_reads=0;mappings.ClearAfterQuiescence();
 assert(mappings.AddNewPrivate(0x100000,0x1000000,7,4096));
 struct {bool queued_depth_clear=true,queued_output_flow=true,render_capture{},depth_upload_diagnostic{};
  bool reference_combat_flow{};VkDevice device{};uint64_t graphics_pipeline_device_generation{};
  struct {bool attachment_feedback_loop{};}capability_profile;
  struct {VkFormatProperties FormatProperties(VkPhysicalDevice,VkFormat){assert(false);return {};}}gen5_format_capabilities;
  VkPhysicalDevice physical_device{};
  struct {bool selected{};bool Selects(uint64_t,uint64_t){return selected;}}gpu_validation_scope;}presenter;
 bool adopt_depth=false,defer_depth=true,has_color_target=false;
 VkImageAspectFlags mutable_feedback_aspects{};
 const unsigned render_width=960,render_height=540;int submitted_read_bytes=1,submitted_write_bytes=2;
 void*submitted_memory_context=nullptr;
 AgcDepthAttachment depth_attachment;auto&a=depth_attachment;a.active=true;a.width=960;a.height=540;
 a.depth_address=0x100000;a.stencil_address=0x500000;a.htile_address=0x800000;
 a.depth_tile=a.stencil_tile=24;a.depth_format=3;
 std::array<uint64_t,2>depth_addresses{a.depth_address,a.stencil_address};
 std::array<uint32_t,2>depth_bytes{4,1},depth_tiles{24,24};
 struct Buffer{uint64_t guest_address;size_t byte_count;};struct Address{uint64_t binding_base;};
 struct Image{uint64_t guest_address;};struct Program{std::vector<Buffer>buffers;std::vector<Address>addresses;std::vector<Image>images;};
 Program vertex_program,pixel_program;
 struct {bool native_raster_domain=true,indexed{};uint64_t vertex_shader_address=1,pixel_shader_address=2;
  uint64_t target_address=0x100000,index_address{};unsigned vertex_count=3,index_size=4;
  AgcDepthRegisters depth_registers;struct {struct Slot{uint64_t address;};std::array<Slot,8>slots{};}color_targets;}draw;
 draw.depth_registers.present=(1u<<22)|(1u<<7)|(1u<<6);draw.depth_registers.words[7]=0x3f800000;
 struct {size_t guest_size=4096;bool depth_sample_pin{};}target;std::array<decltype(target),8>color_images;
 struct Range{uint64_t address;size_t bytes;};std::vector<Range>color_memory;
 std::vector<decltype(target)>images;unsigned color_count=1,color_mask=0;
 std::vector<uint8_t>depth_htile_snapshot;AgcHtileUniform depth_htile;
 std::array<Gen5PrivateOutputMappings::ProducerReceipt,3>new_depth_producers;
 std::array<size_t,2>copied_depth_guest_sizes{},depth_linear_sizes{};
 std::array<bool,2>depth_clear_planes{};
 std::array<std::optional<Gen5NativeDepthClear>,2>native_depth_clears{};
 PFN_vkCmdClearDepthStencilImage native_depth_clear_command{};
 struct {VkFormat format{};}depth_target;
 if(scenario==1)presenter.queued_depth_clear=false;if(scenario==2)presenter.queued_output_flow=false;
 if(scenario==3)adopt_depth=true;if(scenario==4)defer_depth=false;if(scenario==5)presenter.render_capture=true;
 if(scenario==6)presenter.depth_upload_diagnostic=true;if(scenario==7)draw.native_raster_domain=false;
 if(scenario==8)presenter.gpu_validation_scope.selected=true;if(scenario==9)a.htile_address=0;
 if(scenario==14)vertex_program.buffers.push_back({a.depth_address,4});
 if(scenario==15)pixel_program.addresses.push_back({a.stencil_address});
 if(scenario==16){pixel_program.images.push_back({a.depth_address});images.push_back({4096});}
 if(scenario==17){draw.indexed=true;draw.index_address=a.depth_address;}
 if(scenario==19){has_color_target=true;}
 if(scenario==20){color_mask=1;draw.color_targets.slots[0].address=a.stencil_address;}
 if(scenario==21)color_memory.push_back({a.htile_address,1});
 if(scenario==22)pixel_program.buffers.push_back({a.stencil_address,4});
 if(scenario==23)vertex_program.addresses.push_back({a.htile_address});
 if(scenario==24)depth_tiles[0]=27;
'''+body+r''';
 const bool accepted=try_depth_clear_overwrite();assert(accepted==(scenario==0||scenario==13||scenario==25));
 if(accepted){assert(reads==1&&captures==(scenario==0?2u:1u)&&depth_htile_snapshot.size()==65536);
  assert(depth_linear_sizes[0]==2073600&&copied_depth_guest_sizes[0]==2621440);
  assert(new_depth_producers[2]&&!new_depth_producers[2].InitialGpuTicket());
  for(unsigned plane=0;plane<2;++plane)assert(bool(new_depth_producers[plane])==depth_clear_planes[plane]);
  // Execute the ORIGINAL per-plane snapshot/staging reservation loop. A clear
  // depth never grants a made-up stencil snapshot; only that one plane is read.
  bool depth_copy_source=false;std::array<bool,2>depth_plane_sources{};size_t staging_size=32;std::array<size_t,2>depth_offsets{};
  void*attachment_pool=nullptr;void*memory_context=nullptr;
  auto read_bytes=[](void*,uint64_t,void*,size_t){assert(false);return false;};
  auto cleanup=[](){assert(false);};auto reject=[](const char*){assert(false);return false;};
  struct Snap {std::vector<uint8_t> data;
   bool Read(void*,size_t n,const std::function<bool(void*,size_t)>&read){data.resize(n);return read(data.data(),n);}};
  std::array<Snap,2>depth_guest_snapshots;
'''+snapshot+r'''
  assert(plane_reads==(scenario==0?0u:1u));
  for(unsigned plane=0;plane<2;++plane){assert(new_depth_producers[plane]);
   assert(depth_guest_snapshots[plane].data.empty()==depth_clear_planes[plane]);
   for(auto value:depth_guest_snapshots[plane].data)assert(value==0x63);
   assert(depth_offsets[plane]%256==0&&depth_linear_sizes[plane]==size_t(960)*540*depth_bytes[plane]);}
 }
 else {assert(depth_htile_snapshot.empty());for(auto&r:new_depth_producers)assert(!r);}
 if(scenario>=14&&scenario<=17||scenario>=19&&scenario<=23)assert(!reads&&!captures);
}}
''')

    def test_real_runtime_overwrite_replaces_queued_pixels_preserves_fresh_padding_and_rejects_aba(self):
        runtime=(BASE/'runtime_api.cpp').read_text()
        method=extract.block(runtime,'    static bool CaptureOverwriteProducer(')
        cpp=queued.QueuedOutput().runtime_fixture().replace('class GpuGuestMemoryContext{public:',
            'class GpuGuestMemoryContext{public:\n'+method,1)
        self.execute(cpp+r'''
int main(){for(unsigned scenario=0;scenario<3;++scenario){Model model;start(model);GpuGuestMemoryContext context;
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});
 auto w1=std::make_shared<Waiter>(),w2=std::make_shared<Waiter>();auto p1=Q::Prepare(w1),p2=Q::Prepare(w2);
 auto producer1=p1.Producer();
 auto rb1=std::make_shared<InactiveReadback>(),rb2=std::make_shared<InactiveReadback>();rb2->data.fill(0x55);
 Gen5QueuedOutputRequest first,next;std::array<uint8_t,4096>initial;
 assert(context.CapturePrivateProducer(&context,base,initial,first.producer));
 first.plan=next.plan=plan;first.source=QSource::Create(p1.Producer(),rb1,std::make_shared<int>(1));
 next.source=QSource::Create(p2.Producer(),rb2,std::make_shared<int>(2));
 Gen5ProtectedOutputTicket old_ticket,new_ticket;
 assert(context.CommitQueuedOutputs(&context,{&first,1},{&old_ticket,1})==Gen5DeferOutputResult::Protected);p1.Accept();
 assert(context.CaptureOverwriteProducer(&context,base,4096,next.producer));
 assert(next.producer&&!next.producer.InitialGpuTicket()&&!rb1->downloads&&!w1->waits);
 // Canonical padding changes AFTER capture: publication must preserve NEW bytes.
 Gen5ProtectedCanonicalIo::bytes[200]=0xe3;
 if(scenario==1){assert(g_ps5_output_mappings.Expose(base,1));}
 if(scenario==2){g_ps5_output_mappings.Exclude(base,guest.size());g_ps5_output_mappings.Erase(base,guest.size());
  assert(g_ps5_output_mappings.AddNewPrivate(base,guest.size(),7,4096));}
 auto result=context.CommitQueuedOutputs(&context,{&next,1},{&new_ticket,1});
 if(!scenario){assert(result==Gen5DeferOutputResult::Protected&&new_ticket&&!rb1->downloads&&!w1->waits);
  p2.Accept();w2->release=true;assert(g_ps5_gpu_outputs.ObserveVirtual(base,4096)&&rb2->downloads==1);
  for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
   assert(Gen5ProtectedCanonicalIo::bytes[y*256+x]==(x<68?0x55:y==0&&x==200?0xe3:0xa5));
 }else{assert(result==Gen5DeferOutputResult::Fatal&&!new_ticket&&!rb1->downloads&&!rb2->downloads);p2.Reject();}
 w1->release=true;assert(producer1->AwaitRetirement());assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
 g_ps5_output_mappings.ClearAfterQuiescence();}
}
''')


if __name__=='__main__':unittest.main()

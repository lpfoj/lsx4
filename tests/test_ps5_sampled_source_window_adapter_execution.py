"""Execute the whole current draw preparation with real conversion and GPU pins."""
import unittest
from tests import test_ps5_cpu_linear_upload_adapter_execution as adapter
from tests import test_exact_snapshot_retry_execution as support


class SampledSourceWindowAdapter(unittest.TestCase):
    def fixture(self):
        fixture=adapter.CpuLinearUploadAdapter()
        text,gfx,types,prepare,_,_,create,destroy,_,_=fixture.parts()



        end=prepare.index('    // Published color -> next color use')
        prepare=prepare[:end]
        common=fixture.common(text)
        common=common.replace('struct FormatCache{',r'''
bool g_arm_gpu_fast_path_enabled=true;
struct QueuedInput{Gen5RetainedImage resource;
 const Gen5RetainedImage&ResourceValue()const{return resource;}};
using Gen5QueuedGraphicsImagePin=std::shared_ptr<const QueuedInput>;
struct Gen5ResidentBuffers{using Pin=std::shared_ptr<const void>;};
struct Gen5ResidentBufferImageRows{};
struct EmptyQueuedInputs{template<class...T>Gen5QueuedGraphicsImagePin Find(T&&...){return{};}};
using VulkanGen5CheckProtectedOutput=bool(*)(void*,const Gen5ProtectedOutputTicket&);
VulkanGen5CheckProtectedOutput ResolveVulkanGen5CheckProtectedOutput(bool(*)(void*,uint64_t,void*,size_t)){return nullptr;}
struct FormatCache{''',1)
        common=common.replace('bool resident_attachment_flow{},',r'''
EmptyQueuedInputs queued_sampled_images;
Gen5ProtectedGraphicsSampledCache protected_sampled_images;
bool protected_output{},queued_output_flow{},queued_depth_binding{};struct{uint64_t hits{};}protected_output_stats;
bool resident_attachment_flow{},''',1)
        helpers='\n'.join(support.block(text,name) for name in (
            'VkImageType Gen5ComputeImageType(', 'VkImageViewType Gen5ComputeImageViewType(',
            'bool Gen5ImageFormatFeaturesSupported('))
        image_creation=support.block(gfx,'    const auto create_image =')+';\n'
        body=types+helpers+r'''
struct Fixture{
 Presenter presenter;struct Draw{bool native_raster_domain=true;uint64_t vertex_shader_address=1,pixel_shader_address=2;}draw;
 struct{std::vector<Binding>images;}pixel_program;std::vector<NativeImage>images;
 using NativeBuffer=Gen5ReusableHostBuffer;
 bool retain_sampled{},legacy_sampled_allowed=true,reuse_buffers{};
 unsigned render_width=128,render_height=128;
 size_t retained_sampled_source_bytes{};
 std::array<unsigned,2>depth_bytes{},depth_tiles{24,24};std::array<uint64_t,2>depth_addresses{};
 std::map<uint64_t,std::vector<uint8_t>>canonical;
 bool read_ok=true,resident_inputs{};unsigned cleanup_calls{};
 Fixture(){presenter.graphics_cpu_linear_upload_diagnostic=true;}
 void Add(uint64_t address=0x10000){Binding b;b.guest_address=address;b.type=9;b.tile_mode=27;
  pixel_program.images.push_back(b);images.emplace_back();auto&n=images.back();
  n.format=VK_FORMAT_R8G8B8A8_UNORM;n.element_bytes=4;n.element_width=n.element_height=32;
  n.guest_size=n.linear_size=4096;canonical[b.guest_address].resize(n.guest_size);}
 bool Read(void*,uint64_t address,void*out,size_t bytes){++reads;
  auto&s=canonical.at(address);assert(bytes==s.size());if(read_ok)memcpy(out,s.data(),bytes);return read_ok;}
 bool Prepare(){
 size_t gpu_detile_bytes{};
 VulkanGen5ReadBytes submitted_read_bytes=nullptr;void*submitted_memory_context=this;void*memory_context=this;
 struct{VulkanGen5ReadBytes read{};VulkanGen5WriteBytes write{};void*context;}pending_memory{nullptr,nullptr,this};
 const bool resident_image_inputs=resident_inputs;
 auto read_bytes=[&](auto...args){return Read(args...);};
 auto cleanup=[&]{++cleanup_calls;};auto reject=[](const char*){return false;};
''' + destroy + create + prepare + r'''
 return true;}
 const uint8_t*Probe(size_t i){auto&n=images[i];
  return static_cast<const uint8_t*>(n.linear_upload_pin?n.linear_upload_pin->ResourceValue().map:n.linear_upload_buffer.map);}
 bool MakeImage(){bool reuse_images=false;VkResult image_create_failure=VK_SUCCESS;
''' + image_creation + r'''
 auto&b=pixel_program.images[0];return create_image(images[0],b.width,b.height,1,1,
  VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_SAMPLED_BIT,b.type);}
 ~Fixture(){for(auto&n:images){if(n.image&&!n.retained_hit){
   vkDestroyImageView(presenter.device,n.view,nullptr);vkDestroyImage(presenter.device,n.image,nullptr);
   vkFreeMemory(presenter.device,n.memory,nullptr);}
  n.linear_upload_pin.reset();if(n.linear_upload_buffer.buffer){
   vkUnmapMemory(presenter.device,n.linear_upload_buffer.memory);
   vkDestroyBuffer(presenter.device,n.linear_upload_buffer.buffer,nullptr);
   vkFreeMemory(presenter.device,n.linear_upload_buffer.memory,nullptr);}
  if(n.fresh_source_buffer.buffer){
   vkUnmapMemory(presenter.device,n.fresh_source_buffer.memory);
   vkDestroyBuffer(presenter.device,n.fresh_source_buffer.buffer,nullptr);
   vkFreeMemory(presenter.device,n.fresh_source_buffer.memory,nullptr);}}
  presenter.graphics_cpu_linear_uploads.ClearLookup();}
};
'''
        return fixture,text,gfx,common,body

    def test_actual_view_hit_used_byte_change_off_gates_and_pending_publication(self):
        fixture,text,gfx,common,body=self.fixture()
        fixture.execute(body+r'''
unsigned window_compares{},full_compares{};bool window_allowed=true;
bool Window(void*ctx,uint64_t address,size_t parent,size_t offset,
 std::span<const uint8_t>expected,Gen5MemoryContentProof&){
 ++window_compares;assert(!g_pending_colors.dirty);auto&f=*static_cast<Fixture*>(ctx);
 const auto&s=f.canonical.at(address);assert(s.size()==parent&&offset+expected.size()<=parent);
 return window_allowed&&f.read_ok&&!memcmp(expected.data(),s.data()+offset,expected.size());}
bool Full(void*ctx,uint64_t address,std::span<const uint8_t>expected){
 ++full_compares;assert(!g_pending_colors.dirty);auto&f=*static_cast<Fixture*>(ctx);
 const auto&s=f.canonical.at(address);return f.read_ok&&s.size()==expected.size()&&
  !memcmp(expected.data(),s.data(),s.size());}
auto Seed(Fixture&f,bool windowed){auto&b=f.pixel_program.images[0];auto&n=f.images[0];
 auto upload=MakeGen5ImageUploadKey(b.guest_address,b.tile_mode,n.element_width,n.element_height,
  n.element_bytes,b.depth,n.guest_size,n.linear_size,n.sampled_mip_zero);
 if(windowed)upload=Gen5SampledSourceWindow::MipZero(n.sampled_mip_zero,n.guest_size).KeyForView(upload);
 auto key=MakeGen5RetainedSampledKey(upload,n.format,b.type,b.width,b.height,b.depth,n.aspect_mask,n.linear_size,n.guest_size);
 auto s=std::make_unique<uint8_t[]>(n.guest_size);memcpy(s.get(),f.canonical.at(b.guest_address).data(),n.guest_size);
 Gen5RetainedImage im{H<VkImage>(99),H<VkDeviceMemory>(98),H<VkImageView>(97),4096};
 return f.presenter.graphics_sampled_shared_images.AdoptRetired(key,s,n.guest_size,im,4096,1,
  {true,true,true},MakeGen5SharedImageDeleter(f.presenter,{},false,4096,1));}
int main(){for(unsigned mode=0;mode<9;++mode){Fixture f;f.Add();f.retain_sampled=true;
 f.presenter.graphics_sampled_shared_pins_requested=true;ApplyGen5SharedSampledMode(f.presenter);
 f.presenter.resident_attachment_flow=mode!=3;
 direct_compare_hook=&Full;window_compare_hook=mode==2?nullptr:&Window;window_allowed=mode!=7;
 auto&b=f.pixel_program.images[0];auto&n=f.images[0];
 b.width=b.height=n.element_width=n.element_height=128;b.tile_mode=5;n.linear_size=128*128*4;
 assert(PlanAgcSampledMipZero(128,128,4,8,5,n.sampled_mip_zero));
 n.guest_size=n.sampled_mip_zero.total_bytes;
 auto&s=f.canonical.at(b.guest_address);s.resize(n.guest_size);
 for(size_t i=0;i<s.size();++i)s[i]=uint8_t(i*17+i/263);
 auto window=Gen5SampledSourceWindow::MipZero(n.sampled_mip_zero,n.guest_size);assert(window&&window.offset);
 auto gpu=Seed(f,mode!=2&&mode!=3);assert(gpu);auto charge=f.presenter.graphics_sampled_shared_images.LiveBytes();
 s[0]^=1; // A different mip must not invalidate a view-only image.
 if(mode==1)s[window.offset]^=1;
 if(mode==4){g_pending_colors.dirty=true;pending_compare_overlap=true;pending_compare_publish_ok=false;}
 if(mode==5){g_pending_colors.dirty=true;pending_compare_overlap=true;pending_compare_publish_hook=+[](void*ctx){
  auto&f=*static_cast<Fixture*>(ctx);auto&n=f.images[0];
  f.canonical.at(0x10000)[n.sampled_mip_zero.offset]^=1;return true;};}
 if(mode==6)f.presenter.render_capture=true;
 if(mode==8)f.presenter.gpu_validation_scope.selected=true;
 auto before=reads,conversions=converted,checked=window_compares;
 bool ok=f.Prepare();assert(ok==(mode!=4));
 if(mode==0){assert(reads==before&&converted==conversions&&n.shared_pin==gpu&&n.retained_hit);
  assert(window_compares==checked+1&&n.upload_prepared&&!n.retained_source&&!n.prepared_source);
  assert(gpu->SourceBytes()==n.guest_size&&f.presenter.graphics_sampled_shared_images.LiveBytes()==charge);
  auto created=image_creates;assert(f.MakeImage()&&image_creates==created&&n.image==gpu->ResourceValue().image);
  f.presenter.graphics_sampled_shared_images.ClearLookup();assert(n.shared_pin==gpu);}
 if(mode==1||mode==2||mode==3||mode==5||mode==7){
  assert(reads==before+1&&converted==conversions+1&&!n.retained_hit&&n.linear_upload_pin);
  std::vector<uint8_t>expected(n.linear_size);
  assert(UploadAgcSampledMipZero(n.sampled_mip_zero,s,expected,b.tile_mode,128,128,4));
  assert(std::equal(expected.begin(),expected.end(),f.Probe(0)));
  auto created=image_creates;assert(f.MakeImage()&&image_creates==created+1&&n.image!=gpu->ResourceValue().image);}
 if(mode==2||mode==3||mode==4||mode==6||mode==8)assert(window_compares==checked);
 if(mode==4)assert(reads==before&&f.cleanup_calls==1&&!n.retained_hit);
 if(mode==6||mode==8)assert(reads==before&&!n.upload_prepared&&!n.shared_pin);
 g_pending_colors.dirty=false;pending_compare_overlap=false;pending_compare_publish_ok=true;pending_compare_publish_hook=nullptr;
 }
 assert(window_compares==4&&pending_compare_publications==2&&pending_compare_breaks==2);
 assert(host_memory.empty());
}
''',preamble=common)

    def test_actual_mixed_gpu_producers_leave_unrelated_cpu_uploads_independent(self):
        fixture,text,gfx,common,body=self.fixture()
        fixture.execute(body+r'''
int main(){for(unsigned mode=0;mode<8;++mode){Fixture f;f.Add();f.Add(0x20000);
 f.presenter.resident_attachment_flow=mode!=1&&mode!=5;
 f.presenter.gpu_detile_diagnostic=f.presenter.queue_supports_compute=true;
 auto&l=f.presenter.physical_properties.limits;
 l.maxComputeWorkGroupInvocations=l.maxComputeWorkGroupSize[0]=128;
 l.maxComputeWorkGroupCount[0]=l.maxComputeWorkGroupCount[1]=1024;
 l.maxPerStageDescriptorStorageBuffers=l.maxDescriptorSetStorageBuffers=2;
 l.maxPushConstantsSize=28;l.maxStorageBufferRange=1u<<26;
 auto&gpu=f.images[0];auto&binding=f.pixel_program.images[0];
 gpu.linear_size=gpu.guest_size=4u*1024u*1024u;
 gpu.element_width=gpu.element_height=binding.width=binding.height=1024;
 f.canonical.at(0x10000).resize(gpu.guest_size,0xA7);
 f.images[1].guest_size=Gen5GuestImageStorageBytes(32,32,27,4);
 f.canonical.at(0x20000).resize(f.images[1].guest_size,0xB9);
 if(mode==2)f.presenter.render_capture=true;
 if(mode==3)f.presenter.gpu_validation_scope.selected=true;
 if(mode==4||mode==5){
  binding.tile_mode=0;f.resident_inputs=true;gpu.buffer_input_pin=std::make_shared<int>(73);
 }
 if(mode==6)buffer_failure=1;
 if(mode==7)f.read_ok=false;
 const auto reads_before=reads,conversions_before=converted;
 const auto original_gpu_source=gpu.buffer_input_pin;
 const bool selected=mode==0||mode==4||mode==6||mode==7;
 const bool ok=f.Prepare();assert(ok==(mode!=7));
 assert(reads==reads_before+(selected?1:0));
 assert(!gpu.upload_prepared&&!gpu.linear_upload_pin&&!gpu.linear_upload_buffer.buffer);
 assert(gpu.buffer_input_pin==original_gpu_source);
 assert(gpu.may_gpu_detile==(mode!=4&&mode!=5));
 auto&cpu=f.images[1];
 if(mode==0||mode==4){
  assert(cpu.upload_prepared&&cpu.linear_upload_pin&&!cpu.prepared_source);
  std::vector<uint8_t>expected(cpu.linear_size);
  assert(ActualTransform(true,f.canonical.at(0x20000),expected,27,32,32,4,true));
  assert(std::equal(expected.begin(),expected.end(),f.Probe(1)));
 }else if(mode==6){
  assert(!cpu.upload_prepared&&cpu.prepared_source&&!cpu.linear_upload_pin);
  assert(!memcmp(cpu.prepared_source.get(),f.canonical.at(0x20000).data(),cpu.guest_size));
  assert(converted==conversions_before);
 }else assert(!cpu.upload_prepared&&!cpu.linear_upload_pin);
 if(mode==7)assert(f.cleanup_calls==1);
 }
 assert(host_memory.empty());
}
''',preamble=common)


        self.assertLess(gfx.index('staging_size = 0u;'),
                        gfx.index('if(native.buffer_input_pin) return true;'))
        self.assertIn('if(!native.buffer_input_rows) native.buffer_input_pin.reset();',gfx)


if __name__=='__main__':unittest.main()

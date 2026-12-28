"""Execute producer -> fixed-function fetch -> native binding/retirement.

Guest authority and native acceptance use the existing explicit test seams.
This is host correctness coverage, not GPU throughput or gameplay evidence.
"""
import unittest
from tests import test_ps5_resident_buffer_wiring_execution as wiring
from tests import test_exact_snapshot_retry_execution as extract

SOURCE = wiring.whole.cohort.SOURCE
BASE = SOURCE.parent


class ResidentVertexFetch(unittest.TestCase):
    execute = wiring.ResidentBufferWiring.execute

    def fixture(self):
        text = SOURCE.read_text()
        cpp = wiring.ResidentBufferWiring().fixture()
        cpp += '#include "' + (BASE/'gen5_vertex_fetch.h').as_posix() + '"\n'
        cpp += '#include "' + (BASE/'gen5_upload_initialization.h').as_posix() + '"\n'
        cpp += r'''
using NativeBuffer=Gen5ReusableHostBuffer;
struct Gen5PendingAwareMemory {VulkanGen5ReadBytes read{};void*context{};};
struct Gen5BufferBinding {bool read{},written{},atomic{};uint64_t guest_address{},byte_count{};};
bool pending_overlap{};
bool Gen5PendingColorsOverlap(uint64_t,size_t){return pending_overlap;}
std::array<std::atomic<uint64_t>,4>g_resident_vertex_fetch_coverage{};
std::array<std::atomic<uint64_t>,4>g_cpu_vertex_fetch_coverage{};
'''
        cpp += extract.block(text, 'bool BorrowGen5ResidentVertexBuffer(')+'\n'
        cpp += extract.block(text, 'std::uint32_t Gen5NaturalVertexSwizzle(')+'\n'
        cpp += extract.block(text, 'bool Gen5VertexSwizzleMatches(')+'\n'
        usage_start = text.index('            host.usage=VK_BUFFER_USAGE_STORAGE_BUFFER_BIT |',
                                text.index('bool ExecuteVulkanGen5ComputeBuffers('))
        usage_end = text.index('            host.prefer_cached=', usage_start)
        cpp += 'void producer_usage(HostBuffer&host,bool resident_compute_candidate,bool written){\n'
        cpp += text[usage_start:usage_end]+'}\n'
        cpp += r'''
struct FetchPresenter:Presenter {
 VkPhysicalDevice physical_device{};
 bool vertex_fetch_prefix_diagnostic=true,graphics_readonly_buffers_diagnostic=false;
 struct {bool selected{};bool Selects(uint64_t,uint64_t){return selected;}}gpu_validation_scope;
};
bool BorrowGen5ReadonlyBuffer(FetchPresenter&p,const Gen5BufferBinding&,const Gen5PendingAwareMemory&,
 Gen5ReusableHostBuffer&,VkBufferUsageFlags){assert(!p.graphics_readonly_buffers_diagnostic);return false;}
void SealGen5ReadonlyBuffer(FetchPresenter&p,const Gen5BufferBinding&,Gen5ReusableHostBuffer&){
 assert(!p.graphics_readonly_buffers_diagnostic);}
struct FetchProgram {Gen5VertexFetchInfo vertex_fetch;uint32_t parameter_input_mask=1;};
struct FetchDraw {bool native_raster_domain=true,indexed{};unsigned instance_count=1,vertex_count=3,index_size=2;
 int base_vertex{};uint64_t vertex_shader_address=1,pixel_shader_address=2;};
unsigned cpu_reads{},allocations_made{},vertex_barriers{},vertex_binds{};
VkDeviceSize bound_offset{};VkBuffer bound_buffer{};std::string rejected;
bool format_supported=true;std::array<uint8_t,4096>cpu_upload;
void vkGetPhysicalDeviceFormatProperties(VkPhysicalDevice,VkFormat,VkFormatProperties*p){
 p->bufferFeatures=format_supported?VK_FORMAT_FEATURE_VERTEX_BUFFER_BIT:0;}
void vkCmdBindVertexBuffers(VkCommandBuffer,unsigned first,unsigned count,const VkBuffer*buffer,const VkDeviceSize*offset){
 assert(first==0&&count==1);++vertex_binds;bound_buffer=*buffer;bound_offset=*offset;}
bool AgcDepthRangesOverlap(uint64_t a,size_t n,uint64_t b,size_t m){return n&&m&&a<b+m&&b<a+n;}
bool vertex_fetch(FetchPresenter&presenter,FetchProgram&vertex_program,FetchDraw draw,
 std::vector<NativeBuffer>&fetch_buffers,void*context,bool depth_alias=false){
 Gen5PendingAwareMemory pending_memory{read,context};void*memory_context=&pending_memory;
 auto read_bytes=[](void*,uint64_t,void*data,size_t n){++cpu_reads;std::memset(data,0x57,n);return true;};
 auto create_buffer=[](NativeBuffer&b,uint64_t bytes,VkBufferUsageFlags usage,const void*,auto&&ranges,
   const void*,bool*,size_t,bool prefer_cached){
  assert(!prefer_cached);
  assert(usage==VK_BUFFER_USAGE_VERTEX_BUFFER_BIT&&ranges.size()==1&&bytes<=cpu_upload.size());
  ++allocations_made;b.buffer=H<VkBuffer>(88);b.map=cpu_upload.data();b.size=bytes;return true;};
 auto cleanup=[]{};auto reject=[](const char*s){rejected=s;return false;};
 VkPhysicalDeviceProperties fetch_limits{};fetch_limits.limits.maxVertexInputBindings=32;
 fetch_limits.limits.maxVertexInputAttributes=32;fetch_limits.limits.maxVertexInputBindingStride=2048;
 struct {bool active{};uint64_t htile_address{};}depth_attachment;
 depth_attachment.active=depth_alias;depth_attachment.htile_address=0x10100;
 std::vector<uint8_t>depth_htile_snapshot(depth_alias?4096:0);
 std::array<uint64_t,2>depth_addresses{};std::array<std::vector<uint8_t>,2>depth_guest_snapshots;
 bool snapshot_indices=true;uint32_t snapshot_max_index=draw.vertex_count-1;
 NativeBuffer index_buffer;std::array<uint16_t,3>indices{0,1,2};index_buffer.map=indices.data();
 uint64_t fetch_declared_bytes{},fetch_uploaded_bytes{};
 std::vector<VkVertexInputBindingDescription>fetch_bindings;
 std::vector<VkVertexInputAttributeDescription>fetch_attributes;
'''
        cpp += extract.block(text, '    const auto fetch_format = []')+';\n'
        cpp += extract.block(text, '    for (std::size_t i=0;i<vertex_program.vertex_fetch.attributes.size();++i) {')+'\n'
        cpp += 'VkCommandBuffer command_buffer=H<VkCommandBuffer>(29);\n'
        cpp += extract.block(text, '    for (std::size_t i=0;i<fetch_attributes.size();++i) {')
        cpp += '\nreturn true;}\n'
        old_barrier = extract.block(cpp, 'void vkCmdPipelineBarrier(')
        cpp = cpp.replace(old_barrier, old_barrier.split('{', 1)[0]+';', 1)
        cpp += r'''
void vkCmdPipelineBarrier(VkCommandBuffer,VkPipelineStageFlags source,VkPipelineStageFlags destination,
 VkDependencyFlags,unsigned n,const VkMemoryBarrier*memory,unsigned,const VkBufferMemoryBarrier*,unsigned,const VkImageMemoryBarrier*){
 ++vertex_barriers;assert(source==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT&&destination==VK_PIPELINE_STAGE_VERTEX_INPUT_BIT);
 assert(n==1&&memory->srcAccessMask==VK_ACCESS_MEMORY_WRITE_BIT&&memory->dstAccessMask==VK_ACCESS_VERTEX_ATTRIBUTE_READ_BIT);}
void dependency(FetchPresenter&presenter,const std::vector<NativeBuffer>&fetch_buffers){
 VkCommandBuffer command_buffer=H<VkCommandBuffer>(29);
'''
        barrier_start = text.index('    if (presenter.resident_buffer_flow &&\n            std::ranges::any_of(fetch_buffers,')
        cpp += text[barrier_start:text.index('\n#endif', barrier_start)]
        cpp += '\n}\nvoid transfer(Gen5DeferredDrawResources&owned,std::vector<NativeBuffer>&fetch_buffers){\n'
        cpp += extract.block(text, '        const auto take_buffer = [&](NativeBuffer& buffer) {')+';\n'
        cpp += r'''
 for(auto&buffer:fetch_buffers)take_buffer(buffer);
}
void prepare(FetchPresenter&p,Gen5PrivateOutputMappings&maps,std::vector<HostBuffer>&buffers,
 Gen5ComputeProgramInfo&program,std::vector<Gen5PrivateOutputMappings::ProducerReceipt>&receipts,
 std::array<std::array<uint8_t,4096>,3>&data){
 start(p,maps,program,buffers,receipts,data);early_observer=false;
 gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;
 for(size_t i=0;i<buffers.size();++i)producer_usage(buffers[i],true,program.buffers[i].written);
 VkCommandBuffer command=H<VkCommandBuffer>(19);VkDescriptorPool pool=H<VkDescriptorPool>(31);
 std::vector<Gen5ResidentBuffers::Pin>inputs;
 assert(QueueGen5ResidentComputeBuffers(p,program,std::span<HostBuffer>(buffers),receipts,inputs,
  read,write,&maps,command,pool)==Gen5DeferOutputResult::Protected);
 cpu_reads=allocations_made=vertex_barriers=vertex_binds=0;rejected.clear();
 for(auto&counter:g_resident_vertex_fetch_coverage)counter=0;
}
FetchProgram geometry(uint64_t address=0x10100){FetchProgram p;Gen5VertexFetch f;
 f.descriptor={uint32_t(address),uint32_t(address>>32)|(16u<<16),64,77u<<12|0xfacu};
 f.components=4;p.vertex_fetch.attributes.push_back(f);return p;}
void close(FetchPresenter&p){
 drain_results={VK_SUCCESS};drain_index=0;
 assert(DrainGen5DeferredDraws(p)==VK_SUCCESS);
 assert(RetireQueuedGen5BeforeBoundary(p));
 for(auto&weak:p.resident_buffer_sources)if(auto owner=weak.lock())assert(owner->FreezeForDeviceClose());
 held_sources.clear();p.resident_buffers.ClearLookup();expected_producer.reset();assert(!inflight&&!owners);
}
'''
        return cpp

    def test_actual_producer_fixed_fetch_offset_dependency_and_consumer_retirement(self):
        self.execute(self.fixture()+r'''
int main(){FetchPresenter p;Gen5PrivateOutputMappings maps;Gen5ComputeProgramInfo program;
 std::vector<HostBuffer>buffers;std::vector<Gen5PrivateOutputMappings::ProducerReceipt>receipts;
 std::array<std::array<uint8_t,4096>,3>data;prepare(p,maps,buffers,program,receipts,data);
 auto fetch=geometry();std::vector<NativeBuffer>native(1);
 assert(vertex_fetch(p,fetch,{},native,&maps));
 assert(!cpu_reads&&!allocations_made&&vertex_binds==1&&bound_offset==256&&bound_buffer==H<VkBuffer>(100));
 assert(native[0].readonly_pin&&!native[0].map&&native[0].size==48);
 assert(g_resident_vertex_fetch_coverage[0]==1&&g_resident_vertex_fetch_coverage[1]==1&&
  g_resident_vertex_fetch_coverage[2]==48&&g_resident_vertex_fetch_coverage[3]==0);
 dependency(p,native);assert(vertex_barriers==1);
 Gen5DeferredDrawResources owned;transfer(owned,native);
 assert(!native[0].buffer&&owned.buffers.empty()&&owned.readonly_buffer_pins.size()==1);
 // Retire the producer independently; the still-immutable resource is then
 // consumed by a distinct real draw-fence path, not the producer's test waiter.
 assert(RetireQueuedGen5BeforeBoundary(p));
 enqueue(p,200);p.deferred_draws.back().readonly_buffer_pins=std::move(owned.readonly_buffer_pins);
 expected_owners=1;accept(p);active_fence=p.deferred_draws.back().fence;
 p.resident_buffers.ClearLookup();assert(p.deferred_draws.back().readonly_buffer_pins[0]);
 close(p);
}
''')

    def test_actual_full_fetch_guards_and_original_cpu_fallback(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned scenario=0;scenario<13;++scenario){FetchPresenter p;Gen5PrivateOutputMappings maps;
 std::fprintf(stderr,"fetch refusal scenario %u\n",scenario);std::fflush(stderr);
 Gen5ComputeProgramInfo program;std::vector<HostBuffer>buffers;
 std::vector<Gen5PrivateOutputMappings::ProducerReceipt>receipts;std::array<std::array<uint8_t,4096>,3>data;
 prepare(p,maps,buffers,program,receipts,data);auto fetch=geometry();FetchDraw draw;
 std::vector<NativeBuffer>native(1);bool alias{};bool valid=true;
 if(scenario==0)p.resident_buffer_flow=false;
 if(scenario==1)p.render_capture=true;
 if(scenario==2)p.gpu_validation_scope.selected=true;
 if(scenario==3)validate_hook=[](void*,const Gen5ProtectedOutputTicket&){return false;};
 if(scenario==4)fetch=geometry(0x10101);
 if(scenario==5)pending_overlap=g_pending_colors.dirty=true;
 if(scenario==6)fetch=geometry(0x30000);
 if(scenario==7){fetch.vertex_fetch.attributes[0].descriptor[2]=2;valid=false;}
 if(scenario==8){alias=true;valid=false;}
 if(scenario==9){draw.indexed=true;draw.base_vertex=-8;valid=false;}
 if(scenario==10){format_supported=false;valid=false;}
 if(scenario==11){draw.instance_count=65;fetch.vertex_fetch.attributes[0].fetch_index=1;valid=false;}
 if(scenario==12){++p.graphics_pipeline_device_generation;}
 assert(vertex_fetch(p,fetch,draw,native,&maps,alias)==valid);
 if(valid){assert(cpu_reads==1&&allocations_made==1&&bound_buffer==H<VkBuffer>(88)&&!bound_offset);
  dependency(p,native);assert(!vertex_barriers&&!native[0].readonly_pin);}
 else{assert(!cpu_reads&&!allocations_made&&!vertex_binds&&!rejected.empty());}
 if(scenario==12)--p.graphics_pipeline_device_generation;
 pending_overlap=g_pending_colors.dirty=false;format_supported=true;validate_hook=validate_every;close(p);
}}
''')


if __name__ == '__main__':
    unittest.main()

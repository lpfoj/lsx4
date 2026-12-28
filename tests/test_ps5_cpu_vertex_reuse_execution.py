"""Actual fixed-function loop + existing CPU-byte-validated immutable cache.

Vulkan allocation/commands are doubles. This is not GPU/FPS acceptance.
The independently tested compute-resident route is unavailable in this fixture.
"""
import unittest
from tests import test_ps5_immutable_geometry_execution as geometry
from tests import test_exact_snapshot_retry_execution as extract

SOURCE = geometry.ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'


class CpuVertexReuse(unittest.TestCase):
    execute = geometry.ImmutableGeometry.execute

    def fixture(self):
        text = SOURCE.read_text()
        cpp = geometry.ImmutableGeometry().fixture()
        cpp += '#include "gen5_vertex_fetch.h"\n#include <atomic>\n'
        cpp += r'''
std::array<std::atomic<uint64_t>,4>g_cpu_vertex_fetch_coverage{};
constexpr int ANDROID_LOG_WARN=1;
template<class...T>int __android_log_print(T...){return 0;}
struct FetchPresenter:Presenter {
 VkPhysicalDevice physical_device{};bool vertex_fetch_prefix_diagnostic{};
};
bool BorrowGen5ResidentVertexBuffer(FetchPresenter&,uint64_t,size_t,
 const Gen5PendingAwareMemory&,NativeBuffer&){return false;}
bool AgcDepthRangesOverlap(uint64_t a,size_t n,uint64_t b,size_t m){return n&&m&&a<b+m&&b<a+n;}
void vkGetPhysicalDeviceFormatProperties(VkPhysicalDevice,VkFormat,VkFormatProperties*p){
 p->bufferFeatures=VK_FORMAT_FEATURE_VERTEX_BUFFER_BIT;}
VkBuffer last_bound{};
void vkCmdBindVertexBuffers(VkCommandBuffer,unsigned first,unsigned count,const VkBuffer*buffer,const VkDeviceSize*offset){
 assert(first==0&&count==1&&!*offset);last_bound=*buffer;}
struct Program{Gen5VertexFetchInfo vertex_fetch;uint32_t parameter_input_mask=1;};
struct Draw{bool native_raster_domain=true,indexed{};unsigned instance_count=1,vertex_count=3,index_size=2;
 int base_vertex{};uint64_t vertex_shader_address=1,pixel_shader_address=2;};
bool cached_memory=true;
'''
        cpp += extract.block(text, 'std::uint32_t Gen5NaturalVertexSwizzle(')+'\n'
        cpp += extract.block(text, 'bool Gen5VertexSwizzleMatches(')+'\n'
        cpp += r'''
Program program(){Program p;Gen5VertexFetch f;f.descriptor={100,16u<<16,64,77u<<12|0xfacu};
 f.components=4;p.vertex_fetch.attributes.push_back(f);return p;}
bool fetch(FetchPresenter&presenter,Program&vertex_program,Draw draw,std::vector<NativeBuffer>&fetch_buffers){
 auto pending_memory=memory;auto read_bytes=Read;void*memory_context{};
 auto create_buffer=[](NativeBuffer&b,uint64_t bytes,VkBufferUsageFlags usage,const void*,auto&&ranges,
  const void*,bool*,size_t limit,bool prefer_cached){
   assert(limit==SIZE_MAX&&ranges.size()==1&&ranges[0].bytes==bytes&&usage==VK_BUFFER_USAGE_VERTEX_BUFFER_BIT);
   ++creates;b.buffer=H<VkBuffer>(next++);b.map=new uint8_t[bytes];b.memory=(VkDeviceMemory)b.map;
   b.size=b.capacity=b.allocation_bytes=bytes;b.usage=usage;b.cached_readback=cached_memory&&prefer_cached;return true;};
 auto cleanup=[]{};auto reject=[](const char*){return false;};
 VkPhysicalDeviceProperties fetch_limits{};fetch_limits.limits.maxVertexInputBindings=32;
 fetch_limits.limits.maxVertexInputAttributes=32;fetch_limits.limits.maxVertexInputBindingStride=2048;
 struct{bool active{};uint64_t htile_address{};}depth_attachment;
 std::vector<uint8_t>depth_htile_snapshot;
 std::array<uint64_t,2>depth_addresses{};std::array<std::vector<uint8_t>,2>depth_guest_snapshots;
 bool snapshot_indices=true;uint32_t snapshot_max_index=draw.vertex_count-1;
 NativeBuffer index_buffer;uint64_t fetch_declared_bytes{},fetch_uploaded_bytes{};
 std::vector<VkVertexInputBindingDescription>fetch_bindings;
 std::vector<VkVertexInputAttributeDescription>fetch_attributes;
'''
        cpp += extract.block(text, '    const auto fetch_format = []')+';\n'
        cpp += extract.block(text, '    for (std::size_t i=0;i<vertex_program.vertex_fetch.attributes.size();++i) {')+'\n'
        cpp += 'VkCommandBuffer command_buffer=H<VkCommandBuffer>(1);\n'
        cpp += extract.block(text, '    for (std::size_t i=0;i<fetch_attributes.size();++i) {')
        cpp += '\nreturn true;}\n'
        cpp += 'struct Owned{std::vector<std::shared_ptr<const void>>readonly_buffer_pins;std::vector<NativeBuffer>buffers;};\n'
        cpp += 'void transfer(Owned&owned,NativeBuffer&source){\n'
        cpp += extract.block(text, '        const auto take_buffer = [&](NativeBuffer& buffer) {')+';\n'
        cpp += 'take_buffer(source);}\n'
        return cpp

    def test_same_cpu_vertices_reuse_real_cache_changed_bytes_get_new_owner(self):
        self.execute(self.fixture()+r'''
int main(){FetchPresenter p;auto info=program();guest_bytes.fill(7);
 std::vector<NativeBuffer>first(1),second(1),changed(1);
 assert(fetch(p,info,{},first));auto old=first[0].buffer;
 assert(first[0].readonly_pin&&reads==1&&creates==1&&last_bound==old);
 assert(fetch(p,info,{},second)&&reads==1&&creates==1&&compares==1&&last_bound==old);
 assert(g_cpu_vertex_fetch_coverage[0]==2&&g_cpu_vertex_fetch_coverage[1]==1&&
  g_cpu_vertex_fetch_coverage[2]==1024&&g_cpu_vertex_fetch_coverage[3]==1024);
 guest_bytes[16]=91;assert(fetch(p,info,{},changed));
 assert(reads==2&&creates==2&&changed[0].buffer!=old&&((uint8_t*)first[0].map)[16]==7);
 Owned consumer;transfer(consumer,first[0]);assert(!first[0].buffer&&consumer.buffers.empty());
 busy.insert((uintptr_t)old);p.graphics_readonly_buffers.ClearLookup();second.clear();assert(!destroys);
 busy.clear();consumer.readonly_buffer_pins.clear();assert(destroys==1);
 changed.clear();assert(destroys==2&&frees==2&&!p.graphics_readonly_buffers.LiveOwners());
}
''', preamble='')

    def test_disabled_capture_validation_uncached_and_invalid_index_keep_old_contract(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned mode=0;mode<6;++mode){FetchPresenter p;auto info=program();Draw draw;
 if(mode==0)p.graphics_readonly_buffers_diagnostic=false;
 if(mode==1)p.render_capture=true;if(mode==2)p.gpu_validation_scope.selected=true;
 if(mode==3)draw.native_raster_domain=false;if(mode==4)cached_memory=false;
 if(mode==5)info.vertex_fetch.attributes[0].descriptor[2]=2;
 std::vector<NativeBuffer>a(1),b(1);auto old_reads=reads,old_creates=creates;
 assert(fetch(p,info,draw,a)==(mode!=5));
 if(mode==5){assert(reads==old_reads&&creates==old_creates);continue;}
 assert(fetch(p,info,draw,b)&&reads==old_reads+2&&creates==old_creates+2);
 assert(!a[0].readonly_pin&&!b[0].readonly_pin&&!p.graphics_readonly_buffers.LiveOwners());
 private_destroy(a[0]);private_destroy(b[0]);cached_memory=true;
} }
''', preamble='')

    def test_vulkan_usage_and_generation_separate_cache_domains(self):
        self.execute(self.fixture()+r'''
int main(){FetchPresenter p;guest_bytes.fill(7);auto info=program();
 Gen5BufferBinding g;g.read=true;g.guest_address=100;g.byte_count=1024;
 auto storage=fresh(1024);SealGen5ReadonlyBuffer(p,g,storage);auto storage_handle=storage.buffer;
 std::vector<NativeBuffer>a(1),b(1);assert(fetch(p,info,{},a));
 assert(a[0].buffer!=storage_handle&&a[0].usage==VK_BUFFER_USAGE_VERTEX_BUFFER_BIT);
 ++p.graphics_pipeline_device_generation;assert(fetch(p,info,{},b)&&b[0].buffer!=a[0].buffer);
 p.graphics_readonly_buffers.ClearLookup();storage={};a.clear();b.clear();assert(destroys==3);
}
''', preamble='')


if __name__ == '__main__':
    unittest.main()

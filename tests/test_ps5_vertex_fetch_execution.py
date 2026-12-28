"""Execute the production leased AGC metadata bridge and extent rules."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class VertexFetchExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_used_prefix_matches_every_fixed_function_fetch(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_vertex_fetch.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <cstring>
using namespace Lsx4::Ps5Desktop;
int main(){
 for(unsigned element:{1u,2u,4u,8u,12u,16u})for(unsigned stride:{0u,16u,32u,512u}){
  Gen5VertexFetch f;f.descriptor={0x1000,stride<<16,2000,0};
  uint64_t declared=0;assert(Gen5VertexByteExtent(f,element,declared));
  std::vector<uint8_t> guest(declared);
  for(size_t i=0;i<guest.size();++i)guest[i]=uint8_t(i*13+9);
  // Nonindexed, indexed (including a hole), and per-instance domains.
  for(const auto& indices:{std::vector<unsigned>{0,1,2},std::vector<unsigned>{3,900,11,0},
      std::vector<unsigned>{0,1,2,3,4,5,6},std::vector<unsigned>{1999}}){
   uint64_t last=0;for(auto index:indices)if(index>last)last=index;
   uint64_t used=0;assert(Gen5VertexUsedByteExtent(f,element,last,used));
   assert(used<=declared&&used==(stride?last*stride+element:element));
   std::vector<uint8_t> uploaded(used+8,0xac);memcpy(uploaded.data(),guest.data(),used);
   for(auto index:indices){const size_t offset=size_t(index)*stride;
    assert(offset+element<=used);
    assert(memcmp(uploaded.data()+offset,guest.data()+offset,element)==0);
   }
   for(size_t i=used;i<uploaded.size();++i)assert(uploaded[i]==0xac);
   // A fresh guest mutation is consumed on the next upload; no content cache.
   guest[0]^=0xff;memcpy(uploaded.data(),guest.data(),used);assert(uploaded[0]==guest[0]);
  }
  uint64_t rejected=0xabcdef;
  if(stride){assert(!Gen5VertexUsedByteExtent(f,element,2000,rejected));assert(rejected==0xabcdef);
   assert(!Gen5VertexUsedByteExtent(f,element,UINT64_MAX,rejected));}
  else assert(Gen5VertexUsedByteExtent(f,element,UINT64_MAX,rejected)&&rejected==element);
 }
 Gen5VertexFetch f;f.descriptor={0x1000,16u<<16,0,0};uint64_t out=123;
 assert(!Gen5VertexUsedByteExtent(f,16,0,out)&&out==123);
 f.descriptor[2]=UINT32_MAX;assert(!Gen5VertexUsedByteExtent(f,16,0,out)&&out==123);
 f.descriptor[2]=10;f.descriptor[1]=8u<<16;
 assert(!Gen5VertexUsedByteExtent(f,16,0,out)&&out==123);
 assert(!Gen5VertexUsedByteExtent(f,0,0,out)&&out==123);
}
''')

    def test_prefix_gate_preserves_original_alias_validation_and_real_draw_domain(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        draw=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('draw.native_raster_domain && presenter.vertex_fetch_prefix_diagnostic',draw)
        self.assertLess(draw.index('htile-vertex-fetch-alias-contract'),draw.index('Gen5VertexUsedByteExtent('))
        self.assertLess(draw.index('depth-vertex-fetch-alias-contract'),draw.index('Gen5VertexUsedByteExtent('))
        self.assertLess(draw.index('last>=fetch.descriptor[2]'),draw.index('Gen5VertexUsedByteExtent('))
        self.assertIn('memory_context,address,fetch_buffers[i].map,static_cast<std::size_t>(bytes)',draw)


        self.assertIn('std::max(draw.instance_count, 1u), 0, draw.base_vertex, 0)',draw)
        self.assertIn('static_cast<std::int64_t>(last) + draw.base_vertex',draw)
        self.assertLess(draw.index('vertex-fetch-negative-base'),draw.index('Gen5VertexUsedByteExtent('))

    def test_index_snapshot_maximum_unaligned_complete_and_restart_bits(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_vertex_fetch.h').as_posix()
        snapshot=(ROOT/'src/executor/ps5_desktop/gen5_attachment_snapshot.h').as_posix()
        self.execute('#include "'+header+'"\n#include "'+snapshot+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 for(unsigned width:{2u,4u})for(unsigned count:{1u,3u,24192u}){
  std::vector<uint8_t> data(size_t(width)*count+2,0xac);uint32_t expected=0;
  for(unsigned i=0;i<count;++i){uint32_t v=(i*719+65500)&(width==2?0xffffu:0xffffffffu);
   if(v>expected)expected=v;memcpy(data.data()+1+size_t(i)*width,&v,width);}
  uint32_t maximum=0;std::span<const uint8_t> input{data.data()+1,size_t(width)*count};
  assert(Gen5MaximumIndex(input,width,count,maximum)&&maximum==expected);
  assert(data.front()==0xac&&data.back()==0xac);
  maximum=0xabc;
  assert(!Gen5MaximumIndex(input.first(input.size()-1),width,count,maximum)&&maximum==0xabc);
  assert(!Gen5MaximumIndex(input,width,count+1,maximum)&&maximum==0xabc);
 }
 std::array<uint8_t,4> ones{255,255,255,255};uint32_t maximum=0;
 assert(Gen5MaximumIndex(ones,4,1,maximum)&&maximum==UINT32_MAX);
 assert(Gen5MaximumIndex(ones,2,2,maximum)&&maximum==65535);
 maximum=123;assert(!Gen5MaximumIndex(ones,1,4,maximum)&&maximum==123);
 assert(!Gen5MaximumIndex({},2,0,maximum)&&maximum==123);
 assert(!Gen5MaximumIndex(ones,4,UINT32_MAX,maximum)&&maximum==123);
 Gen5AttachmentSnapshotPool pool(8192,2);Gen5AttachmentSnapshot snapshot;
 unsigned reads=0;std::array<uint16_t,3> guest{3,7,2};
 auto read=[&](void*p,size_t n){++reads;memcpy(p,guest.data(),n);return true;};
 assert(snapshot.Read(&pool,sizeof(guest),read));
 assert(Gen5MaximumIndex(snapshot,2,3,maximum)&&maximum==7);
 guest[1]=9; // Source mutation after admission cannot change this draw's upload.
 std::array<uint16_t,3> gpu{};memcpy(gpu.data(),snapshot.data(),snapshot.size());
 assert(gpu[1]==7&&reads==1);
 assert(snapshot.Read(&pool,sizeof(guest),read));
 assert(Gen5MaximumIndex(snapshot,2,3,maximum)&&maximum==9&&reads==2);
 assert(!snapshot.Read(&pool,6,[](void*p,size_t){memset(p,1,2);return false;}));
 maximum=123;assert(!Gen5MaximumIndex(snapshot,2,3,maximum)&&maximum==123);
}
''')

    def test_cached_index_path_scans_same_snapshot_once_before_upload(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        draw=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('draw.native_raster_domain && presenter.index_snapshot_diagnostic',draw)
        self.assertEqual(draw.count('Gen5MaximumIndex('),1)
        self.assertLess(draw.index('Gen5MaximumIndex('),draw.index('VK_BUFFER_USAGE_INDEX_BUFFER_BIT'))
        self.assertIn('VK_BUFFER_USAGE_INDEX_BUFFER_BIT, snapshot_indices ? index_snapshot.data() : nullptr',draw)
        self.assertIn('(!snapshot_indices && !read_bytes(',draw)
        self.assertIn('if (!fetch.fetch_index && draw.indexed && snapshot_indices)',draw)
        self.assertIn('last=snapshot_max_index;',draw)
        self.assertIn('if (stride && last>=fetch.descriptor[2])',draw)

    def test_production_index_upload_uses_exclusive_initialization_modes(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        graphics=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        end=graphics.index('const std::array<Gen5CompleteUploadRange, 1> index_upload')
        start=graphics.rfind('if (draw.indexed) {',0,end)
        upload=execution.block(graphics[start:],'if (draw.indexed) {')
        headers=''.join('#include "'+(ROOT/'src/executor/ps5_desktop'/name).as_posix()+'"\n'
            for name in ('gen5_vertex_fetch.h','gen5_attachment_snapshot.h','gen5_upload_initialization.h'))
        self.execute(headers+r'''
#include <cassert>
#include <algorithm>
using namespace Lsx4::Ps5Desktop;
int main(){
 for(bool snapshot_indices:{false,true})for(bool optimize:{false,true})
 for(bool read_success:{false,true})for(unsigned width:{2u,4u})for(unsigned count:{1u,3u,24192u}){
  struct Draw {bool indexed; unsigned index_size,vertex_count; uint64_t index_address;}
   draw{true,width,count,0x1000};
  std::vector<uint8_t> guest(size_t(width)*count);
  uint32_t expected_max=0;
  for(unsigned i=0;i<count;++i){uint32_t value=(i*719+7)&0xffff;
   memcpy(guest.data()+size_t(i)*width,&value,width);expected_max=std::max(expected_max,value);}
  Gen5AttachmentSnapshotPool pool(1024*1024,2);auto* attachment_pool=&pool;
  Gen5AttachmentSnapshot index_snapshot;uint32_t snapshot_max_index=0;
  struct Buffer {void* map{};std::vector<uint8_t> bytes;} index_buffer;
  constexpr unsigned VK_BUFFER_USAGE_INDEX_BUFFER_BIT=0x40;
  void* memory_context=nullptr;unsigned reads=0,creates=0,cleanups=0;
  auto read_bytes=[&](void*,uint64_t address,void* out,size_t bytes){
   assert(address==draw.index_address&&bytes==guest.size());++reads;
   memcpy(out,guest.data(),read_success?bytes:1);return read_success;
  };
  auto create_buffer=[&](Buffer& buffer,size_t size,unsigned usage,const void* initial,
      std::span<const Gen5CompleteUploadRange> ranges){
   ++creates;assert(usage==VK_BUFFER_USAGE_INDEX_BUFFER_BIT);
   buffer.bytes.assign(std::max(size,size_t(4))+8,0xac);buffer.map=buffer.bytes.data()+4;
   return InitializeGen5MappedUpload({static_cast<uint8_t*>(buffer.map),buffer.bytes.size()-8},
       size,initial,ranges,optimize);
  };
  auto cleanup=[&]{++cleanups;};auto reject=[](const char*){return false;};
  auto execute=[&]()->bool{
'''+upload+r'''
   return true;
  };
  assert(execute()==read_success);assert(reads==1);
  assert(cleanups==unsigned(!read_success));
  assert(creates==unsigned(!snapshot_indices||read_success));
  if(read_success){
   assert(memcmp(index_buffer.map,guest.data(),guest.size())==0);
   for(size_t i=0;i<4;++i)assert(index_buffer.bytes[i]==0xac);
   for(size_t i=index_buffer.bytes.size()-4;i<index_buffer.bytes.size();++i)
    assert(index_buffer.bytes[i]==0xac);
   for(size_t i=guest.size();i<index_buffer.bytes.size()-8;++i)
    assert(static_cast<uint8_t*>(index_buffer.map)[i]==0);
   if(snapshot_indices)assert(snapshot_max_index==expected_max);
  }
 }
}
''')

    def test_packed_formats_match_upstream_without_weakening_extent_checks(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        mapping=execution.block(source,'const auto fetch_format =')+';'
        header=(ROOT/'externals/vulkan-headers/include/vulkan/vulkan_core.h').read_text()
        enums=execution.block(header,'typedef enum VkFormat {')+' VkFormat;'
        self.execute('#include <cstdint>\n#include <cassert>\n#include <array>\n'+enums+'\nint main(){\n'+mapping+r'''
 uint32_t bytes=0;
 assert(fetch_format(36,bytes)==VK_FORMAT_B10G11R11_UFLOAT_PACK32 && bytes==4);
 assert(fetch_format(50,bytes)==VK_FORMAT_A2B10G10R10_UNORM_PACK32 && bytes==4);
 assert(fetch_format(74,bytes)==VK_FORMAT_R32G32B32_SFLOAT && bytes==12);
 // Opposite layouts and integer packed formats are NOT aliases of UNorm.
 for(auto format:std::array<unsigned,8>{30u,37u,43u,44u,49u,54u,55u,78u})
  assert(fetch_format(format,bytes)==VK_FORMAT_UNDEFINED && bytes==0);
}
''')

    def test_nested_snapshot_format_offset_and_failure_publication(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_vertex_fetch.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <cstring>
#include <map>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::map<uint64_t,uint8_t> memory;
 auto put=[&](uint64_t addr,auto value){const auto* p=(const uint8_t*)&value;for(size_t i=0;i<sizeof(value);++i)memory[addr+i]=p[i];};
 auto read=[&](uint64_t addr,void* out,size_t bytes){
   for(size_t i=0;i<bytes;++i)if(!memory.count(addr+i))return false;
   for(size_t i=0;i<bytes;++i)((uint8_t*)out)[i]=memory[addr+i];return true;
 };
 const uint64_t header=0x1000,code=0x5000,ud=0x2000,direct=0x3000,sem=0x4000,at=0x6000,bt=0x7000;
 put(header,uint32_t(0x34333231));put(header+4,uint32_t(0x18));
 put(header+8,ud);put(header+0x10,code);put(header+0x30,sem);put(header+0x50,uint32_t(1));
 put(ud,direct);put(ud+44,uint16_t(11));
 for(unsigned i=0;i<11;++i)put(direct+i*2,uint16_t(0xffff));
 put(direct+8*2,uint16_t(0));put(direct+10*2,uint16_t(2));
 std::array<uint32_t,16> user{};user[0]=uint32_t(bt);user[2]=uint32_t(at);
 put(sem,uint32_t(3|(7<<8)|(4<<16)));
 put(at+3*4,uint32_t(2|(311<<5)|(12<<14)));
 put(bt+2*16,uint32_t(0xfffffff8));put(bt+2*16+4,uint32_t((32<<16)|5));
 put(bt+2*16+8,uint32_t(10));put(bt+2*16+12,uint32_t(0));
 Gen5VertexFetchInfo out;std::string error;
 assert(ResolveGen5VertexFetch(header,code,user,read,out,error));
 assert(out.embedded&&out.buffer_reg==0&&out.attrib_reg==2&&out.attributes.size()==1);
 const auto original=out.attributes[0];
 assert(original.descriptor[0]==4&&original.descriptor[1]==((32<<16)|6));
 assert(original.descriptor[3]==((77<<12)|0xfac));
 assert(original.semantic==3&&original.register_start==7&&original.components==4);
 uint64_t bytes=0;assert(Gen5VertexByteExtent(original,16,bytes)&&bytes==304);
 // A table mutation with stable pointers must be observed, not cached by pointer.
 put(at+3*4,uint32_t(2|(298<<5)|(4<<14)|(1<<26)));
 assert(ResolveGen5VertexFetch(header,code,user,read,out,error));
 assert(out.attributes[0].fetch_index==1&&((out.attributes[0].descriptor[3]>>12)&127)==74);
 const auto good=out.attributes[0];
 // No partial or bogus guest span becomes a host pointer, or mutates output.
 memory.erase(bt+2*16+15);
 assert(!ResolveGen5VertexFetch(header,code,user,read,out,error));
 assert(out.attributes[0].descriptor==good.descriptor);
 put(bt+2*16+12,uint32_t(0));put(sem,uint32_t(3|(7<<8)|(4<<16)|(1<<25)));
 assert(!ResolveGen5VertexFetch(header,code,user,read,out,error));
 put(sem,uint32_t(3|(7<<8)|(4<<16)));put(direct+10*2,uint16_t(15));
 assert(!ResolveGen5VertexFetch(header,code,user,read,out,error));
 put(direct+10*2,uint16_t(2));put(header+0x10,code+256);
 assert(!ResolveGen5VertexFetch(header,code,user,read,out,error));
 put(header+0x10,code);put(at+3*4,uint32_t(2|(299<<5)));
 assert(!ResolveGen5VertexFetch(header,code,user,read,out,error));
 put(header+0x50,uint32_t(257));assert(!ResolveGen5VertexFetch(header,code,user,read,out,error));
 put(header+0x50,uint32_t(1));
 put(ud+44,uint16_t(12));assert(!ResolveGen5VertexFetch(header,code,user,read,out,error));
 assert(ResolveGen5VertexFetch(0,code,user,read,out,error)&&!out.embedded&&out.attributes.empty());
 auto x=original;x.descriptor[2]=0;assert(!Gen5VertexByteExtent(x,16,bytes));
 x=original;x.descriptor[1]=(8<<16)|5;assert(!Gen5VertexByteExtent(x,16,bytes));
 x=original;x.descriptor[2]=UINT32_MAX;assert(!Gen5VertexByteExtent(x,16,bytes));
 x=original;x.descriptor[1]=5;assert(Gen5VertexByteExtent(x,16,bytes)&&bytes==16);
}
''')

    def test_real_pipeline_and_fresh_nested_snapshot_are_connected(self):
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        create=execution.block(runtime,'bool TryCreateAgcShader(')
        self.assertIn('g_agc_shader_headers.Insert(code_address, header_address)',create)
        probe=execution.block(runtime,'const auto probe_graphics_stage =')
        self.assertLess(probe.index('ResolveGen5VertexFetch('),probe.index('graphics_probe_cache.Find('))
        self.assertIn('for (const auto word : attribute.descriptor)',probe)
        self.assertIn('request.vertex_fetch = std::move(vertex_fetch)',probe)
        wrapper=(ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text()
        self.assertIn('vertex_input.fetch_embedded = true',wrapper)
        self.assertIn('program_info->vertex_fetch = request.vertex_fetch',wrapper)
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        draw=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('VK_FORMAT_FEATURE_VERTEX_BUFFER_BIT',draw)
        self.assertIn('maxVertexInputBindings',draw)
        self.assertIn('Gen5VertexByteExtent(',draw)
        self.assertIn('vkCmdBindVertexBuffers(command_buffer',draw)
        self.assertIn('last>=fetch.descriptor[2]',draw)
        self.assertIn('destroy_buffer(buffer)',draw)


if __name__=='__main__':unittest.main()

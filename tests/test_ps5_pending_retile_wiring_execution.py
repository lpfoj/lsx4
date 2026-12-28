"""Execute the actual pending publisher with bounded Vulkan command doubles."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'


class PendingRetileWiring(unittest.TestCase):
    def execute(self, source):
        compiler,env,msvc=execution.compiler_command()
        include=str(ROOT/'externals/vulkan-headers/include')
        with tempfile.TemporaryDirectory(prefix='lsx4-pending-retile-') as directory:
            cpp,exe=Path(directory)/'test.cpp',Path(directory)/'test.exe'
            cpp.write_text(source)
            args=[str(cpp),'/I'+include,f'/Fe:{exe}'] if msvc else [str(cpp),'-I',include,'-o',str(exe)]
            result=subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(exe)],cwd=directory,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_actual_publisher_one_submission_fresh_padding_failures_and_resource_retirement(self):
        source=SOURCE.read_text()
        structs='\n'.join(execution.block(source,n)+';' for n in (
            'struct Gen5PendingColor {','struct Gen5PendingColors {'))
        transforms='\n'.join(execution.block(source,n) for n in (
            'bool GetGen5SwizzlePattern(', 'std::size_t Gen5GuestImageStorageBytes(',
            'bool TransformGen5GuestImage('))
        publisher=execution.block(source,'bool PublishGen5PendingColorsLocked(').replace(
            'TransformGen5GuestImage(','CountedTransform(')
        self.execute('#define VK_NO_PROTOTYPES 1\n#include "'+
            (ROOT/'externals/vulkan-headers/include/vulkan/vulkan.h').as_posix()+'"\n#include "'+
            (ROOT/'src/executor/ps5_desktop/gen5_pending_preserved_publication.h').as_posix()+'"\n#include "'+
            (ROOT/'src/executor/ps5_desktop/gen5_color_retile_plan.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <cstdio>
#include <string>
#include <type_traits>
using namespace Lsx4::Ps5Desktop;
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
using Gen5ImageAllocationKey=std::array<uint64_t,16>;
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
using VulkanGen5ReadPreservedBytes=bool(*)(void*,uint64_t,std::span<uint8_t>,std::span<const Gen5PendingRetileRun>,std::span<uint8_t>);
template<class T>T H(unsigned n){if constexpr(std::is_pointer_v<T>)return reinterpret_cast<T>(uintptr_t(n));else return T(n);}
template<class T>unsigned I(T n){if constexpr(std::is_pointer_v<T>)return unsigned(reinterpret_cast<uintptr_t>(n));else return unsigned(n);}
unsigned next_id=1,mode=0,creates=0,submits=0,dispatches=0,color_cpu=0;
bool inflight=false,retired=false,ensured=false;
std::vector<unsigned> order;
std::array<size_t,256> buffer_sizes{};
std::array<VkDeviceMemory,256> buffer_memory{};
std::array<std::vector<uint8_t>,256> allocations;
std::array<std::array<VkDescriptorBufferInfo,2>,256> descriptors{};
std::array<uint32_t,8> push{};VkDescriptorSet bound{};
std::vector<uint8_t> linear_color,linear_depth,fresh_color,fresh_depth,published_color,published_depth;
unsigned read_count=0,write_count=0,htile_count=0;
unsigned preserved_count=0;size_t preserved_read_bytes=0;
struct Probe{void Append(const std::string&,bool){}};
int g_driver_dispatch{};
struct Pipeline {
 VkDescriptorSetLayout set_layout=H<VkDescriptorSetLayout>(11);
 VkPipelineLayout layout=H<VkPipelineLayout>(12);VkPipeline pipeline=H<VkPipeline>(13);
 bool Ensure(int,VkDevice){ensured=true;return mode!=10;}
};
struct Presenter {
 VkDevice device=H<VkDevice>(1);VkCommandPool command_pool=H<VkCommandPool>(1);
 bool permanently_failed=false,pending_retile_diagnostic=true,queue_supports_compute=true,wide_swizzle_diagnostic=false;
 VkPhysicalDeviceProperties physical_properties{};
 Pipeline color_retile_pipeline;Gen5PendingRetileCoverageCache pending_retile_coverage;
 Gen5PendingRetileVerification pending_retile_verification;
 Gen5SnapshotScratch gen5_snapshot_scratch;Probe* allocation_probe{};
 uint64_t pending_retile_candidates{},pending_retile_outputs{},pending_retile_bytes{},pending_retile_cached_outputs{};
 bool pending_padding_direct_diagnostic=false;
 Gen5PendingPreservedVerification pending_padding_direct_verification;
 uint64_t pending_padding_direct_outputs{},pending_padding_direct_read_bytes{},pending_padding_direct_scratch_avoided_bytes{};
};
constexpr int ANDROID_LOG_ERROR=1;
template<class...T>void __android_log_print(T...){}
template<class...T>void ImageBarrier(T...){}
template<class...T>void LogFailure(T...){}
template<class...T>void SetVulkanSubmitLabel(T...){}
bool Ps5TitleScopedDiagnosticEnabled(const char*){return true;}
bool read_preserved(void*,uint64_t address,std::span<uint8_t> output,
 std::span<const Gen5PendingRetileRun> active,std::span<uint8_t> oracle) {
 assert(retired&&!inflight&&address==1000);++preserved_count;
 if(mode==14){size_t end=0;for(auto run:active){if(run.offset>end){output[end]=0x19;return false;}end=run.offset+run.bytes;}
  assert(end<output.size());output[end]=0x19;return false;} // Only private padding changed before refusal.
 preserved_read_bytes+=oracle.empty()?fresh_color.size()-linear_color.size():fresh_color.size();
 return Gen5ReadPreservedRangesFromSource(fresh_color,output,active,oracle);
}
VulkanGen5ReadPreservedBytes ResolveVulkanGen5ReadPreservedBytes(VulkanGen5ReadBytes) {
 return mode==13?nullptr:&read_preserved;
}
VkResult DrainGen5DeferredDraws(Presenter&){return VK_SUCCESS;}
VkResult vkCreateBuffer(VkDevice,const VkBufferCreateInfo* info,const void*,VkBuffer* out){
 ++creates;
 if((mode==1&&creates==1)||(mode==2&&creates==2))return VK_ERROR_OUT_OF_DEVICE_MEMORY;
 *out=H<VkBuffer>(next_id++);buffer_sizes[I(*out)]=size_t(info->size);return VK_SUCCESS;
}
void vkGetBufferMemoryRequirements(VkDevice,VkBuffer buffer,VkMemoryRequirements* out){
 out->size=buffer_sizes[I(buffer)];out->alignment=64;out->memoryTypeBits=1;
}
VkResult AllocateGen5HostMemory(Presenter&,const VkMemoryRequirements& req,bool,VkDeviceMemory& memory,bool* cached=nullptr){
 memory=H<VkDeviceMemory>(next_id++);allocations[I(memory)].assign(size_t(req.size),0x96);
 if(cached)*cached=true;return VK_SUCCESS;
}
VkResult vkBindBufferMemory(VkDevice,VkBuffer buffer,VkDeviceMemory memory,VkDeviceSize){buffer_memory[I(buffer)]=memory;return VK_SUCCESS;}
VkResult vkMapMemory(VkDevice,VkDeviceMemory memory,VkDeviceSize,VkDeviceSize,VkMemoryMapFlags,void** out){*out=allocations[I(memory)].data();return VK_SUCCESS;}
void vkUnmapMemory(VkDevice,VkDeviceMemory){assert(!inflight);}
void vkDestroyBuffer(VkDevice,VkBuffer,const void*){assert(!inflight);}
void vkFreeMemory(VkDevice,VkDeviceMemory,const void*){assert(!inflight);}
void vkDestroyDescriptorPool(VkDevice,VkDescriptorPool,const void*){assert(!inflight);}
VkResult vkCreateDescriptorPool(VkDevice,const VkDescriptorPoolCreateInfo*,const void*,VkDescriptorPool* out){
 if(mode==3)return VK_ERROR_OUT_OF_DEVICE_MEMORY;*out=H<VkDescriptorPool>(next_id++);return VK_SUCCESS;
}
VkResult vkAllocateDescriptorSets(VkDevice,const VkDescriptorSetAllocateInfo* info,VkDescriptorSet* out){
 for(unsigned i=0;i<info->descriptorSetCount;++i)out[i]=H<VkDescriptorSet>(next_id++);return VK_SUCCESS;
}
void vkUpdateDescriptorSets(VkDevice,uint32_t count,const VkWriteDescriptorSet* writes,uint32_t,const VkCopyDescriptorSet*){
 for(unsigned i=0;i<count;++i)descriptors[I(writes[i].dstSet)][writes[i].dstBinding]=*writes[i].pBufferInfo;
}
VkResult vkAllocateCommandBuffers(VkDevice,const VkCommandBufferAllocateInfo*,VkCommandBuffer* out){*out=H<VkCommandBuffer>(next_id++);return VK_SUCCESS;}
void vkFreeCommandBuffers(VkDevice,VkCommandPool,uint32_t,const VkCommandBuffer*){assert(!inflight);}
VkResult vkCreateFence(VkDevice,const VkFenceCreateInfo*,const void*,VkFence* out){*out=H<VkFence>(next_id++);return VK_SUCCESS;}
void vkDestroyFence(VkDevice,VkFence,const void*){assert(!inflight);}
VkResult vkBeginCommandBuffer(VkCommandBuffer,const VkCommandBufferBeginInfo*){return VK_SUCCESS;}
VkResult vkEndCommandBuffer(VkCommandBuffer){return VK_SUCCESS;}
void vkCmdCopyImageToBuffer(VkCommandBuffer,VkImage image,VkImageLayout,VkBuffer buffer,uint32_t,const VkBufferImageCopy* copy){
 const auto& input=I(image)==100?linear_color:linear_depth;
 auto& destination=allocations[I(buffer_memory[I(buffer)])];
 assert(copy->bufferOffset+input.size()<=destination.size());
 std::memcpy(destination.data()+copy->bufferOffset,input.data(),input.size());order.push_back(1);
}
void vkCmdPipelineBarrier(VkCommandBuffer,VkPipelineStageFlags from,VkPipelineStageFlags to,
 VkDependencyFlags,uint32_t,const VkMemoryBarrier* barrier,uint32_t,const VkBufferMemoryBarrier*,uint32_t,const VkImageMemoryBarrier*){
 if(to==VK_PIPELINE_STAGE_HOST_BIT&&dispatches){
  assert((from&VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT)&&(barrier->srcAccessMask&VK_ACCESS_SHADER_WRITE_BIT));
 }
}
void vkCmdBindPipeline(VkCommandBuffer,VkPipelineBindPoint,VkPipeline){}
void vkCmdBindDescriptorSets(VkCommandBuffer,VkPipelineBindPoint,VkPipelineLayout,uint32_t,uint32_t,const VkDescriptorSet* set,uint32_t,const uint32_t*){bound=*set;}
void vkCmdPushConstants(VkCommandBuffer,VkPipelineLayout,VkShaderStageFlags,uint32_t,uint32_t bytes,const void* data){assert(bytes==32);std::memcpy(push.data(),data,32);}
void vkCmdDispatch(VkCommandBuffer,uint32_t,uint32_t,uint32_t){
 ++dispatches;order.push_back(2);auto binding=descriptors[I(bound)];
 const auto& input=allocations[I(buffer_memory[I(binding[0].buffer)])];
 auto& output=allocations[I(buffer_memory[I(binding[1].buffer)])];
 const auto* words=reinterpret_cast<const uint32_t*>(input.data()+binding[0].offset);
 auto [w,h,b,table,count,linear_slice,tiled_slice,source_word]=push;
 for(uint32_t word=0;word<count;++word){
  uint32_t byte=word*4,z=byte/linear_slice,local=byte%linear_slice,pixel=local/b,x=pixel%w,y=pixel/w;
  uint32_t address=z*tiled_slice+(words[table+x]^words[table+w+y]^words[table+w+2*h+z])+
   words[table+w+h+y]+local%b;
  assert(size_t(address)+4<=output.size());std::memcpy(output.data()+address,&words[source_word+word],4);
 }
 if(mode==6||mode==15)output[0]^=1;
}
VkResult SubmitCommandBuffersAndRetire(Presenter&,std::span<const VkCommandBuffer> cmds,VkFence,bool boundary,uint64_t packets,uint64_t){
 assert(cmds.size()==1&&boundary&&packets==1);++submits;inflight=true;order.push_back(3);
 // Model a padding writer between submit and the old retirement boundary.
 for(size_t i=0;i<fresh_color.size();++i)fresh_color[i]^=0x3b;
 inflight=false;retired=true;return mode==4||mode==16?VK_ERROR_DEVICE_LOST:VK_SUCCESS;
}
''' + structs + '\nGen5PendingColors g_pending_colors;\n' + transforms + r'''
bool CountedTransform(bool to,std::span<const uint8_t> src,std::span<uint8_t> dst,unsigned tile,unsigned w,unsigned h,
 unsigned b,bool native,unsigned slice,bool materialize,bool zero=true,bool local=true,bool padding=false,bool wide=false){
 if(tile==27)++color_cpu;return TransformGen5GuestImage(to,src,dst,tile,w,h,b,native,slice,materialize,zero,local,padding,wide);
}
bool read(void*,uint64_t address,void* output,size_t size){
 assert(retired&&!inflight);++read_count;order.push_back(4);
 if(mode==5)return false;const auto& input=address==1000?fresh_color:fresh_depth;
 assert(input.size()==size);std::memcpy(output,input.data(),size);return true;
}
bool write(void*,uint64_t address,const void* input,size_t size){
 assert(retired&&!inflight);++write_count;order.push_back(5);
 auto* begin=static_cast<const uint8_t*>(input);
 if(address==3000){++htile_count;assert(size==8&&published_color.size()&&published_depth.size());
  uint32_t word{};std::memcpy(&word,begin,4);assert(word==0x11223344);return true;}
 auto& output=address==1000?published_color:published_depth;output.assign(begin,begin+size);return true;
}
''' + publisher + r'''
int main(){
 for(mode=0;mode<19;++mode){
  next_id=1;creates=submits=dispatches=color_cpu=read_count=write_count=htile_count=0;
  preserved_count=0;preserved_read_bytes=0;
  inflight=retired=ensured=false;order.clear();published_color.clear();published_depth.clear();
  Presenter presenter;auto& limits=presenter.physical_properties.limits;
  limits.maxComputeWorkGroupInvocations=128;limits.maxComputeWorkGroupSize[0]=128;
  limits.maxComputeWorkGroupCount[0]=65535;limits.maxComputeWorkGroupCount[1]=65535;
  limits.maxPerStageDescriptorStorageBuffers=2;limits.maxDescriptorSetStorageBuffers=2;
  limits.maxPushConstantsSize=32;limits.minStorageBufferOffsetAlignment=256;limits.maxStorageBufferRange=128u*1024u*1024u;
  if(mode==7)presenter.queue_supports_compute=false;
  if(mode==8)presenter.pending_retile_verification.remaining=0;
  if(mode>=11){presenter.pending_padding_direct_diagnostic=true;presenter.pending_retile_verification.remaining=0;}
  if(mode==12)presenter.pending_padding_direct_verification.remaining=0;
  if(mode==17)presenter.pending_retile_verification.remaining=16;
  if(mode==18)presenter.pending_retile_diagnostic=false;
  if(mode==9)presenter.pending_retile_diagnostic=false;
  g_pending_colors={};auto& pending=g_pending_colors;
  pending.active=pending.dirty=true;pending.device=presenter.device;pending.mask=1;pending.width=640;pending.height=360;
  auto& color=pending.slots[0];color.address=1000;color.image=H<VkImage>(100);color.tile=27;color.element_bytes=4;
  color.linear_size=640*360*4;color.guest_size=Gen5GuestImageStorageBytes(640,360,27,4);
  pending.depth=true;pending.depth_image.image=H<VkImage>(101);pending.depth_aspect=VK_IMAGE_ASPECT_DEPTH_BIT;
  pending.depth_addresses[0]=2000;pending.depth_tiles[0]=24;pending.depth_bytes[0]=4;
  pending.depth_publish[0]=true;pending.depth_linear_sizes[0]=color.linear_size;
  pending.depth_guest_sizes[0]=Gen5GuestImageStorageBytes(640,360,24,4);
  pending.htile_address=3000;pending.htile_bytes=8;pending.htile_word=0x11223344;
  linear_color.resize(color.linear_size);linear_depth.resize(color.linear_size);
  for(size_t i=0;i<linear_color.size();++i){linear_color[i]=uint8_t(i*31u^(i>>5));linear_depth[i]=uint8_t(i*17u);}
  fresh_color.assign(color.guest_size,0xa3);fresh_depth.assign(pending.depth_guest_sizes[0],0x71);
  bool witness=true;bool result=PublishGen5PendingColorsLocked(presenter,read,write,nullptr,&witness);
  assert(submits==1&&!inflight);
  if(mode==4||mode==5||mode==16){assert(!result&&!witness&&pending.dirty&&pending.publishes==0&&htile_count==0&&preserved_count==0);continue;}
  assert(result&&witness&&!pending.dirty&&pending.publishes==1&&htile_count==1);
  const bool direct=mode==11||mode==12||mode==15;
  assert(read_count==unsigned(direct?1:2));
  auto expected=fresh_color;assert(TransformGen5GuestImage(false,linear_color,expected,27,640,360,4,true));
  assert(published_color==expected || (std::fprintf(stderr,"color mismatch mode=%u\n",mode),false));
  expected=fresh_depth;assert(TransformGen5GuestImage(false,linear_depth,expected,24,640,360,4,true));
  assert(published_depth==expected);
  const bool optimized=mode==0||mode==6||mode==8||(mode>=11&&mode!=18);
  assert(dispatches==unsigned(optimized));
  if(mode==8||mode==12||mode==13||mode==14)assert(color_cpu==0&&presenter.pending_retile_outputs==1);
  else assert(color_cpu==1);
  if(mode==6)assert(presenter.pending_retile_verification.disabled&&presenter.pending_retile_outputs==0);
  if(mode==11||mode==12){assert(presenter.pending_padding_direct_outputs==1&&presenter.pending_retile_outputs==1);
   assert(presenter.pending_retile_cached_outputs==1);
   assert(preserved_count==1&&presenter.pending_padding_direct_read_bytes==preserved_read_bytes);
   assert(preserved_read_bytes==(mode==12?61440u:983040u));
   assert(presenter.pending_padding_direct_verification.remaining==(mode==12?0u:15u));
   assert(presenter.pending_padding_direct_scratch_avoided_bytes==(mode==12?983040u:0u));}
  if(mode==15)assert(presenter.pending_padding_direct_verification.disabled&&
   !presenter.pending_retile_verification.disabled&&presenter.pending_retile_outputs==0&&presenter.pending_padding_direct_outputs==0);
  if(mode==13||mode==14||mode==17||mode==18)assert(presenter.pending_padding_direct_outputs==0);
  auto first_read=std::find(order.begin(),order.end(),4);
  assert(std::find(order.begin(),first_read,3)!=first_read);
  if(optimized)assert(std::find(order.begin(),first_read,2)!=first_read);
 }
}
''')


if __name__=='__main__':
    unittest.main()

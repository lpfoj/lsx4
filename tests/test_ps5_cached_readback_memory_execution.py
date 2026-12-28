"""Execute the real PS5 memory selection/allocation policy with Vulkan doubles."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class CachedReadbackMemory(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_requirements_original_fallback_and_allocation_failures(self):
        source = SOURCE.read_text()
        functions = '\n'.join(execution.block(source, name) for name in (
            'std::uint32_t FindMemoryType(', 'VkResult AllocateGen5HostMemory('))
        header=(ROOT/'src/executor/ps5_desktop/gen5_host_memory_policy.h').as_posix()
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+header+'"\n'+r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <limits>
#include <vector>
using VkResult=int;using VkMemoryPropertyFlags=unsigned;using VkDeviceMemory=uint64_t;
constexpr int VK_SUCCESS=0,VK_ERROR_FEATURE_NOT_PRESENT=-8;
constexpr unsigned VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT=2,VK_MEMORY_PROPERTY_HOST_COHERENT_BIT=4,
 VK_MEMORY_PROPERTY_HOST_CACHED_BIT=8,VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO=5,ANDROID_LOG_INFO=1;
struct VkMemoryType {unsigned propertyFlags{},heapIndex{};};
struct VkPhysicalDeviceMemoryProperties {unsigned memoryTypeCount{};std::array<VkMemoryType,32> memoryTypes{};};
struct VkMemoryRequirements {uint64_t size{},alignment{};unsigned memoryTypeBits{};};
struct VkMemoryAllocateInfo {unsigned type;void*next;uint64_t size;unsigned memoryTypeIndex;};
struct Presenter {int device=7,physical_device=8;bool gen5_cached_readback_disabled=false;};
bool g_arm_gpu_fast_path_enabled=true;
VkPhysicalDeviceMemoryProperties props;
std::vector<unsigned> attempts;unsigned failures=0;
void vkGetPhysicalDeviceMemoryProperties(int device,VkPhysicalDeviceMemoryProperties* out){
 assert(device==8);*out=props;
}
int vkAllocateMemory(int device,const VkMemoryAllocateInfo* a,void*callbacks,VkDeviceMemory*out){
 assert(device==7&&!callbacks&&!a->next&&a->type==5&&a->size==65536);
 attempts.push_back(a->memoryTypeIndex);
 if(failures&(1u<<a->memoryTypeIndex))return -2;
 *out=100+a->memoryTypeIndex;return 0;
}
template<class...T>void __android_log_print(T...){}
''' + functions + r'''
int main(){
 Presenter p;VkMemoryRequirements r{65536,4096,15};VkDeviceMemory memory{};
 props.memoryTypeCount=4;props.memoryTypes[0].propertyFlags=7;
 props.memoryTypes[1].propertyFlags=15;props.memoryTypes[2].propertyFlags=11;
 props.memoryTypes[3].propertyFlags=1;
 auto check=[&](bool reads,int expected,std::vector<unsigned> types,uint64_t handle){
  memory=0;attempts.clear();bool cached=true;
  assert(AllocateGen5HostMemory(p,r,reads,memory,&cached)==expected);
  assert(attempts==types&&memory==handle);
  assert(cached==(expected==0 && reads && g_arm_gpu_fast_path_enabled && !p.gen5_cached_readback_disabled &&
         (props.memoryTypes.at(unsigned(handle-100)).propertyFlags&8)!=0));
 };
 check(false,0,{0},100); // upload-only preserves first matching type
 using Lsx4::Ps5Desktop::Gen5PreferCachedHostBuffer;
 check(Gen5PreferCachedHostBuffer(false,false,true),0,{0},100); // legacy never opts in
 check(Gen5PreferCachedHostBuffer(true,false,false),0,{0},100); // native OFF unchanged
 check(Gen5PreferCachedHostBuffer(true,false,true),0,{1},101); // native upload ON
 check(true,0,{1},101);  // readback prefers cached AND coherent
 g_arm_gpu_fast_path_enabled=false;check(true,0,{0},100); // managed OFF is the real original allocator
 g_arm_gpu_fast_path_enabled=true;check(true,0,{1},101); // managed ON restores coherent cached preference
 p.gen5_cached_readback_disabled=true;check(true,0,{0},100);
 p.gen5_cached_readback_disabled=false;
 r.memoryTypeBits=13;check(true,0,{0},100); // cached type not admitted by resource
 r.memoryTypeBits=15;failures=2;check(true,0,{1,0},100); // preferred heap exhausted
 check(Gen5PreferCachedHostBuffer(true,false,true),0,{1,0},100); // same upload fallback
 failures=3;check(true,-2,{1,0},0); // both fail, no fake success or handle
 failures=0;r.memoryTypeBits=4;check(true,-8,{},0); // cached but NOT coherent rejected
 r.memoryTypeBits=2;check(true,0,{1},101); // only cached-coherent available, one try
 failures=2;check(true,-2,{1},0); // do not retry identical failing type
 failures=0;r.memoryTypeBits=0;check(true,-8,{},0);
 // Legacy mobile profile with only the old coherent allocation route.
 props.memoryTypeCount=1;r.memoryTypeBits=1;check(true,0,{0},100);
 props.memoryTypeCount=32;props.memoryTypes[31].propertyFlags=15;
 r.memoryTypeBits=0x80000000;check(true,0,{31},131);
 // Callers that do not consume the property retain the original interface.
 memory=0;attempts.clear();assert(AllocateGen5HostMemory(p,r,true,memory)==0);
 assert(memory==131 && attempts==std::vector<unsigned>{31});
}
''')

    def test_only_gen5_cpu_readback_consumers_and_retirement_unchanged(self):
        source = SOURCE.read_text()
        self.assertEqual(source.count('AllocateGen5HostMemory('), 6)
        buffers = execution.block(source, 'bool ExecuteVulkanGen5ComputeBuffers(')
        images = execution.block(source, 'bool ExecuteVulkanGen5ComputeImages(')
        graphics = execution.block(source, 'bool ExecuteVulkanGen5Graphics(')
        pending = execution.block(source, 'bool PublishGen5PendingColorsLocked(')


        self.assertEqual(pending.count('AllocateGen5HostMemory('),2)
        self.assertIn('AllocateGen5HostMemory(presenter, requirements, true, memory, &cached)',pending)
        self.assertIn('AllocateGen5HostMemory(presenter, requirements, true, job.memory, &job.cached)',pending)
        self.assertIn('host.prefer_cached=written||(reuse_compute_buffers&&cpu_readback)', buffers)
        self.assertIn('AllocateGen5HostMemory(presenter, requirements, host.prefer_cached, host.memory,&host.cached_readback)', buffers)
        self.assertIn('buffer.prefer_cached=native_ps5_layout && (usage&VK_BUFFER_USAGE_TRANSFER_DST_BIT)!=0u;', images)
        self.assertIn('draw.native_raster_domain && (usage & VK_BUFFER_USAGE_TRANSFER_DST_BIT) != 0u', graphics)
        for function in (images, graphics):
            self.assertIn('AllocateGen5HostMemory(presenter, requirements,\n                buffer.prefer_cached,', function)
            self.assertIn('Gen5PreferCachedHostBuffer(', function)
        self.assertIn('diag-ps5-no-cached-readback', source)
        for function in (buffers, images, graphics, pending):
            retired = function.index('result = SubmitCommandBuffersAndRetire(')
            self.assertNotIn('write_bytes(', function[:retired])
            if function == pending:
                self.assertIn('bool published = result == VK_SUCCESS;',function[retired:])
                self.assertIn('slot = 0; published &&',function[retired:])
            else:
                self.assertIn('if (result != VK_SUCCESS)', function[retired:])
            self.assertIn('write_bytes(', function[retired:])


if __name__ == '__main__':
    unittest.main()

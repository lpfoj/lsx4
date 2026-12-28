

#include <vulkan/vulkan.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <vector>
static void Require(VkResult r){if(r!=VK_SUCCESS){std::printf("failure=%d\n",int(r));std::exit(2);}}
static uint64_t Cpu(){timespec t{};if(clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t))std::exit(3);return uint64_t(t.tv_sec)*1000000000ull+t.tv_nsec;}
static int (*volatile Compare)(const void*,const void*,size_t)=std::memcmp;
static void* (*volatile Copy)(void*,const void*,size_t)=std::memcpy;
int main(){
 VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};app.apiVersion=VK_API_VERSION_1_1;app.pApplicationName="LSX4 bounded mapped memory probe";
 VkInstanceCreateInfo ic{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};ic.pApplicationInfo=&app;VkInstance instance{};Require(vkCreateInstance(&ic,nullptr,&instance));
 unsigned n{};Require(vkEnumeratePhysicalDevices(instance,&n,nullptr));if(!n)return 4;std::vector<VkPhysicalDevice> physical(n);Require(vkEnumeratePhysicalDevices(instance,&n,physical.data()));auto gpu=physical.front();
 unsigned count{};vkGetPhysicalDeviceQueueFamilyProperties(gpu,&count,nullptr);std::vector<VkQueueFamilyProperties> families(count);vkGetPhysicalDeviceQueueFamilyProperties(gpu,&count,families.data());
 unsigned family=count;for(unsigned i=0;i<count;++i)if(families[i].queueFlags&VK_QUEUE_GRAPHICS_BIT){family=i;break;}if(family==count)return 5;
 float priority=1;VkDeviceQueueCreateInfo qi{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};qi.queueFamilyIndex=family;qi.queueCount=1;qi.pQueuePriorities=&priority;
 VkDeviceCreateInfo dc{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};dc.queueCreateInfoCount=1;dc.pQueueCreateInfos=&qi;VkDevice device{};Require(vkCreateDevice(gpu,&dc,nullptr,&device));
 VkPhysicalDeviceMemoryProperties props{};vkGetPhysicalDeviceMemoryProperties(gpu,&props);
 VkBufferCreateInfo bc{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};bc.size=262144;bc.usage=VK_BUFFER_USAGE_STORAGE_BUFFER_BIT|VK_BUFFER_USAGE_UNIFORM_BUFFER_BIT|VK_BUFFER_USAGE_TRANSFER_SRC_BIT;bc.sharingMode=VK_SHARING_MODE_EXCLUSIVE;
 VkBuffer buffer{};Require(vkCreateBuffer(device,&bc,nullptr,&buffer));VkMemoryRequirements requirements{};vkGetBufferMemoryRequirements(device,buffer,&requirements);vkDestroyBuffer(device,buffer,nullptr);
 std::vector<unsigned char> source(bc.size);for(size_t i=0;i<source.size();++i)source[i]=unsigned(i*13+7);
 constexpr auto required=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
 std::printf("submitted=0 test_bytes_per_case=33554432 matching_required=HOST_VISIBLE_HOST_COHERENT memory_type_bits=%u\n",requirements.memoryTypeBits);
 for(unsigned type=0;type<props.memoryTypeCount;++type){
  auto flags=props.memoryTypes[type].propertyFlags;if(!(requirements.memoryTypeBits&(1u<<type))||(flags&required)!=required)continue;
  Require(vkCreateBuffer(device,&bc,nullptr,&buffer));VkMemoryAllocateInfo alloc{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};alloc.allocationSize=requirements.size;alloc.memoryTypeIndex=type;
  VkDeviceMemory memory{};Require(vkAllocateMemory(device,&alloc,nullptr,&memory));Require(vkBindBufferMemory(device,buffer,memory,0));void* map{};Require(vkMapMemory(device,memory,0,bc.size,0,&map));
  Copy(map,source.data(),source.size());
  for(unsigned repeat=0;repeat<2;++repeat)for(size_t bytes:{size_t{128},size_t{4096},size_t{65536}}){
   const auto loops=33554432/bytes;long checksum{};auto start=Cpu();
   for(size_t i=0;i<loops;++i)checksum+=Compare(map,source.data(),bytes);
   auto read_ns=Cpu()-start;start=Cpu();for(size_t i=0;i<loops;++i)Copy(map,source.data(),bytes);auto write_ns=Cpu()-start;
   std::printf("type=%u flags=%u cached=%u repeat=%u size=%zu iterations=%zu compare_cpu_ns_each=%.1f copy_cpu_ns_each=%.1f checksum=%ld\n",type,flags,unsigned(bool(flags&VK_MEMORY_PROPERTY_HOST_CACHED_BIT)),repeat,bytes,loops,double(read_ns)/loops,double(write_ns)/loops,checksum);
  }
  vkUnmapMemory(device,memory);vkDestroyBuffer(device,buffer,nullptr);vkFreeMemory(device,memory,nullptr);
 }
 vkDestroyDevice(device,nullptr);vkDestroyInstance(instance,nullptr);
}

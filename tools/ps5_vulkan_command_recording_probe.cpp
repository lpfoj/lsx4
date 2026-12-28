

#include <vulkan/vulkan.h>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <vector>
static void Require(VkResult r){if(r!=VK_SUCCESS){std::printf("failure=%d\n",int(r));std::exit(2);}}
static uint64_t Clock(clockid_t id){timespec t{};if(clock_gettime(id,&t))std::exit(3);return uint64_t(t.tv_sec)*1000000000ull+t.tv_nsec;}
int main(){
 VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};app.apiVersion=VK_API_VERSION_1_1;app.pApplicationName="LSX4 bounded command recording probe";
 VkInstanceCreateInfo ic{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};ic.pApplicationInfo=&app;
 VkInstance instance{};Require(vkCreateInstance(&ic,nullptr,&instance));
 unsigned count{};Require(vkEnumeratePhysicalDevices(instance,&count,nullptr));if(!count)return 4;
 std::vector<VkPhysicalDevice> physical(count);Require(vkEnumeratePhysicalDevices(instance,&count,physical.data()));
 auto gpu=physical.front();unsigned family_count{};vkGetPhysicalDeviceQueueFamilyProperties(gpu,&family_count,nullptr);
 std::vector<VkQueueFamilyProperties> families(family_count);vkGetPhysicalDeviceQueueFamilyProperties(gpu,&family_count,families.data());
 unsigned family=family_count;for(unsigned i=0;i<family_count;++i)if(families[i].queueFlags&VK_QUEUE_GRAPHICS_BIT){family=i;break;}
 if(family==family_count)return 5;
 float priority=1;VkDeviceQueueCreateInfo qi{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};qi.queueFamilyIndex=family;qi.queueCount=1;qi.pQueuePriorities=&priority;
 VkDeviceCreateInfo dc{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};dc.queueCreateInfoCount=1;dc.pQueueCreateInfos=&qi;
 VkDevice device{};Require(vkCreateDevice(gpu,&dc,nullptr,&device));
 VkCommandPoolCreateInfo pc{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};pc.queueFamilyIndex=family;pc.flags=VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
 VkCommandPool pool{};Require(vkCreateCommandPool(device,&pc,nullptr,&pool));
 VkAttachmentDescription attachment{};attachment.format=VK_FORMAT_R8G8B8A8_UNORM;attachment.samples=VK_SAMPLE_COUNT_1_BIT;
 attachment.loadOp=VK_ATTACHMENT_LOAD_OP_LOAD;attachment.storeOp=VK_ATTACHMENT_STORE_OP_STORE;
 attachment.initialLayout=attachment.finalLayout=VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;
 VkAttachmentReference color{0,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
 VkSubpassDescription sub{};sub.pipelineBindPoint=VK_PIPELINE_BIND_POINT_GRAPHICS;sub.colorAttachmentCount=1;sub.pColorAttachments=&color;
 VkRenderPassCreateInfo pass_info{VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO};pass_info.attachmentCount=1;pass_info.pAttachments=&attachment;pass_info.subpassCount=1;pass_info.pSubpasses=&sub;
 VkRenderPass pass{};Require(vkCreateRenderPass(device,&pass_info,nullptr,&pass));
 VkPhysicalDeviceProperties properties{};vkGetPhysicalDeviceProperties(gpu,&properties);
 std::printf("device=%s driver=%u submitted=0 gameplay_fps_test=0 iterations=3000 retained_commands=32\n",properties.deviceName,properties.driverVersion);
 for(unsigned repeat=0;repeat<3;++repeat)for(unsigned position=0;position<4;++position){
  const auto mode=(position+repeat)%4;const bool secondary=mode>=2,reuse=mode&1;
  VkCommandBufferAllocateInfo alloc{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};alloc.commandPool=pool;
  alloc.level=secondary?VK_COMMAND_BUFFER_LEVEL_SECONDARY:VK_COMMAND_BUFFER_LEVEL_PRIMARY;
  std::array<VkCommandBuffer,32> retained{};
  if(reuse){alloc.commandBufferCount=retained.size();Require(vkAllocateCommandBuffers(device,&alloc,retained.data()));}
  VkCommandBufferInheritanceInfo inherit{VK_STRUCTURE_TYPE_COMMAND_BUFFER_INHERITANCE_INFO};inherit.renderPass=pass;
  VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};begin.flags=VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
  if(secondary){begin.flags|=VK_COMMAND_BUFFER_USAGE_RENDER_PASS_CONTINUE_BIT|VK_COMMAND_BUFFER_USAGE_SIMULTANEOUS_USE_BIT;begin.pInheritanceInfo=&inherit;}
  auto cpu=Clock(CLOCK_THREAD_CPUTIME_ID),wall=Clock(CLOCK_MONOTONIC);
  for(unsigned i=0;i<3000;++i){
   VkCommandBuffer command{};
   if(reuse)command=retained[i%retained.size()];
   else{alloc.commandBufferCount=1;Require(vkAllocateCommandBuffers(device,&alloc,&command));}
   Require(vkBeginCommandBuffer(command,&begin));Require(vkEndCommandBuffer(command));
   if(reuse)Require(vkResetCommandBuffer(command,0));else vkFreeCommandBuffers(device,pool,1,&command);
  }
  cpu=Clock(CLOCK_THREAD_CPUTIME_ID)-cpu;wall=Clock(CLOCK_MONOTONIC)-wall;
  if(reuse)vkFreeCommandBuffers(device,pool,retained.size(),retained.data());
  std::printf("repeat=%u level=%s route=%s cpu_ns_per_pair=%.1f wall_ns_per_pair=%.1f\n",repeat,secondary?"secondary":"primary",reuse?"reset-retain":"allocate-free",double(cpu)/3000,double(wall)/3000);
 }
 vkDestroyRenderPass(device,pass,nullptr);vkDestroyCommandPool(device,pool,nullptr);vkDestroyDevice(device,nullptr);vkDestroyInstance(instance,nullptr);
}

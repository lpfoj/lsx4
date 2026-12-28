"""Actual independent Vulkan readback owner, with strict retirement doubles."""
from pathlib import Path
import unittest
from tests import test_ps5_pending_retile_wiring_execution as support

ROOT = Path(__file__).resolve().parents[1]

class LazyGpuReadback(unittest.TestCase):
    execute = support.PendingRetileWiring.execute

    def test_real_owner_deferred_submit_errors_freeze_and_private_command_pool(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (
            ROOT/'src/executor/ps5_desktop/gen5_lazy_gpu_readback.h').as_posix() + '"\n' + r'''
#include <array>
#include <cassert>
#include <thread>
#include <atomic>
using namespace Lsx4::Ps5Desktop;
template<class T>T H(uintptr_t v){return (T)v;}
std::array<uint8_t,1024>backing;
unsigned live{},step{},fail_step{},submits{},waits{},copies{},idles{},timeouts{},allocations{};
VkDeviceSize required_bytes=1024;
bool inflight{},dead{};VkResult submit_result=VK_SUCCESS,wait_result=VK_SUCCESS;
VkResult reset_result=VK_SUCCESS;unsigned resets{},recorded_image{};
VkImageAspectFlags recorded_barrier_aspect{},recorded_copy_aspect{};
std::atomic<bool>hold_wait{},entered{},finish{};
bool next(){return ++step!=fail_step;}
struct Api {
 VkResult vkCreateBuffer(VkDevice,const VkBufferCreateInfo*p,const void*,VkBuffer*out){
  assert(!dead&&p->size==1024&&p->usage==VK_BUFFER_USAGE_TRANSFER_DST_BIT);if(!next())return VK_ERROR_OUT_OF_HOST_MEMORY;
  *out=H<VkBuffer>(1);++live;return VK_SUCCESS;}
 void vkGetBufferMemoryRequirements(VkDevice,VkBuffer,VkMemoryRequirements*out){*out={required_bytes,16,1};}
 VkResult vkAllocateMemory(VkDevice,const VkMemoryAllocateInfo*p,const void*,VkDeviceMemory*out){
  ++allocations;assert(!dead&&p->allocationSize==1024&&p->memoryTypeIndex==0);if(!next())return VK_ERROR_OUT_OF_HOST_MEMORY;
  *out=H<VkDeviceMemory>(2);++live;return VK_SUCCESS;}
 VkResult vkBindBufferMemory(VkDevice,VkBuffer,VkDeviceMemory,VkDeviceSize){return next()?VK_SUCCESS:VK_ERROR_OUT_OF_HOST_MEMORY;}
 VkResult vkMapMemory(VkDevice,VkDeviceMemory,VkDeviceSize,VkDeviceSize,VkMemoryMapFlags,void**out){
  if(!next())return VK_ERROR_OUT_OF_HOST_MEMORY;*out=backing.data();return VK_SUCCESS;}
 VkResult vkCreateCommandPool(VkDevice,const VkCommandPoolCreateInfo*p,const void*,VkCommandPool*out){
  assert(p->queueFamilyIndex==3&&(p->flags&VK_COMMAND_POOL_CREATE_TRANSIENT_BIT));
  if(!next())return VK_ERROR_OUT_OF_HOST_MEMORY;*out=H<VkCommandPool>(3);++live;return VK_SUCCESS;}
 VkResult vkAllocateCommandBuffers(VkDevice,const VkCommandBufferAllocateInfo*p,VkCommandBuffer*out){
  assert(p->commandPool==H<VkCommandPool>(3)&&p->commandBufferCount==1);
  if(!next())return VK_ERROR_OUT_OF_HOST_MEMORY;*out=H<VkCommandBuffer>(4);return VK_SUCCESS;}
 VkResult vkCreateFence(VkDevice,const VkFenceCreateInfo*p,const void*,VkFence*out){
  assert(!p->flags);if(!next())return VK_ERROR_OUT_OF_HOST_MEMORY;*out=H<VkFence>(5);++live;return VK_SUCCESS;}
 VkResult vkBeginCommandBuffer(VkCommandBuffer,const VkCommandBufferBeginInfo*p){
  assert(p->flags==VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT);return next()?VK_SUCCESS:VK_ERROR_OUT_OF_HOST_MEMORY;}
 VkResult vkResetCommandBuffer(VkCommandBuffer,VkCommandBufferResetFlags){assert(!dead&&!inflight);++resets;return reset_result;}
 VkResult vkResetFences(VkDevice,unsigned n,const VkFence*){assert(!dead&&!inflight&&n==1);return VK_SUCCESS;}
 void vkCmdPipelineBarrier(VkCommandBuffer,VkPipelineStageFlags a,VkPipelineStageFlags b,VkDependencyFlags,
  unsigned n,const VkMemoryBarrier*memory,unsigned,const VkBufferMemoryBarrier*,unsigned ni,const VkImageMemoryBarrier*image){
  if(ni){recorded_barrier_aspect=image->subresourceRange.aspectMask;
   assert(ni==1&&!n&&image->oldLayout==VK_IMAGE_LAYOUT_GENERAL&&image->newLayout==VK_IMAGE_LAYOUT_GENERAL);
   assert(a==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT&&b==VK_PIPELINE_STAGE_TRANSFER_BIT&&image->dstAccessMask==VK_ACCESS_TRANSFER_READ_BIT);}
  else{assert(n==1&&memory->srcAccessMask==VK_ACCESS_TRANSFER_WRITE_BIT&&memory->dstAccessMask==VK_ACCESS_HOST_READ_BIT);}
 }
 void vkCmdCopyImageToBuffer(VkCommandBuffer,VkImage image,VkImageLayout layout,VkBuffer,unsigned n,const VkBufferImageCopy*p){
  recorded_image=(unsigned)(uintptr_t)image;
  recorded_copy_aspect=p->imageSubresource.aspectMask;
  assert(layout==VK_IMAGE_LAYOUT_GENERAL&&n==1&&p->imageExtent.width==16&&p->imageExtent.height==16);++copies;}
 VkResult vkEndCommandBuffer(VkCommandBuffer){return next()?VK_SUCCESS:VK_ERROR_OUT_OF_HOST_MEMORY;}
 VkResult vkQueueSubmit(VkQueue,unsigned n,const VkSubmitInfo*p,VkFence){
  assert(!dead&&!inflight&&n==1&&p->commandBufferCount==1);++submits;
  inflight=submit_result==VK_SUCCESS;return submit_result;}
 VkResult vkWaitForFences(VkDevice,unsigned n,const VkFence*,VkBool32 all,uint64_t timeout){
  assert(!dead&&inflight&&n==1&&all&&timeout);++waits;entered=true;
  while(hold_wait&&!finish)std::this_thread::yield();
  if(timeouts){--timeouts;return VK_TIMEOUT;}
  if(wait_result==VK_SUCCESS){inflight=false;backing.fill(0x39);}
  if(wait_result==VK_ERROR_DEVICE_LOST)inflight=false;
  return wait_result;
 }
 VkResult vkQueueWaitIdle(VkQueue){++idles;inflight=false;return VK_SUCCESS;}
 void vkDestroyFence(VkDevice,VkFence,const void*){assert(!dead&&!inflight);--live;}
 void vkDestroyCommandPool(VkDevice,VkCommandPool,const void*){assert(!dead&&!inflight);--live;}
 void vkUnmapMemory(VkDevice,VkDeviceMemory){assert(!dead&&!inflight);}
 void vkDestroyBuffer(VkDevice,VkBuffer,const void*){assert(!dead&&!inflight);--live;}
 void vkFreeMemory(VkDevice,VkDeviceMemory,const void*){assert(!dead&&!inflight);--live;}
};
using Readback=Gen5LazyGpuReadback<Api,std::shared_ptr<const int>>;
int main(){std::mutex queue_mutex;VkPhysicalDeviceMemoryProperties props{};props.memoryTypeCount=1;
 props.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 {Readback::Pool original;assert(original.BudgetLimit()==64u*1024u*1024u);
  Readback::Pool old_extended(Readback::Pool::Extended{},1024u*1024u*1024u);
  assert(old_extended.BudgetLimit()==320u*1024u*1024u);
  auto policy=Gen5FrameResourceBudget::Select(true,24ull*1024*1024*1024,16ull*1024*1024*1024);
  Readback::Pool qualified(policy);assert(qualified.BudgetLimit()==768u*1024u*1024u);
  assert(!original.Stats().owned&&!old_extended.Stats().owned&&!qualified.Stats().owned);}
 const auto create=[&](std::shared_ptr<const int>pin){return Readback::Create(Api{},queue_mutex,H<VkDevice>(1),H<VkQueue>(2),3,
  props,pin,H<VkImage>(8),16,16,1024,true);};
 for(unsigned failed=1;failed<=9;++failed){step=0;fail_step=failed;assert(!create(std::make_shared<int>(7)));assert(!live&&!submits&&!inflight);}
 fail_step=0;step=0;
 {const auto before=allocations;
  const auto bounded=[&](size_t budget){return Readback::PrepareForRetiredProducer(Api{},queue_mutex,
   H<VkDevice>(1),H<VkQueue>(2),3,props,std::make_shared<int>(7),H<VkImage>(8),16,16,1024,budget);};
  assert(!bounded(sizeof(Readback)-1)&&!live&&allocations==before);
  assert(!bounded(sizeof(Readback)+2047)&&!live&&allocations==before);
  required_bytes=2048;
  assert(!bounded(sizeof(Readback)+2048)&&!live&&allocations==before);
  required_bytes=1024;
  auto exact=bounded(sizeof(Readback)+2048);assert(exact&&exact->OwnedBytes()==sizeof(Readback)+2048);
  exact.reset();assert(!live&&!submits&&allocations==before+1);
 }
 {auto source=Readback::PrepareForRetiredProducer(Api{},queue_mutex,H<VkDevice>(1),H<VkQueue>(2),3,
   props,std::make_shared<int>(7),H<VkImage>(8),16,16,1024);assert(source);
  std::array<uint8_t,1024>out{};assert(!source->ReadRetired(out)&&!submits);
  assert(!source->ActivateAfterRetirement(false));source.reset();assert(!live);
 }
 props.memoryTypes[0].propertyFlags&=~VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 assert(!create(std::make_shared<int>(7))&&!live);props.memoryTypes[0].propertyFlags|=VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 {auto pin=std::make_shared<int>(7);std::weak_ptr<const int>weak=pin;auto source=create(pin);pin.reset();
  assert(source&&!weak.expired()&&!submits&&source->LinearBytes()==1024&&source->OwnedBytes()>=2048);
  source.reset();assert(weak.expired()&&!live&&!submits); // Unobserved output never downloads.
 }
 {auto source=create(std::make_shared<int>(7));assert(source->SupportsRetiredBorrow());
  struct Borrow {std::atomic<bool> entered{},release{},closing{},closed{};unsigned calls{};} borrow;
  const auto before=submits;
  std::thread reader([&]{assert(source->ConsumeRetired(&borrow,[](void*ctx,std::span<const uint8_t>data)noexcept{
   auto&b=*static_cast<Borrow*>(ctx);++b.calls;
   assert(data.data()==backing.data()&&data.size()==1024&&!inflight);
   for(auto v:data)assert(v==0x39);b.entered=true;
   while(!b.release)std::this_thread::yield();assert(live);return true;
  }));});
  while(!borrow.entered)std::this_thread::yield();
  std::thread close([&]{borrow.closing=true;assert(source->FreezeForDeviceClose());borrow.closed=true;});
  while(!borrow.closing)std::this_thread::yield();assert(!borrow.closed&&live);
  borrow.release=true;reader.join();close.join();assert(borrow.closed&&!live&&submits==before+1);
  dead=true;backing.fill(0x71);
  assert(source->ConsumeRetired(nullptr,[](void*,std::span<const uint8_t>data)noexcept{
   assert(data.data()!=backing.data());for(auto v:data)assert(v==0x39);return true;
  }));
  assert(!source->ConsumeRetired(nullptr,[](void*,std::span<const uint8_t>)noexcept{return false;}));
  assert(!source->ConsumeRetired(nullptr,nullptr));
  source.reset();dead=false;assert(submits==before+1);
 }
 {auto pin=std::make_shared<int>(7);std::weak_ptr<const int>weak=pin;auto source=create(pin);pin.reset();
  const auto before_submits=submits,before_waits=waits;
  timeouts=2;hold_wait=true;finish=false;entered=false;std::atomic<bool>frozen{};
  std::thread close([&]{assert(source->FreezeForDeviceClose());frozen=true;});
  while(!entered)std::this_thread::yield();assert(!frozen&&!weak.expired()&&live&&inflight);
  finish=true;close.join();hold_wait=false;
  assert(frozen&&weak.expired()&&!live&&!inflight&&submits==before_submits+1&&waits==before_waits+3);
  dead=true;std::array<uint8_t,1024>out{};assert(source->ReadRetired(out));assert(source->FreezeForDeviceClose());
  for(auto v:out)assert(v==0x39);source.reset();dead=false; // NO Vulkan after close.
 }
 for(unsigned failure=0;failure<3;++failure){auto source=create(std::make_shared<int>(7));assert(source);
  submit_result=failure==0?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;
  wait_result=failure==1?VK_ERROR_OUT_OF_HOST_MEMORY:VK_ERROR_DEVICE_LOST;
  std::array<uint8_t,1024>out;out.fill(0xa7);assert(!source->ReadRetired(out));
  assert(!source->ConsumeRetired(nullptr,[](void*,std::span<const uint8_t>)noexcept{assert(false);return true;}));
  for(auto v:out)assert(v==0xa7);assert(!source->FreezeForDeviceClose());assert(!live&&!inflight);
  source.reset();submit_result=wait_result=VK_SUCCESS;
 }
 assert(idles==1);
 {auto pool=std::make_shared<Readback::Pool>(sizeof(Readback)+2048);
  const auto make=[&](unsigned image,size_t budget=64*1024*1024){
   return Readback::PrepareForRetiredProducer(Api{},queue_mutex,H<VkDevice>(1),H<VkQueue>(2),3,
    props,std::make_shared<int>(image),H<VkImage>(image),16,16,1024,budget,pool);
  };
  const auto allocations_before=allocations,submits_before=submits,resets_before=resets;
  for(unsigned i=0;i<200;++i){auto source=make(i+8);assert(source&&recorded_image==i+8);
   assert(pool->Stats().owned==sizeof(Readback)+2048);
   assert(!source->ConsumeRetired(nullptr,[](void*,auto)noexcept{assert(false);return true;}));
   assert(source->ActivateAfterRetirement(true));
   assert(source->ConsumeRetired(nullptr,[](void*,auto data)noexcept{
    assert(data.data()==backing.data()&&!inflight);return true;
   }));
   if(i==0){auto other=make(999);assert(!other&&pool->Stats().owned==sizeof(Readback)+2048);}
  }
  assert(allocations==allocations_before+1&&submits==submits_before+200&&resets==resets_before+199);
  assert(pool->Stats().hits==199&&pool->Stats().admissions==1&&live==4);
  assert(!make(999,sizeof(Readback)+2047)); // Setup cap still applies to a retained hit.
  reset_result=VK_ERROR_OUT_OF_HOST_MEMORY;assert(!make(999));reset_result=VK_SUCCESS;
  assert(!pool->Stats().owned&&!live); // Failed reset cannot reenter the pool.
  auto late=make(800);assert(late&&late->ActivateAfterRetirement(true));
  pool->Close();assert(!make(801));assert(late->FreezeForDeviceClose());assert(!live);
  dead=true;late.reset();assert(!pool->Stats().owned);pool.reset();dead=false;
 }
}
''')

if __name__ == '__main__':
    unittest.main()

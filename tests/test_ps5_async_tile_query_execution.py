from pathlib import Path
import unittest
from tests import test_ps5_vulkan_driver_dispatch_execution as dispatch
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]


class AsyncTileQuery(unittest.TestCase):
    execute=dispatch.Ps5DriverDispatchTests.execute

    def test_query_never_waits_reuses_slots_or_reads_unsubmitted_work(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_async_tile_query.h').read_text()
        header=header.replace('#include <vulkan/vulkan.h>','#include "'+
            (ROOT/'externals/vulkan-headers/include/vulkan/vulkan.h').as_posix()+'"')
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n'+header+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
template<class T>T h(uintptr_t value){return reinterpret_cast<T>(value);}
unsigned creates{},destroys{},reads{},resets{},marks{},last_slot{};
bool real_retired{};VkResult query_result=VK_SUCCESS;
std::array<uint64_t,4> query_values{100,1,120,1};
VkResult VKAPI_CALL create(VkDevice,const VkQueryPoolCreateInfo*p,const VkAllocationCallbacks*,VkQueryPool*out){
 assert(p->queryType==VK_QUERY_TYPE_TIMESTAMP&&p->queryCount==Gen5AsyncTileQuery::Capacity*2);
 ++creates;*out=h<VkQueryPool>(10);return VK_SUCCESS;
}
void VKAPI_CALL destroy(VkDevice,VkQueryPool,const VkAllocationCallbacks*){
 assert(real_retired);++destroys;
}
void VKAPI_CALL reset(VkCommandBuffer,VkQueryPool,uint32_t first,uint32_t count){
 assert(first==resets*2&&count==2);++resets;
}
void VKAPI_CALL stamp(VkCommandBuffer,VkPipelineStageFlagBits stage,VkQueryPool,uint32_t index){
 assert(stage==((marks%2)?VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT:VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT));
 assert(index==marks);++marks;
}
VkResult VKAPI_CALL get(VkDevice,VkQueryPool,uint32_t first,uint32_t count,size_t size,
 void*data,VkDeviceSize stride,VkQueryResultFlags flags){
 assert(real_retired&&count==2&&size==32&&stride==16);
 assert(flags==(VK_QUERY_RESULT_64_BIT|VK_QUERY_RESULT_WITH_AVAILABILITY_BIT));
 ++reads;last_slot=first/2;*static_cast<std::array<uint64_t,4>*>(data)=query_values;return query_result;
}
struct Api {PFN_vkCreateQueryPool vkCreateQueryPool=create;PFN_vkDestroyQueryPool vkDestroyQueryPool=destroy;
 PFN_vkCmdResetQueryPool vkCmdResetQueryPool=reset;PFN_vkCmdWriteTimestamp vkCmdWriteTimestamp=stamp;
 PFN_vkGetQueryPoolResults vkGetQueryPoolResults=get;}api;
int main(){
 Gen5AsyncTileQuery q;auto device=h<VkDevice>(1),other=h<VkDevice>(2);
 auto command=h<VkCommandBuffer>(3);Gen5AsyncTileQuery::Shape shape{77,960,540,12,2,1};
 auto prepare=[&](bool selected=true){return q.Prepare(api,device,command,4,32,10,selected,shape);};
 assert(!prepare(false).valid&&creates==0);
 assert(!q.Prepare(api,device,command,4,0,10,true,shape).valid&&creates==0);
 auto t=prepare();assert(t.valid&&t.slot==0&&creates==1);
 q.Mark(api,command,t,true);q.Mark(api,command,t,false);
 assert(!prepare().valid); // Never alias a still-recorded command handle.
 assert(!q.CompleteRetired(api,command,true).valid&&reads==0); // Not selected by submit.
 t=prepare();assert(t.valid&&t.slot==1);q.Mark(api,command,t,true);q.Mark(api,command,t,false);
 const std::array commands{command};q.SelectSubmitted(commands);
 assert(!q.CompleteRetired(api,command,false).valid&&reads==0);
 t=prepare();assert(t.valid&&t.slot==2);q.Mark(api,command,t,true);q.Mark(api,command,t,false);
 q.SelectSubmitted(commands);real_retired=true;auto v=q.CompleteRetired(api,command,true);
 assert(v.valid&&v.nanoseconds==200&&v.shape.frame==77&&v.shape.draws==12&&last_slot==2&&reads==1);
 assert(!q.CompleteRetired(api,command,true).valid&&reads==1); // Exactly one read.
 t=prepare();q.Mark(api,command,t,true);q.Mark(api,command,t,false);q.SelectSubmitted(commands);
 query_result=VK_NOT_READY;assert(!q.CompleteRetired(api,command,true).valid&&reads==2);
 assert(!q.CompleteRetired(api,command,true).valid&&reads==2); // Missing evidence stays missing.
 query_result=VK_SUCCESS;query_values={UINT32_MAX-4,1,2,1};
 t=prepare();q.Mark(api,command,t,true);q.Mark(api,command,t,false);q.SelectSubmitted(commands);
 v=q.CompleteRetired(api,command,true);assert(v.valid&&v.nanoseconds==70);
 t=prepare();q.Mark(api,command,t,true);q.Mark(api,command,t,false);q.SelectSubmitted(commands);q.Cancel(command);
 assert(!q.CompleteRetired(api,command,true).valid&&reads==3);
 assert(!q.CloseAfterDeviceRetirement(api,other)&&destroys==0);
 assert(q.CloseAfterDeviceRetirement(api,device)&&destroys==1);
 assert(q.CloseAfterDeviceRetirement(api,device)&&destroys==1);
}
''')

    def test_adapter_requires_original_successful_cohort_retirement(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        reaper=extract.block(text,'bool ReapGen5QueuedDrawCohort(')
        self.assertLess(reaper.index('CloseAfterRetirement()'),reaper.index('CompleteRetired('))
        self.assertIn('success && results.submit==VK_SUCCESS',reaper)
        queue=extract.block(text,'Gen5DeferOutputResult TryQueueGen5PendingOutputs(')
        self.assertGreater(queue.index('async_tile_query.SelectSubmitted('),queue.index('const bool schedule_native'))
        self.assertIn('expanded.commands',queue[queue.index('async_tile_query.SelectSubmitted('):])
        destroy=extract.block(text,'void DestroyPresenter(')
        self.assertLess(destroy.index('WaitForPresenterDeviceRetirement('),destroy.index('async_tile_query.CloseAfterDeviceRetirement('))
        header=(ROOT/'src/executor/ps5_desktop/gen5_async_tile_query.h').read_text()
        for forbidden in ('VK_QUERY_RESULT_WAIT_BIT','vkWaitForFences','vkQueueWaitIdle','vkDeviceWaitIdle'):
            self.assertNotIn(forbidden,header)


if __name__=='__main__':unittest.main()

"""Execute real bounded GPU timing and query-lifetime policy with Vulkan doubles."""
from pathlib import Path
import unittest
from tests import test_ps5_vulkan_driver_dispatch_execution as dispatch
from tests import test_exact_snapshot_retry_execution as blocks

ROOT = Path(__file__).resolve().parents[1]


class GpuStageProbe(unittest.TestCase):
    execute = dispatch.Ps5DriverDispatchTests.execute

    def source(self):
        header = (ROOT / 'src/executor/ps5_desktop/gen5_gpu_stage_probe.h').read_text()
        vulkan = (ROOT / 'externals/vulkan-headers/include/vulkan/vulkan.h').as_posix()
        return header.replace('#include <vulkan/vulkan.h>', '#include "' + vulkan + '"')

    def test_actual_math_availability_counter_wrap_and_transaction(self):
        self.execute(self.source() + r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::array<uint64_t,8> values{250,1,260,1,270,1,290,1};
 std::array<double,3> out{99,99,99};
 assert(Gen5GpuStageIntervals(values,8,1000,out));
 assert((out==std::array<double,3>{10,10,20}));
 values={UINT64_MAX-4,1,2,1,8,1,9,1};
 assert(Gen5GpuStageIntervals(values,64,1000,out));
 assert((out==std::array<double,3>{7,6,1}));
 const auto saved=out;
 for(unsigned bits:{0u,65u}){assert(!Gen5GpuStageIntervals(values,bits,1,out));assert(out==saved);}
 for(double p:{0.0,-1.0,double(INFINITY),double(NAN)}){
  assert(!Gen5GpuStageIntervals(values,32,p,out));assert(out==saved);
 }
 for(unsigned i=0;i<4;++i){
  auto unavailable=values;unavailable[2*i+1]=0;
  assert(!Gen5GpuStageIntervals(unavailable,64,1,out));assert(out==saved);
 }
}
''')

    def test_query_order_limits_no_extra_wait_and_failure_fallback(self):
        self.execute(self.source() + r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
std::vector<unsigned> calls; bool pending=false; VkResult creation=VK_SUCCESS,query=VK_SUCCESS;
static VkQueryPool pool=reinterpret_cast<VkQueryPool>(uintptr_t(0x10));
static VkDevice device=reinterpret_cast<VkDevice>(uintptr_t(0x20));
static VkCommandBuffer cmd=reinterpret_cast<VkCommandBuffer>(uintptr_t(0x30));
VkResult VKAPI_CALL create(VkDevice d,const VkQueryPoolCreateInfo* p,const VkAllocationCallbacks*,VkQueryPool* out){
 assert(d==device && p->queryType==VK_QUERY_TYPE_TIMESTAMP && p->queryCount==4 && !p->flags && !p->pipelineStatistics);
 calls.push_back(1);*out=pool;return creation;
}
void VKAPI_CALL destroy(VkDevice d,VkQueryPool p,const VkAllocationCallbacks*){assert(d==device && p==pool && !pending);calls.push_back(8);}
void VKAPI_CALL reset(VkCommandBuffer c,VkQueryPool p,uint32_t first,uint32_t count){
 assert(c==cmd && p==pool && first==0 && count==4 && !pending);calls.push_back(2);
}
void VKAPI_CALL mark(VkCommandBuffer c,VkPipelineStageFlagBits stage,VkQueryPool p,uint32_t index){
 assert(c==cmd && p==pool && index<4 && stage==(index?VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT:VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT));
 calls.push_back(index+3);
}
VkResult VKAPI_CALL get(VkDevice d,VkQueryPool p,uint32_t first,uint32_t count,size_t size,void* data,VkDeviceSize stride,VkQueryResultFlags flags){
 assert(!pending && d==device && p==pool && first==0 && count==4 && size==64 && stride==16);
 assert(flags==(VK_QUERY_RESULT_64_BIT|VK_QUERY_RESULT_WITH_AVAILABILITY_BIT));calls.push_back(7);
 const std::array<uint64_t,8> values{100,1,200,1,250,1,275,1};std::memcpy(data,values.data(),64);return query;
}
struct Api{
 PFN_vkCreateQueryPool vkCreateQueryPool=create;PFN_vkDestroyQueryPool vkDestroyQueryPool=destroy;
 PFN_vkCmdResetQueryPool vkCmdResetQueryPool=reset;PFN_vkCmdWriteTimestamp vkCmdWriteTimestamp=mark;
 PFN_vkGetQueryPoolResults vkGetQueryPoolResults=get;
};
int main(){
 Api api;unsigned uses=0;std::array<double,3> out{99,99,99};
 for(unsigned mode=0;mode<5;++mode){
  calls.clear();unsigned budget=mode==3?256:0;auto a=api;if(mode==4)a.vkCmdWriteTimestamp=nullptr;
  {Gen5GpuStageProbe p(a,device,cmd,mode!=0,mode==1?0:32,mode==2?0.0:1.0,budget);
   assert(!p.Active());p.Mark(cmd,1);assert(!p.RetiredIntervals(true,10,out));}
  assert(calls.empty());
 }
 calls.clear();
 {Gen5GpuStageProbe p(api,device,cmd,true,32,1000,uses);
  assert(p.Active() && uses==1);p.Mark(cmd,2); // Out of order cannot produce evidence.
  assert(!p.RetiredIntervals(true,10,out));p.Mark(cmd,1);p.Mark(cmd,1);p.Mark(cmd,2);p.Mark(cmd,3);
  pending=true;assert(!p.RetiredIntervals(false,10,out));pending=false;
  assert(!p.RetiredIntervals(true,4294967296.0,out)); // Ambiguous full counter cycle.
  assert(p.RetiredIntervals(true,1000,out));assert((out==std::array<double,3>{100,50,25}));
 }
 assert(calls==std::vector<unsigned>({1,2,3,4,5,6,7,8}));
 calls.clear();creation=VK_ERROR_OUT_OF_HOST_MEMORY;
 {Gen5GpuStageProbe p(api,device,cmd,true,32,1,uses);assert(!p.Active() && uses==256);}
 assert(calls==std::vector<unsigned>({1}));
 creation=VK_SUCCESS;uses=0;calls.clear();query=VK_NOT_READY;const auto saved=out;
 {Gen5GpuStageProbe p(api,device,cmd,true,32,1,uses);p.Mark(cmd,1);p.Mark(cmd,2);p.Mark(cmd,3);
  assert(!p.RetiredIntervals(true,10,out));assert(out==saved);}
 assert(calls.back()==8);
}
'''.replace('#include <vector>', '#include <vector>\n#include <cstring>'))

    def test_native_consumers_read_queries_only_after_original_retirement(self):
        source = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        graphics = blocks.block(source, 'bool ExecuteVulkanGen5Graphics(')
        compute = blocks.block(source, 'bool ExecuteVulkanGen5ComputeImages(')
        for body in (graphics, compute):
            self.assertLess(body.index('vkBeginCommandBuffer('), body.index('Gen5GpuStageProbe gpu_stage_probe'))
            self.assertLess(body.index('SubmitCommandBuffersAndRetire('), body.index('RetiredIntervals(true,'))
            self.assertIn('timestampComputeAndGraphics', body)
            self.assertIn('presenter.queue_timestamp_bits', body)
            self.assertIn('presenter.physical_properties.limits.timestampPeriod', body)
        self.assertIn('native_ps5_layout && coalesce_stages && presenter.gpu_stage_probe_diagnostic', compute)
        self.assertIn('draw.native_raster_domain && presenter.gpu_stage_probe_diagnostic', graphics)
        self.assertLess(graphics.index('gpu_stage_probe.Mark(command_buffer, 1u)'), graphics.index('vkCmdBeginRenderPass('))
        self.assertLess(graphics.index('vkCmdEndRenderPass('), graphics.index('gpu_stage_probe.Mark(command_buffer, 2u)'))
        self.assertIn('diag-ps5-gpu-stage-probe', source)


if __name__ == '__main__':
    unittest.main()

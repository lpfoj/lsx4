from pathlib import Path
import unittest
from tests import test_ps5_vulkan_driver_dispatch_execution as dispatch

ROOT=Path(__file__).resolve().parents[1]

class RecordedWork(unittest.TestCase):
    execute=dispatch.Ps5DriverDispatchTests.execute

    def test_bounded_census_is_closed_once_with_explicit_overflow(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_recorded_work_census.h').read_text()
        self.execute(header+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 Gen5RecordedWorkCensus c;using C=Gen5RecordedWorkCensus;
 assert(!c.Observe(false,{C::DirectPass,960,540,1,0})&&!c.Started()&&!c.Closed());
 assert(c.Observe(true,{C::DirectPass,960,540,1,0},7));
 assert(c.Observe(true,{C::DirectPass,960,540,1,0},11));
 assert(c.At(0).calls==2&&c.At(0).units==18&&c.Size()==1&&c.Events()==2);
 assert(c.Observe(true,{C::ImageCopy,960,540,1,4}));
 assert(c.Observe(true,{C::ImageCopy,960,540,1,2}));
 assert(c.Size()==3); // Stencil, depth and render area never collapse.
 assert(!c.Observe(false,{}));assert(c.Closed());
 assert(!c.Observe(true,{}));assert(c.Size()==3&&c.Events()==4);
 C full;for(unsigned i=0;i<C::Capacity;++i)assert(full.Observe(true,{C::Dispatch,i,1,1,0}));
 assert(!full.Observe(true,{C::Dispatch,1000,1,1,0})&&full.Overflow()==1);
 assert(full.Observe(true,{C::Dispatch,0,1,1,0})&&full.At(0).calls==2);
 C capped;for(uint64_t i=0;i<C::EventLimit;++i)assert(capped.Observe(true,{C::BufferCopy,0,0,0,0},1));
 assert(!capped.Observe(true,{})&&capped.Refused()==1&&capped.Events()==C::EventLimit);
 C arithmetic;assert(arithmetic.Observe(true,{},UINT64_MAX));
 assert(!arithmetic.Observe(true,{},1)&&arithmetic.Refused()==1&&arithmetic.At(0).units==UINT64_MAX);
}
''')

    def test_actual_wrappers_call_driver_once_before_dimension_observation(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_recorded_work_census.h').read_text()
        presenter=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        wrappers=presenter[presenter.index('void Gen5CensusBeginPass('):presenter.index('#define vkCmdBeginRenderPass(...)')]
        vulkan=(ROOT/'externals/vulkan-headers/include/vulkan/vulkan.h').as_posix()
        self.execute('#include "'+vulkan+'"\n'+header+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
unsigned actual{},observations{};std::vector<Gen5RecordedWorkCensus::Row> rows;
template<class...T>void Raw(T...){++actual;}
struct Api{
 decltype(&Raw<VkCommandBuffer,const VkRenderPassBeginInfo*,VkSubpassContents>)vkCmdBeginRenderPass=Raw<VkCommandBuffer,const VkRenderPassBeginInfo*,VkSubpassContents>;
 decltype(&Raw<VkCommandBuffer,VkImage,VkImageLayout,VkImage,VkImageLayout,uint32_t,const VkImageCopy*>)vkCmdCopyImage=Raw<VkCommandBuffer,VkImage,VkImageLayout,VkImage,VkImageLayout,uint32_t,const VkImageCopy*>;
 decltype(&Raw<VkCommandBuffer,VkBuffer,VkImage,VkImageLayout,uint32_t,const VkBufferImageCopy*>)vkCmdCopyBufferToImage=Raw<VkCommandBuffer,VkBuffer,VkImage,VkImageLayout,uint32_t,const VkBufferImageCopy*>;
 decltype(&Raw<VkCommandBuffer,VkImage,VkImageLayout,VkBuffer,uint32_t,const VkBufferImageCopy*>)vkCmdCopyImageToBuffer=Raw<VkCommandBuffer,VkImage,VkImageLayout,VkBuffer,uint32_t,const VkBufferImageCopy*>;
 decltype(&Raw<VkCommandBuffer,uint32_t,uint32_t,uint32_t>)vkCmdDispatch=Raw<VkCommandBuffer,uint32_t,uint32_t,uint32_t>;
 decltype(&Raw<VkCommandBuffer,VkBuffer,VkBuffer,uint32_t,const VkBufferCopy*>)vkCmdCopyBuffer=Raw<VkCommandBuffer,VkBuffer,VkBuffer,uint32_t,const VkBufferCopy*>;
 decltype(&Raw<VkCommandBuffer,VkImage,VkImageLayout,VkImage,VkImageLayout,uint32_t,const VkImageBlit*,VkFilter>)vkCmdBlitImage=Raw<VkCommandBuffer,VkImage,VkImageLayout,VkImage,VkImageLayout,uint32_t,const VkImageBlit*,VkFilter>;
}g_driver_dispatch;
void Gen5ObserveRecordedWork(Gen5RecordedWorkCensus::Key key,uint64_t units=1)noexcept{
 assert(actual>observations);rows.push_back({key,1,units});
}
'''+wrappers+r'''
int main(){
 VkRenderPassBeginInfo p{};p.renderArea.extent={960,540};
 Gen5CensusBeginPass({},&p,VK_SUBPASS_CONTENTS_INLINE);++observations;
 assert(actual==1&&rows.back().key.x==960&&rows.back().key.y==540);
 VkImageCopy copy{};copy.extent={960,540,1};copy.srcSubresource={VK_IMAGE_ASPECT_STENCIL_BIT,0,0,2};
 Gen5CensusCopyImage({},{},VK_IMAGE_LAYOUT_GENERAL,{},VK_IMAGE_LAYOUT_GENERAL,1,&copy);++observations;
 assert(actual==2&&rows.back().key.flags==4&&rows.back().units==2);
 VkBufferImageCopy bc{};bc.imageExtent={120,67,1};bc.imageSubresource={1,0,0,3};
 Gen5CensusBufferToImage({},{},{},VK_IMAGE_LAYOUT_GENERAL,1,&bc);++observations;
 assert(actual==3&&rows.back().key.x==120&&rows.back().units==3);
 Gen5CensusImageToBuffer({},{},VK_IMAGE_LAYOUT_GENERAL,{},1,&bc);++observations;
 assert(actual==4&&rows.back().key.kind==Gen5RecordedWorkCensus::ImageToBuffer);
 Gen5CensusDispatch({},12,8,2);++observations;assert(actual==5&&rows.back().key.z==2);
 VkBufferCopy br{0,0,UINT64_C(1)<<40};Gen5CensusBufferCopy({},{},{},1,&br);++observations;
 assert(actual==6&&rows.back().units==(UINT64_C(1)<<40));
 VkImageBlit blit{};blit.srcOffsets[0]={960,540,1};blit.dstOffsets[1]={1920,1080,1};
 blit.srcSubresource={1,0,0,1};blit.dstSubresource={1,0,0,1};
 Gen5CensusBlit({},{},VK_IMAGE_LAYOUT_GENERAL,{},VK_IMAGE_LAYOUT_GENERAL,1,&blit,VK_FILTER_LINEAR);++observations;
 assert(actual==7&&rows[6].key.x==960&&rows[7].key.x==1920);
}
''')

        for forbidden in ('vkQueueSubmit','vkWaitForFences','vkResetCommandBuffer','vkDeviceWaitIdle'):
            self.assertNotIn(forbidden,wrappers)
        self.assertIn('Gen5RecordedWorkCensus::MergedPass',presenter)
        self.assertIn('!selected && !g_recorded_work_started.load',presenter)

if __name__=='__main__':unittest.main()

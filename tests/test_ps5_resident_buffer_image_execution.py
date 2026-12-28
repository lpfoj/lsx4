"""Exact stored-row transfer and actual renderer recording, no CPU texture snapshot."""
from pathlib import Path
import unittest
from tests import test_ps5_queued_vulkan_fence_execution as fence
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]


class ResidentBufferImage(unittest.TestCase):
    execute=fence.QueuedVulkanFence.execute

    def preamble(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(
            ROOT/'src/executor/ps5_desktop/gen5_resident_buffer_image.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <vector>
#include <array>
#include <algorithm>
#include <cstring>
#include <memory>
using namespace Lsx4::Ps5Desktop;
'''

    def test_complete_rows_layers_and_all_unrelated_padding_remain_exact(self):
        self.execute(self.preamble()+r'''
int main(){for(unsigned width=1;width<65;++width)for(unsigned height:{1,3,7})for(unsigned depth:{1,2,6}){
 const size_t row=width*4,pitch=(row+255)&~size_t(255),guest=pitch*height*depth,linear=row*height*depth;
 std::vector<uint8_t>source(guest+8),destination(linear+32,0x97);
 for(size_t i=0;i<source.size();++i)source[i]=uint8_t(i*29+i/251);
 auto plan=Gen5ResidentBufferImageRows::Plan(0,width,height,4,depth,guest,linear,4,12,source.size(),destination.size());
 assert(plan);unsigned copies{};plan.Record([&](size_t from,size_t to,size_t bytes){++copies;
  assert(from%4==0&&to%4==0&&bytes==row);std::memcpy(destination.data()+to,source.data()+from,bytes);});
 assert(copies==height*depth);
 for(size_t i=0;i<12;++i)assert(destination[i]==0x97);
 for(size_t n=0;n<height*depth;++n)for(size_t x=0;x<row;++x)assert(destination[12+n*row+x]==source[4+n*pitch+x]);
 for(size_t i=12+linear;i<destination.size();++i)assert(destination[i]==0x97);
}}
''')

    def test_tiled_subword_misaligned_incomplete_and_overflow_ranges_refuse_before_copy(self):
        self.execute(self.preamble()+r'''
int main(){using P=Gen5ResidentBufferImageRows;
 assert(P::Plan(0,7,3,4,2,1536,168,4,12,1540,180));
 for(unsigned mode:{1,24,27})assert(!P::Plan(mode,7,3,4,2,1536,168,4,12,1540,180));
 for(unsigned bytes:{1,2,3})assert(!P::Plan(0,1,3,bytes,2,1536,6*bytes,4,12,1540,180));
 assert(!P::Plan(0,7,3,4,0,1536,168,4,12,1540,180));
 assert(!P::Plan(0,7,3,4,2,1535,168,4,12,1540,180));
 assert(!P::Plan(0,7,3,4,2,1536,167,4,12,1540,180));
 assert(!P::Plan(0,7,3,4,2,1536,168,5,12,1541,180));
 assert(!P::Plan(0,7,3,4,2,1536,168,4,13,1540,181));
 assert(!P::Plan(0,7,3,4,2,1536,168,4,12,1539,180));
 assert(!P::Plan(0,7,3,4,2,1536,168,4,12,1540,179));
 assert(!P::Plan(0,7,3,4,2,1536,168,UINT64_MAX-3,12,UINT64_MAX,180));
 assert(!P::Plan(0,7,3,4,2,1536,168,4,UINT64_MAX-3,1540,UINT64_MAX));
}
''')

    def test_actual_renderer_records_both_gpu_dependencies_and_every_copy_without_cpu_read(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        begin=source.index('    if(std::ranges::any_of(images,[](const auto& image){return bool(image.buffer_input_pin);})) {')
        end=source.index('    if(presenter.resident_buffer_flow &&',begin)
        body=source[begin:end]
        self.execute('#define VK_NO_PROTOTYPES 1\n#include <vulkan/vulkan.h>\n'+self.preamble()+r'''
template<class T>T H(uintptr_t n){return (T)n;}
std::vector<uint8_t>source(1540),destination(180,0x97);unsigned barriers{},copies{};
void vkCmdPipelineBarrier(VkCommandBuffer,VkPipelineStageFlags from,VkPipelineStageFlags to,
 VkDependencyFlags,unsigned n,const VkMemoryBarrier*m,unsigned,const VkBufferMemoryBarrier*,unsigned,const VkImageMemoryBarrier*){
 assert(n==1&&to==VK_PIPELINE_STAGE_TRANSFER_BIT);
 if(!barriers){assert(from==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT&&m->srcAccessMask==VK_ACCESS_MEMORY_WRITE_BIT&&m->dstAccessMask==VK_ACCESS_TRANSFER_READ_BIT);}
 else {assert(barriers==1&&from==VK_PIPELINE_STAGE_TRANSFER_BIT&&m->srcAccessMask==VK_ACCESS_TRANSFER_WRITE_BIT&&m->dstAccessMask==VK_ACCESS_TRANSFER_READ_BIT);}
 ++barriers;
}
void vkCmdCopyBuffer(VkCommandBuffer,VkBuffer from,VkBuffer to,unsigned n,const VkBufferCopy*copy){
 assert(barriers==1&&from==H<VkBuffer>(3)&&to==H<VkBuffer>(4)&&n==1);++copies;
 assert(copy->srcOffset+copy->size<=source.size()&&copy->dstOffset+copy->size<=destination.size());
 std::memcpy(destination.data()+copy->dstOffset,source.data()+copy->srcOffset,copy->size);
}
struct Pin{struct R{VkBuffer buffer=H<VkBuffer>(3);}r;const R& ResourceValue()const{return r;}};
struct Image{std::shared_ptr<Pin>buffer_input_pin;Gen5ResidentBufferImageRows buffer_input_rows;};
int main(){for(size_t i=0;i<source.size();++i)source[i]=uint8_t(i*17+i/253);
 struct{uint64_t resident_buffer_images{};}presenter;
 struct{VkBuffer buffer=H<VkBuffer>(4);}staging;VkCommandBuffer command_buffer=H<VkCommandBuffer>(9);
 Image i{std::make_shared<Pin>(),Gen5ResidentBufferImageRows::Plan(0,7,3,4,2,1536,168,4,12,1540,180)};
 std::vector<Image>images{i};
'''+body+r'''
 assert(barriers==2&&copies==6&&presenter.resident_buffer_images==1);
 for(size_t row=0;row<6;++row)for(size_t x=0;x<28;++x)assert(destination[12+row*28+x]==source[4+row*256+x]);
 for(size_t x=0;x<12;++x)assert(destination[x]==0x97);
}
''')


if __name__=='__main__':
    unittest.main()

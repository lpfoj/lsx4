"""Strict actual clear recording, staging omission and default fallbacks."""
from pathlib import Path
import unittest
from tests import test_ps5_pending_retile_wiring_execution as native
from tests import test_exact_snapshot_retry_execution as extract

BASE=Path(__file__).resolve().parents[1]/'src/executor/ps5_desktop'


class NativeDepthClear(unittest.TestCase):
    execute=native.PendingRetileWiring.execute

    def fixture(self):
        return '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(BASE/'gen5_native_depth_clear.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <array>
#include <cstring>
using namespace Lsx4::Ps5Desktop;
template<class T>T H(uintptr_t v){return reinterpret_cast<T>(v);}
using Plan=Gen5NativeDepthClear;
unsigned calls{};VkImageAspectFlags expected_aspect{};VkClearDepthStencilValue received{};
void VKAPI_CALL Clear(VkCommandBuffer cmd,VkImage image,VkImageLayout layout,
 const VkClearDepthStencilValue*value,uint32_t count,const VkImageSubresourceRange*ranges){
 assert(cmd==H<VkCommandBuffer>(1)&&image==H<VkImage>(2)&&layout==VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL);
 assert(count==1&&ranges&&ranges->aspectMask==expected_aspect&&!ranges->baseMipLevel&&ranges->levelCount==1&&
  !ranges->baseArrayLayer&&ranges->layerCount==1);received=*value;++calls;
}
VkImageCreateInfo info(VkFormat format){return {VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,nullptr,0,VK_IMAGE_TYPE_2D,
 format,{1920,1080,1},1,1,VK_SAMPLE_COUNT_1_BIT,VK_IMAGE_TILING_OPTIMAL,
 VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT,
 VK_SHARING_MODE_EXCLUSIVE,0,nullptr,VK_IMAGE_LAYOUT_UNDEFINED};}
'''

    def test_all_selection_guards_unsupported_values_and_footprints_refuse(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned mode=0;mode<11;++mode){
 auto p=Plan::Create(mode!=0,mode!=1,mode!=2,mode==3,mode!=4,mode!=5,
  mode==6?VK_FORMAT_D16_UNORM:VK_FORMAT_D32_SFLOAT,mode==7?2u:0u,mode==8?2u:4u,
  mode==9?0x80000000u:0x3f800000u,1920,1080,mode==10?8294399:8294400);
 assert(!p&&!calls);}
 for(uint32_t value:{0x7fc01234u,0x7f800000u,0x3f000000u,0x80000000u})
  assert(!Plan::Create(true,true,true,false,true,true,VK_FORMAT_D32_SFLOAT,0,4,value,1920,1080,8294400));
 for(unsigned value=0;value<1024;++value)
  assert(bool(Plan::Create(true,true,true,false,true,true,VK_FORMAT_S8_UINT,1,1,value,1920,1080,2073600))==(value<256));
 assert(!Plan::Create(true,true,true,false,true,true,VK_FORMAT_D32_SFLOAT,1,1,0,1920,1080,2073600));
 assert(!Plan::Create(true,true,true,false,true,true,VK_FORMAT_D32_SFLOAT,0,4,0,0,1080,0));
 assert(!Plan::Create(true,true,true,false,true,true,VK_FORMAT_D32_SFLOAT,0,4,0,8193,1080,8193ull*1080*4));
}
''')

    def test_real_recording_preserves_exact_d32_values_and_selects_only_one_aspect(self):
        self.execute(self.fixture()+r'''
int main(){for(auto format:{VK_FORMAT_D32_SFLOAT,VK_FORMAT_D32_SFLOAT_S8_UINT})for(uint32_t bits:{0u,0x3f800000u}){
 auto p=Plan::Create(true,true,true,false,true,true,format,0,4,bits,1920,1080,8294400);assert(p);
 expected_aspect=VK_IMAGE_ASPECT_DEPTH_BIT;
 assert(p->Record(Clear,H<VkCommandBuffer>(1),H<VkImage>(2),true,info(format),VK_FORMAT_FEATURE_TRANSFER_DST_BIT));
 assert(std::bit_cast<uint32_t>(received.depth)==bits);
 }
 for(auto format:{VK_FORMAT_S8_UINT,VK_FORMAT_D32_SFLOAT_S8_UINT})for(unsigned value=0;value<256;++value){
 auto p=Plan::Create(true,true,true,false,true,true,format,1,1,value,1920,1080,2073600);assert(p);
 expected_aspect=VK_IMAGE_ASPECT_STENCIL_BIT;
 assert(p->Record(Clear,H<VkCommandBuffer>(1),H<VkImage>(2),true,info(format),VK_FORMAT_FEATURE_TRANSFER_DST_BIT));
 assert(received.stencil==value);
 }
 assert(calls==516);
 // Extra sampled/feedback usage does not forbid a transfer clear in the
 // original TRANSFER_DST scope, with the enabled feature/creation receipt.
 auto p=Plan::Create(true,true,true,false,true,true,VK_FORMAT_D32_SFLOAT,0,4,0,1920,1080,8294400);assert(p);
 auto feedback=info(VK_FORMAT_D32_SFLOAT);
 feedback.usage|=VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_ATTACHMENT_FEEDBACK_LOOP_BIT_EXT;
 expected_aspect=VK_IMAGE_ASPECT_DEPTH_BIT;
 assert(p->Record(Clear,H<VkCommandBuffer>(1),H<VkImage>(2),true,feedback,VK_FORMAT_FEATURE_TRANSFER_DST_BIT));
 assert(calls==517);
}
''')

    def test_actual_creation_mismatches_and_missing_core_command_never_record(self):
        self.execute(self.fixture()+r'''
int main(){auto p=Plan::Create(true,true,true,false,true,true,VK_FORMAT_D32_SFLOAT,0,4,0,1920,1080,8294400);assert(p);
 for(unsigned mode=0;mode<20;++mode){auto i=info(VK_FORMAT_D32_SFLOAT);
 switch(mode){case 0:i.sType=VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;break;case 1:i.pNext=&i;break;
 case 2:i.flags=VK_IMAGE_CREATE_SPARSE_BINDING_BIT;break;case 3:i.imageType=VK_IMAGE_TYPE_3D;break;
 case 4:i.format=VK_FORMAT_D32_SFLOAT_S8_UINT;break;case 5:i.extent.width=1919;break;case 6:i.extent.height=1079;break;
 case 7:i.extent.depth=2;break;case 8:i.mipLevels=2;break;case 9:i.arrayLayers=2;break;
 case 10:i.samples=VK_SAMPLE_COUNT_2_BIT;break;case 11:i.tiling=VK_IMAGE_TILING_LINEAR;break;
 case 12:i.usage=VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT;break;case 13:i.sharingMode=VK_SHARING_MODE_CONCURRENT;break;
 case 14:i.queueFamilyIndexCount=1;break;case 15:{static uint32_t f{};i.pQueueFamilyIndices=&f;break;}
 case 16:i.initialLayout=VK_IMAGE_LAYOUT_PREINITIALIZED;break;default:break;}
 assert(!p->Record(mode==17?nullptr:Clear,H<VkCommandBuffer>(1),H<VkImage>(2),mode!=18,i,
  mode==19?0:VK_FORMAT_FEATURE_TRANSFER_DST_BIT)&&!calls);
 }
 assert(!p->Record(Clear,{},H<VkImage>(2),true,info(VK_FORMAT_D32_SFLOAT),VK_FORMAT_FEATURE_TRANSFER_DST_BIT));
 assert(!p->Record(Clear,H<VkCommandBuffer>(1),{},true,info(VK_FORMAT_D32_SFLOAT),VK_FORMAT_FEATURE_TRANSFER_DST_BIT));
}
''')

    def test_dispatch_caches_even_missing_command_but_not_across_device_generation(self):
        self.execute(self.fixture()+r'''
int main(){Gen5NativeDepthClearDispatch cache;unsigned lookups{};bool available{};
 auto resolve=[&](VkDevice d,const char*n)->PFN_vkVoidFunction{
  assert(d&&!std::strcmp(n,"vkCmdClearDepthStencilImage"));++lookups;
  return available?reinterpret_cast<PFN_vkVoidFunction>(Clear):nullptr;};
 assert(!cache.Get({},1,resolve)&&!cache.Get(H<VkDevice>(1),0,resolve)&&!lookups);
 assert(!cache.Get(H<VkDevice>(1),1,resolve)&&lookups==1);available=true;
 assert(!cache.Get(H<VkDevice>(1),1,resolve)&&lookups==1);
 assert(cache.Get(H<VkDevice>(1),2,resolve)==Clear&&lookups==2);
 assert(cache.Get(H<VkDevice>(2),2,resolve)==Clear&&lookups==3);
 assert(cache.Get(H<VkDevice>(2),2,resolve)==Clear&&lookups==3);
}
''')

    def test_renderer_omits_every_cpu_range_and_keeps_original_copy_and_retirement_fallbacks(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        if '#include "executor/ps5_desktop/gen5_native_depth_clear.h"' not in source:
            self.skipTest('Native clear renderer draft parked, NOT accepted/deployed; pure planner/recording tests still execute')
        selection=extract.block(source,'            if (depth_clear_planes[plane]) {')
        self.assertIn('presenter.reference_combat_flow && defer_depth',selection)
        self.assertIn('!mutable_feedback_aspects',selection)
        self.assertNotIn('!presenter.capability_profile.attachment_feedback_loop',selection)
        self.assertIn('!presenter.render_capture && !presenter.depth_upload_diagnostic',selection)
        self.assertIn('!presenter.gpu_validation_scope.Selects',selection)
        self.assertIn('receipt.Range().address==depth_addresses[plane]',selection)
        self.assertIn('receipt.Range().bytes==copied_depth_guest_sizes[plane]',selection)
        self.assertIn('properties.optimalTilingFeatures&VK_FORMAT_FEATURE_TRANSFER_DST_BIT',selection)
        self.assertLess(selection.index('if (native_depth_clears[plane]) continue;'),selection.index('staging_size='))
        self.assertIn('if (!native_depth_clears[plane] && (depth_clear_planes[plane] || !depth_guest_snapshots[plane].empty()))',source)
        self.assertIn('!native_depth_clears[plane] && (depth_clear_planes[plane] ||',source)
        self.assertIn('if (native_depth_clears[plane]) continue; // Real original-command clear below',source)
        call=source.index('!native_depth_clears[plane]->Record(')
        begin=source.rfind('            if (native_depth_clears[plane]) {',0,call)
        record=extract.block(source[begin:],'            if (native_depth_clears[plane]) {')
        self.assertIn('creation.admitted && creation.generation==presenter.graphics_pipeline_device_generation',record)
        self.assertIn('native-depth-clear-creation',record)
        self.assertNotIn('Submit',record)
        self.assertNotIn('write_bytes',record)
        self.assertIn('vkCmdCopyBufferToImage(command_buffer,staging.buffer,depth_target.image',source[call:])
        self.assertIn('VK_ACCESS_TRANSFER_WRITE_BIT,\n            VK_ACCESS_DEPTH_STENCIL_ATTACHMENT_READ_BIT',source[call:])

    def test_header_has_no_ps4_tokens(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        self.assertFalse(GpuContentPs4Isolation().preprocess((BASE/'gen5_native_depth_clear.h').read_text()))


if __name__=='__main__':unittest.main()

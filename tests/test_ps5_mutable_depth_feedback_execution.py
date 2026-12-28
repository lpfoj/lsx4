"""Exact native sampled-view admission, never a UNORM/integer reinterpretation."""
import unittest
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as compiler

PREAMBLE = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include "gen5_mutable_depth_feedback.h"
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
struct Face{unsigned fail{},pass{},depth_fail{},write_mask=255;};
struct Attachment {bool active=true,stencil_test=true,depth_write{};Face front,back;
 uint64_t depth_address=4096,stencil_address=8192;unsigned depth_format=3,depth_tile=1,stencil_tile=1;};
struct Binding{unsigned type=9,depth=1,width=960,height=544,format=5,tile_mode=1;
 bool read=true,written{},atomic{},depth_compare{};uint64_t guest_address=8192;
 unsigned descriptor_dword_count=4;std::array<unsigned,4>descriptor{0,0,0,0xfac};};
struct Descriptor{unsigned kind=4;std::vector<size_t>resources{0};};
'''

class MutableDepthFeedback(unittest.TestCase):
    execute = compiler.GraphicsPipelineBundleCache.execute

    def test_exact_format_aspect_and_all_descriptor_uses(self):
        self.execute(r'''
int main(){Attachment a;Binding b;std::vector<Descriptor>d(1);
 auto admit=[&]{return Gen5MutableDepthSampleAspect(a,b,0,d,960,544);};
 assert(admit()==VK_IMAGE_ASPECT_STENCIL_BIT);
 b.format=1;assert(!admit());b.format=5; // R8_UNORM is NOT R8_UINT.
 for(auto face:{&a.front,&a.back})for(auto word:{&face->fail,&face->pass,&face->depth_fail}){
  *word=1;assert(!admit());face->write_mask=0;assert(admit());face->write_mask=255;*word=0;}
 d.push_back({1,{0}});assert(!admit());d.pop_back();
 b.descriptor[3]|=1u<<12;assert(!admit());b.descriptor[3]=0xfac;
 b.atomic=true;assert(!admit());b.atomic=false;b.written=true;assert(!admit());b.written=false;
 b.width=640;assert(!admit());b.width=960;b.tile_mode=2;assert(!admit());b.tile_mode=1;
 b.guest_address=a.depth_address;b.format=22;d[0].kind=1;assert(admit()==VK_IMAGE_ASPECT_DEPTH_BIT);
 a.depth_write=true;assert(!admit());a.depth_write=false;a.depth_format=1;assert(!admit());
}
''', PREAMBLE)

    def test_real_aspect_view_and_actual_creation_layout(self):
        self.execute(r'''
int main(){VkImageViewCreateInfo ci{};auto image=(VkImage)(uintptr_t)11;
 assert(Gen5MutableDepthViewInfo(image,VK_FORMAT_D32_SFLOAT_S8_UINT,VK_IMAGE_ASPECT_STENCIL_BIT,0xfac,ci));
 assert(ci.image==image&&ci.subresourceRange.aspectMask==VK_IMAGE_ASPECT_STENCIL_BIT);
 assert(ci.components.r==VK_COMPONENT_SWIZZLE_R&&ci.components.g==VK_COMPONENT_SWIZZLE_ZERO&&
  ci.components.b==VK_COMPONENT_SWIZZLE_ZERO&&ci.components.a==VK_COMPONENT_SWIZZLE_A);
 assert(!Gen5MutableDepthViewInfo(image,VK_FORMAT_D32_SFLOAT,VK_IMAGE_ASPECT_STENCIL_BIT,0xfac,ci));
 assert(!Gen5MutableDepthViewInfo(image,VK_FORMAT_S8_UINT,VK_IMAGE_ASPECT_DEPTH_BIT,0xfac,ci));
 assert(!Gen5MutableDepthViewInfo(image,VK_FORMAT_D32_SFLOAT,VK_IMAGE_ASPECT_DEPTH_BIT,2,ci));
 assert(Gen5WritableDepthLayout(VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT)==VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL);
 assert(Gen5WritableDepthLayout(VK_IMAGE_USAGE_ATTACHMENT_FEEDBACK_LOOP_BIT_EXT)==VK_IMAGE_LAYOUT_ATTACHMENT_FEEDBACK_LOOP_OPTIMAL_EXT);
}
''', PREAMBLE)

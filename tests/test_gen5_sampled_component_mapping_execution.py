"""Execute sampled-view routing, including the captured NV12 luminance defect."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class SampledMapping(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_mapping_and_view_lifetime_boundary(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_sampled_component_mapping.h').read_text()
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        functions = '\n'.join(execution.block(header, name) for name in
            ('inline bool Gen5ColorSampledBinding(', 'inline bool Gen5SampledComponentMapping('))
        resolver = execution.block(source, 'VkImageView Gen5ResolveSampledView(')
        self.execute(r'''
#include <cstdint>
#include <cassert>
#include <array>
#include <atomic>
#include <cmath>
enum VkComponentSwizzle { VK_COMPONENT_SWIZZLE_IDENTITY, VK_COMPONENT_SWIZZLE_ZERO,
 VK_COMPONENT_SWIZZLE_ONE, VK_COMPONENT_SWIZZLE_R, VK_COMPONENT_SWIZZLE_G,
 VK_COMPONENT_SWIZZLE_B, VK_COMPONENT_SWIZZLE_A };
struct VkComponentMapping { VkComponentSwizzle r,g,b,a; };
using VkDevice=int; using VkImage=int; using VkImageView=int; using VkFormat=int; using VkResult=int;
constexpr int VK_IMAGE_ASPECT_COLOR_BIT=1, VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO=2;
constexpr int VK_SUCCESS=0,VK_ERROR_FORMAT_NOT_SUPPORTED=-11,VK_NULL_HANDLE=0,ANDROID_LOG_WARN=1;
struct Gen5ImageBinding {std::array<uint32_t,8> descriptor{}; uint32_t descriptor_dword_count=8,type=9;};
struct VkImageSubresourceRange {uint32_t aspect,baseMip,levels,baseLayer,layers;};
struct VkImageViewCreateInfo {int tag;void* next;int flags;VkImage image;int type;VkFormat format;
 VkComponentMapping components;VkImageSubresourceRange range;};
int Gen5ComputeImageViewType(uint32_t type){return int(type);}
int calls=0,logs=0; bool fail=false; VkImageViewCreateInfo last{};
VkResult vkCreateImageView(VkDevice,const VkImageViewCreateInfo* info,void*,VkImageView* view){
 ++calls;last=*info;if(fail)return -1;*view=100+calls;return 0;}
template<class... T> void __android_log_print(T...){++logs;}
''' + functions + '\n' + resolver + r'''
float lane(VkComponentSwizzle s, std::array<float,4> p) {
 if(s==VK_COMPONENT_SWIZZLE_ZERO)return 0;if(s==VK_COMPONENT_SWIZZLE_ONE)return 1;
 assert(s>=VK_COMPONENT_SWIZZLE_R && s<=VK_COMPONENT_SWIZZLE_A);return p[s-VK_COMPONENT_SWIZZLE_R];
}
int main(){
 VkComponentMapping map{};
 assert(Gen5SampledComponentMapping(0x90000800,map));
 assert(map.r==VK_COMPONENT_SWIZZLE_ZERO && map.a==VK_COMPONENT_SWIZZLE_R);
 // Captured image0 is R8; Vulkan's natural alpha=1 caused white YUV output.
 assert(std::abs(lane(map.a,{.06791f,0,0,1})-.06791f)<1e-6f);
 assert(Gen5SampledComponentMapping(0x9000022c,map));
 assert(lane(map.r,{.48f,.47f,0,1})==.48f && lane(map.g,{.48f,.47f,0,1})==.47f);
 assert(lane(map.b,{.48f,.47f,0,1})==0 && lane(map.a,{.48f,.47f,0,1})==1);
 // All valid selectors and all lane positions, including permutations/constants.
 for(unsigned bits=0;bits<4096;++bits){
   bool valid=true;for(unsigned i=0;i<4;++i){auto v=(bits>>(i*3))&7;valid&=v!=2 && v!=3;}
   assert(Gen5SampledComponentMapping(bits,map)==valid);
 }
 Gen5ImageBinding guest;guest.descriptor[3]=0x90000800;
 VkImageView owned=0;
 auto resolve=[&](bool native,unsigned kind,unsigned aspect=1){
   return Gen5ResolveSampledView(1,native,kind,guest,7,9,aspect,1,10,owned);};
 assert(resolve(false,1)==10 && !calls);
 assert(resolve(true,1)==101 && owned==101 && calls==1);
 assert(last.image==7 && last.components.a==VK_COMPONENT_SWIZZLE_R);
 assert(resolve(true,1)==101 && calls==1); // Same draw may bind twice.
 for(unsigned k=0;k<25;++k) if(!Gen5ColorSampledBinding(k))
   assert(resolve(true,k)==10); // A previously created sampled alias MUST NOT leak to storage.
 assert(resolve(true,1,2)==10); // Depth comparisons retain their own semantics.
 owned=0;guest.descriptor[3]=0xfac;assert(resolve(true,1)==10 && calls==1);
 guest.descriptor[3]=0x800;guest.descriptor_dword_count=3;assert(resolve(true,1)==10);
 guest.descriptor_dword_count=8;guest.descriptor[3]=2;assert(resolve(true,1)==10 && !owned && logs==1);
 guest.descriptor[3]=0x800;fail=true;assert(resolve(true,1)==10 && !owned && logs==1);
 fail=false;assert(resolve(true,1)==103 && owned==103);
 // Next draw/retained-image checkout owns a NEW alias, not the old draw's mapping.
 owned=0;guest.descriptor[3]=0x22c;assert(resolve(true,1)==104);
 assert(last.components.a==VK_COMPONENT_SWIZZLE_ONE && last.components.g==VK_COMPONENT_SWIZZLE_G);
}
''')
        self.assertEqual(source.count('std::vector<VkImageView> sampled_views(images.size());'), 2)
        self.assertEqual(source.count('for (const auto view : sampled_views)'), 2)
        self.assertIn('images_retired && image.retained_source && images_cacheable', source)
        self.assertIn('pixel_user_data, images, sampled_views, samplers', source)


if __name__ == '__main__':
    unittest.main()

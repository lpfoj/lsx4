"""Execute production graphics allocation checkout/return, with Vulkan doubles.

No content reuse is proved by handles. Every actual upload/discard/retirement
remains in the renderer; the narrow functions tested here only transfer ownership.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class GraphicsImagePool(unittest.TestCase):
    def execute(self, source):
        compiler, env, msvc = execution.compiler_command()
        includes = ROOT / 'externals/vulkan-headers/include'
        compiler += [('/I' if msvc else '-I') + str(includes)]
        with tempfile.TemporaryDirectory(prefix='lsx4-graphics-image-pool-') as directory:
            cpp, exe = Path(directory) / 'test.cpp', Path(directory) / 'test.exe'
            cpp.write_text(source)
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            result = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_actual_allocation_functions_and_exclusive_exact_keys(self):
        text = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        draw = execution.block(text, 'bool ExecuteVulkanGen5Graphics(')
        functions = '\n'.join(execution.block(draw, start) + ';' for start in (
            'const auto destroy_image_raw =', 'const auto destroy_image =',
            'const auto create_image ='))
        vulkan = (ROOT / 'externals/vulkan-headers/include/vulkan/vulkan_core.h').as_posix()
        pool = (ROOT / 'src/executor/ps5_desktop/gen5_retired_resource_pool.h').as_posix()
        retained = (ROOT / 'src/executor/ps5_desktop/gen5_retained_image_cache.h').as_posix()
        self.execute('#include "' + vulkan + '"\n#include "' + pool + '"\n#include "' + retained + '"\n' + r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <limits>
#include <memory>
using namespace Lsx4::Ps5Desktop;
using Gen5ImageAllocationKey=std::array<std::uint64_t,16>;
using Gen5RetainedImageKey=std::array<std::uint64_t,24>;
struct Gen5RetainedImage {VkImage image{};VkDeviceMemory memory{};VkImageView view{};VkDeviceSize allocation_bytes{};};
struct NativeImage {
 VkImage image{};VkDeviceMemory memory{};VkImageView view{};
 VkFormat format{VK_FORMAT_R8G8B8A8_UNORM};uint32_t array_layers{1},aspect_mask{VK_IMAGE_ASPECT_COLOR_BIT};
 VkDeviceSize allocation_bytes{};bool retained_hit{},allocation_pool_eligible{};
 Gen5ImageAllocationKey allocation_key{};std::unique_ptr<uint8_t[]> retained_source;
 Gen5RetainedImageKey retained_key{};bool retained_sampled{},pending_pool_candidate{};std::size_t guest_size{};
};
bool supported=true;unsigned validations{},creates{},allocations{},views{},deaths{};
struct Query {VkFormat format;VkImageType type;VkImageTiling tiling;VkImageUsageFlags usage;VkImageCreateFlags flags;};
struct Capabilities {
 VkFormatProperties FormatProperties(VkPhysicalDevice,VkFormat){++validations;return {};}
 struct Support {VkResult result=VK_SUCCESS;VkImageFormatProperties limits{{8192,8192,256},1,256,VK_SAMPLE_COUNT_1_BIT,~VkDeviceSize{0}};};
 Support ImageProperties(VkPhysicalDevice,Query){return {};}
};
bool Gen5ImageFormatFeaturesSupported(VkFormatFeatureFlags,VkImageUsageFlags,bool){return supported;}
VkImageType Gen5ComputeImageType(uint32_t t){return t==10?VK_IMAGE_TYPE_3D:VK_IMAGE_TYPE_2D;}
VkImageViewType Gen5ComputeImageViewType(uint32_t t){return t==10?VK_IMAGE_VIEW_TYPE_3D:t==11?VK_IMAGE_VIEW_TYPE_2D_ARRAY:VK_IMAGE_VIEW_TYPE_2D;}
struct Presenter {
 VkDevice device{};VkPhysicalDevice physical_device{};Capabilities gen5_format_capabilities;
 bool permanently_failed{},pending_image_pool_diagnostic{};
 Gen5RetiredResourcePool<Gen5ImageAllocationKey,Gen5RetainedImage> retired_graphics_images{4096,16};
 Gen5RetainedImageCache<Gen5RetainedImageKey,Gen5RetainedImage> retained_graphics_sampled{4096,16};
};
uint32_t FindMemoryType(Presenter&,uint32_t,VkMemoryPropertyFlags){return 0;}
extern "C" {
VKAPI_ATTR VkResult VKAPI_CALL vkCreateImage(VkDevice,const VkImageCreateInfo* i,const VkAllocationCallbacks*,VkImage* out){
 assert(i->initialLayout==VK_IMAGE_LAYOUT_UNDEFINED);++creates;*out=reinterpret_cast<VkImage>(uintptr_t(creates));return VK_SUCCESS;
}
VKAPI_ATTR void VKAPI_CALL vkGetImageMemoryRequirements(VkDevice,VkImage,VkMemoryRequirements* r){*r={256,16,1};}
VKAPI_ATTR VkResult VKAPI_CALL vkAllocateMemory(VkDevice,const VkMemoryAllocateInfo*,const VkAllocationCallbacks*,VkDeviceMemory* out){
 *out=reinterpret_cast<VkDeviceMemory>(uintptr_t(++allocations));return VK_SUCCESS;
}
VKAPI_ATTR VkResult VKAPI_CALL vkBindImageMemory(VkDevice,VkImage,VkDeviceMemory,VkDeviceSize){return VK_SUCCESS;}
VKAPI_ATTR VkResult VKAPI_CALL vkCreateImageView(VkDevice,const VkImageViewCreateInfo* i,const VkAllocationCallbacks*,VkImageView* out){
 assert(i->components.r==VK_COMPONENT_SWIZZLE_IDENTITY&&i->components.g==VK_COMPONENT_SWIZZLE_IDENTITY&&
 i->components.b==VK_COMPONENT_SWIZZLE_IDENTITY&&i->components.a==VK_COMPONENT_SWIZZLE_IDENTITY);
 assert(i->subresourceRange.baseMipLevel==0&&i->subresourceRange.levelCount==1&&i->subresourceRange.baseArrayLayer==0);
 *out=reinterpret_cast<VkImageView>(uintptr_t(++views));return VK_SUCCESS;
}
VKAPI_ATTR void VKAPI_CALL vkDestroyImageView(VkDevice,VkImageView,const VkAllocationCallbacks*){++deaths;}
VKAPI_ATTR void VKAPI_CALL vkDestroyImage(VkDevice,VkImage,const VkAllocationCallbacks*){++deaths;}
VKAPI_ATTR void VKAPI_CALL vkFreeMemory(VkDevice,VkDeviceMemory,const VkAllocationCallbacks*){++deaths;}
}
int main(){
 Presenter presenter;bool reuse_images=true,pool_resources_retired=true,color_publication_complete=true;
''' + functions + r'''
 NativeImage image;
 const auto usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT;
 assert(create_image(image,8,16,1,1,usage,9));
 const Gen5ImageAllocationKey oracle{VK_IMAGE_TYPE_2D,VK_FORMAT_R8G8B8A8_UNORM,8,16,1,1,1,
 VK_SAMPLE_COUNT_1_BIT,VK_IMAGE_TILING_OPTIMAL,usage,0,VK_SHARING_MODE_EXCLUSIVE,
 VK_IMAGE_VIEW_TYPE_2D,VK_IMAGE_ASPECT_COLOR_BIT,VK_IMAGE_LAYOUT_UNDEFINED,0};
 assert(image.allocation_key==oracle&&creates==1&&views==1&&allocations==1);
 auto first=image.image;destroy_image(image);assert(!image.image&&presenter.retired_graphics_images.Count()==1&&deaths==0);
 supported=false;assert(!create_image(image,8,16,1,1,usage,9));
 assert(presenter.retired_graphics_images.Count()==1&&creates==1);supported=true;
 assert(create_image(image,8,16,1,1,usage,9)&&image.image==first&&creates==1&&validations==3);
 assert(!image.retained_hit); // Allocation is NOT proof of fresh contents.
 NativeImage concurrent;assert(create_image(concurrent,8,16,1,1,usage,9)&&concurrent.image!=first&&creates==2);
 destroy_image(concurrent);destroy_image(image);assert(presenter.retired_graphics_images.Count()==2);
 // Every changed image/view field in the key must fail exact checkout.
 for(unsigned field=0;field<16;++field){auto key=oracle;++key[field];Gen5RetainedImage out;
  assert(!presenter.retired_graphics_images.Take(key,out));}
 NativeImage variant;variant.aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT;
 assert(create_image(variant,8,16,1,1,usage,9)&&creates==3);
 color_publication_complete=false;destroy_image(variant);assert(deaths==3&&presenter.retired_graphics_images.Count()==2);
 variant.format=VK_FORMAT_R16G16B16A16_SFLOAT;
 assert(create_image(variant,8,16,1,1,usage,9)&&creates==4);destroy_image(variant);
 assert(create_image(variant,9,16,1,1,usage,9)&&creates==5);destroy_image(variant);
 assert(create_image(variant,8,17,1,1,usage,9)&&creates==6);destroy_image(variant);
 assert(create_image(variant,8,16,2,1,usage,10)&&creates==7);destroy_image(variant);
 assert(create_image(variant,8,16,1,2,usage,11)&&creates==8);destroy_image(variant);
 assert(create_image(variant,8,16,1,1,usage|VK_IMAGE_USAGE_STORAGE_BIT,9)&&creates==9);destroy_image(variant);
 // A content-cache candidate must not also acquire/return allocation ownership.
 color_publication_complete=true;variant.retained_source.reset(new uint8_t[1]);
 assert(create_image(variant,8,16,1,1,usage,9)&&creates==10&&!variant.allocation_pool_eligible);
 destroy_image(variant);assert(presenter.retired_graphics_images.Count()==2);
 // Neither incomplete publication, unknown retirement nor device failure permits reuse.
 assert(create_image(variant,8,16,1,1,usage,9));pool_resources_retired=false;destroy_image(variant);
 assert(presenter.retired_graphics_images.Count()==1);pool_resources_retired=true;
 assert(create_image(variant,8,16,1,1,usage,9));presenter.permanently_failed=true;destroy_image(variant);
 assert(presenter.retired_graphics_images.Count()==0);presenter.permanently_failed=false;
 reuse_images=false;assert(create_image(variant,8,16,1,1,usage,9)&&!variant.allocation_pool_eligible);
 destroy_image(variant);assert(presenter.retired_graphics_images.Count()==0);
 // The new selector alone cannot broaden ordinary sampled/allocation admission.
 presenter.pending_image_pool_diagnostic=true;
 assert(create_image(variant,8,16,1,1,usage,9)&&!variant.allocation_pool_eligible);
 destroy_image(variant);assert(presenter.retired_graphics_images.Count()==0);
 // Only an actual deferred attachment candidate gets the COMPLETE original key.
 variant.pending_pool_candidate=true;
 assert(create_image(variant,8,16,1,1,usage,9)&&variant.allocation_pool_eligible);
 assert(variant.allocation_key==oracle);
 destroy_image(variant);assert(presenter.retired_graphics_images.Count()==0);
 // Pending release, not the ordinary cleanup above, independently proves its
 // checked publication/retirement before returning an allocation (separate test).
}
''')

    def test_production_freshness_retirement_and_legacy_isolation(self):
        text = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        draw = execution.block(text, 'bool ExecuteVulkanGen5Graphics(')
        create = execution.block(draw, 'const auto create_image =')
        self.assertIn('draw.native_raster_domain && presenter.graphics_image_pool_diagnostic', draw)
        self.assertLess(create.index('Gen5ImageFormatFeaturesSupported('), create.index('retired_graphics_images.Take('))
        self.assertLess(create.index('support.result != VK_SUCCESS'), create.index('retired_graphics_images.Take('))
        self.assertIn('!native.retained_source', create)
        self.assertNotIn('retained_hit=true', create)
        self.assertNotIn('retained_hit = true', create)
        self.assertIn('color_publication_complete=copied;', draw)
        returned = execution.block(draw, 'const auto destroy_image =')
        for gate in ('pool_resources_retired && color_publication_complete',
                     '!image.retained_source', '!presenter.permanently_failed'):
            self.assertIn(gate, returned)
        self.assertIn('snapshot.ReadAll(', draw)
        self.assertIn('VK_IMAGE_LAYOUT_UNDEFINED', draw)
        self.assertGreaterEqual(draw.count('vkCmdCopyBufferToImage('), 3)
        pending=draw.index('pool_resources_retired=false;')
        self.assertLess(pending,draw.index('SubmitCommandBuffersAndRetire(',pending))
        teardown=execution.block(text,'void DestroyPresenter(')
        self.assertLess(teardown.index('WaitForPresenterDeviceRetirement('),teardown.index('retired_graphics_images.Clear('))
        self.assertLess(teardown.index('retired_graphics_images.Clear('),teardown.index('vkDestroyDevice('))


if __name__ == '__main__':
    unittest.main()

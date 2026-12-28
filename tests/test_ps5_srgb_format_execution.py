"""Execute the isolated PS5 presenter's sRGB storage/format admission contracts.

Reference: narrow sRGB render-target byte sizes.
These tests compile LSX4's production helpers; no Vulkan device is required.
"""
from pathlib import Path
import re
import unittest

from tests import test_exact_snapshot_retry_execution as execution_support

block = execution_support.block

ROOT = Path(__file__).resolve().parents[1]
PRESENTER = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class Ps5SrgbFormat(unittest.TestCase):
    execute = execution_support.ExactSnapshotRetry.execute

    def helpers(self):
        text = PRESENTER.read_text()
        source = '\n'.join([
            block(text, 'struct Gen5GuestFormat') + ';',
            block(text, 'Gen5GuestFormat GetGen5GuestFormat('),
            block(text, 'Gen5GuestFormat GetGen5RenderTargetFormat('),
            block(text, 'bool Gen5ImageFormatFeaturesSupported('),
        ])
        formats = sorted(set(re.findall(r'\bVK_FORMAT_(?!FEATURE_)\w+', source)))
        features = sorted(set(re.findall(r'\bVK_FORMAT_FEATURE_\w+', source)))
        usages = sorted(set(re.findall(r'\bVK_IMAGE_USAGE_\w+', source)))
        enums = 'enum VkFormat {' + ','.join(formats) + '};\n'
        for names in (features, usages):
            enums += '\n'.join(f'constexpr unsigned {name}=1u<<{i};'
                               for i, name in enumerate(names)) + '\n'
        return ('#include <cassert>\n#include <cstdint>\n#include <initializer_list>\n' + enums +
                'using VkFormatFeatureFlags=unsigned;\n'
                'using VkImageUsageFlags=unsigned;\n' + source)

    def test_srgb_byte_spans_and_legacy_mappings(self):
        self.execute(self.helpers() + r'''
int main() {
  const auto check=[](Gen5GuestFormat f, VkFormat vk, unsigned bytes) {
    assert(f.vulkan==vk && f.element_bytes==bytes);
    assert(f.block_width==1 && f.block_height==1);
  };
  check(GetGen5GuestFormat(128),VK_FORMAT_R8_SRGB,1);
  check(GetGen5GuestFormat(129),VK_FORMAT_R8G8_SRGB,2);
  check(GetGen5GuestFormat(130),VK_FORMAT_R8G8B8A8_SRGB,4);
  for (unsigned type : {6u,9u}) {
    check(GetGen5RenderTargetFormat(1,type,0),VK_FORMAT_R8_SRGB,1);
    check(GetGen5RenderTargetFormat(3,type,0),VK_FORMAT_R8G8_SRGB,2);
    for (unsigned order : {1u,2u,3u,0xffffffffu}) {
      assert(GetGen5RenderTargetFormat(1,type,order).element_bytes==0);
      assert(GetGen5RenderTargetFormat(3,type,order).element_bytes==0);
    }
    check(GetGen5RenderTargetFormat(10,type,0),VK_FORMAT_R8G8B8A8_SRGB,4);
    check(GetGen5RenderTargetFormat(10,type,1),VK_FORMAT_B8G8R8A8_SRGB,4);
  }
  check(GetGen5GuestFormat(56),VK_FORMAT_R8G8B8A8_UNORM,4);
  check(GetGen5GuestFormat(128,true),VK_FORMAT_R32_UINT,4);
  check(GetGen5RenderTargetFormat(10,0,0),VK_FORMAT_R8G8B8A8_UNORM,4);
  check(GetGen5RenderTargetFormat(12,7,0),VK_FORMAT_R16G16B16A16_SFLOAT,8);
  assert(GetGen5GuestFormat(0xffffffffu).element_bytes==0);
  const auto bc=GetGen5GuestFormat(170);
  assert(bc.vulkan==VK_FORMAT_BC1_RGBA_SRGB_BLOCK && bc.element_bytes==8);
  assert(bc.block_width==4 && bc.block_height==4);
}
''')

    def test_actual_features_not_format_name_enable_usage(self):
        self.execute(self.helpers() + r'''
int main() {
  const unsigned copy=VK_FORMAT_FEATURE_TRANSFER_SRC_BIT|
                      VK_FORMAT_FEATURE_TRANSFER_DST_BIT;
  const unsigned usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT|
                       VK_IMAGE_USAGE_TRANSFER_DST_BIT|
                       VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT;
  const unsigned rt=copy|VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BIT;
  assert(!Gen5ImageFormatFeaturesSupported(0,usage,false));
  assert(!Gen5ImageFormatFeaturesSupported(copy,usage,false));
  assert(Gen5ImageFormatFeaturesSupported(rt,usage,false));
  assert(!Gen5ImageFormatFeaturesSupported(rt,usage,true));
  assert(Gen5ImageFormatFeaturesSupported(
      rt|VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BLEND_BIT,usage,true));
  const unsigned sample=VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
  assert(!Gen5ImageFormatFeaturesSupported(copy,sample,false));
  assert(Gen5ImageFormatFeaturesSupported(
      copy|VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT,sample,true));
  assert(!Gen5ImageFormatFeaturesSupported(
      copy|VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT,sample|VK_IMAGE_USAGE_STORAGE_BIT,false));
  const unsigned depth=VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT|
                       VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
  assert(!Gen5ImageFormatFeaturesSupported(copy,depth,false));
  assert(!Gen5ImageFormatFeaturesSupported(rt,depth,false));
  assert(Gen5ImageFormatFeaturesSupported(
      copy|VK_FORMAT_FEATURE_DEPTH_STENCIL_ATTACHMENT_BIT,depth,false));
  assert(!Gen5ImageFormatFeaturesSupported(
      VK_FORMAT_FEATURE_DEPTH_STENCIL_ATTACHMENT_BIT,depth,false));
}
''')

    def test_cb_storage_widths_match_sampled_views_and_never_widen_native(self):
        self.execute(self.helpers() + r'''
int main() {
  const auto check=[](unsigned layout, unsigned type, VkFormat vk, unsigned bytes) {
    const auto f=GetGen5RenderTargetFormat(layout,type,0);
    assert(f.vulkan==vk && f.element_bytes==bytes);
  };
  check(1,0,VK_FORMAT_R8_UNORM,1); check(1,1,VK_FORMAT_R8_SNORM,1);
  check(1,4,VK_FORMAT_R8_UINT,1); check(1,5,VK_FORMAT_R8_SINT,1);
  check(2,0,VK_FORMAT_R16_UNORM,2); check(2,1,VK_FORMAT_R16_SNORM,2);
  check(2,4,VK_FORMAT_R16_UINT,2); check(2,5,VK_FORMAT_R16_SINT,2);
  check(2,7,VK_FORMAT_R16_SFLOAT,2);
  check(3,0,VK_FORMAT_R8G8_UNORM,2); check(3,1,VK_FORMAT_R8G8_SNORM,2);
  check(3,4,VK_FORMAT_R8G8_UINT,2); check(3,5,VK_FORMAT_R8G8_SINT,2);
  check(4,4,VK_FORMAT_R32_UINT,4); check(4,5,VK_FORMAT_R32_SINT,4);
  check(5,0,VK_FORMAT_R16G16_UNORM,4); check(5,1,VK_FORMAT_R16G16_SNORM,4);
  check(5,4,VK_FORMAT_R16G16_UINT,4); check(5,5,VK_FORMAT_R16G16_SINT,4);
  check(5,7,VK_FORMAT_R16G16_SFLOAT,4);
  check(11,4,VK_FORMAT_R32G32_UINT,8); check(11,5,VK_FORMAT_R32G32_SINT,8);
  check(11,7,VK_FORMAT_R32G32_SFLOAT,8);
  check(12,1,VK_FORMAT_R16G16B16A16_SNORM,8); check(12,5,VK_FORMAT_R16G16B16A16_SINT,8);
  check(14,4,VK_FORMAT_R32G32B32A32_UINT,16); check(14,5,VK_FORMAT_R32G32B32A32_SINT,16);
  check(14,7,VK_FORMAT_R32G32B32A32_SFLOAT,16);
  // Captured Astro transition: CB COLOR_8_8/UNORM is sampled as BufferFormat14.
  const auto target=GetGen5RenderTargetFormat(3,0,0), sampled=GetGen5GuestFormat(14);
  assert(target.vulkan==sampled.vulkan && target.element_bytes==sampled.element_bytes);
  assert(uint64_t(1920)*1080*target.element_bytes==4147200); // NOT 8294400.
  for(unsigned layout : {1u,2u,3u,5u,11u,14u}) {
    for(unsigned type : {0u,1u,4u,5u,7u})
      assert(GetGen5RenderTargetFormat(layout,type,1).element_bytes==0);
    assert(GetGen5RenderTargetFormat(layout,15,0).element_bytes==0);
  }
}
''')
        graphics=block(PRESENTER.read_text(),'bool ExecuteVulkanGen5Graphics(')
        invalid=block(graphics,'if (target_format.vulkan == VK_FORMAT_UNDEFINED')
        native=block(invalid,'if (draw.native_raster_domain)')
        self.assertIn('return reject("native-target-format-contract")',native)
        self.assertLess(invalid.index('if (draw.native_raster_domain)'),invalid.index('\n        target_format ='))

    def test_admission_precedes_driver_creation_and_preserves_narrow_span(self):
        text = PRESENTER.read_text()
        graphics = block(text, 'bool ExecuteVulkanGen5Graphics(')
        create = block(graphics, 'const auto create_image =')
        self.assertLess(create.index('Gen5ImageFormatFeaturesSupported('),
                        create.index('vkCreateImage('))
        self.assertLess(create.index('gen5_format_capabilities.ImageProperties('),
                        create.index('vkCreateImage('))
        invalid = block(graphics, 'if (target_format.vulkan == VK_FORMAT_UNDEFINED')
        self.assertLess(invalid.index('return reject("narrow-srgb-target-order")'),
                        invalid.index('\n        target_format ='))
        self.assertIn('target.element_bytes = target_format.element_bytes;', graphics)
        self.assertIn('render_height * target.element_bytes', graphics)

    def test_capabilities_cached_per_device_and_complete_usage_tuple(self):
        text = PRESENTER.read_text()
        source = '\n'.join(block(text, 'struct ' + name) + ';' for name in (
            'Gen5ImageFormatQuery {', 'Gen5ImageFormatQueryHash {',
            'Gen5FormatCapabilityCache {'))
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <unordered_map>
using VkPhysicalDevice=std::uintptr_t;
using VkFormat=unsigned;
using VkImageType=unsigned;
using VkImageTiling=unsigned;
using VkImageUsageFlags=unsigned;
using VkImageCreateFlags=unsigned;
using VkResult=int;
constexpr VkResult VK_SUCCESS=0, VK_ERROR_FORMAT_NOT_SUPPORTED=-11;
struct VkFormatProperties {unsigned optimalTilingFeatures;};
struct VkImageFormatProperties {unsigned maxMipLevels;};
unsigned format_calls=0, image_calls=0;
VkResult next_result=VK_SUCCESS;
void vkGetPhysicalDeviceFormatProperties(VkPhysicalDevice d, VkFormat f,
                                        VkFormatProperties* out) {
  ++format_calls; out->optimalTilingFeatures=unsigned(d)+f;
}
VkResult vkGetPhysicalDeviceImageFormatProperties(
    VkPhysicalDevice, VkFormat, VkImageType, VkImageTiling,
    VkImageUsageFlags, VkImageCreateFlags, VkImageFormatProperties* out) {
  ++image_calls; out->maxMipLevels=17; return next_result;
}
''' + source + r'''
int main() {
  Gen5FormatCapabilityCache cache;
  assert(cache.FormatProperties(1,128).optimalTilingFeatures==129);
  cache.FormatProperties(1,128); assert(format_calls==1);
  cache.FormatProperties(1,129); assert(format_calls==2);
  Gen5ImageFormatQuery key{128,1,1,3,0};
  assert(cache.ImageProperties(1,key).limits.maxMipLevels==17);
  cache.ImageProperties(1,key); assert(image_calls==1);
  for(unsigned i=0;i<5;++i) {
    auto different=key;
    switch(i) {
    case 0: ++different.format; break;
    case 1: ++different.type; break;
    case 2: ++different.tiling; break;
    case 3: ++different.usage; break;
    case 4: ++different.flags; break;
    }
    cache.ImageProperties(1,different);
  }
  assert(image_calls==6); // Every input affecting support is part of the key.
  key.format=500;
  next_result=VK_ERROR_FORMAT_NOT_SUPPORTED;
  assert(cache.ImageProperties(1,key).result==VK_ERROR_FORMAT_NOT_SUPPORTED);
  cache.ImageProperties(1,key); assert(image_calls==7);
  key.format=501; next_result=-1; // A transient allocation/driver failure.
  cache.ImageProperties(1,key); cache.ImageProperties(1,key);
  assert(image_calls==9);
  next_result=VK_SUCCESS; cache.ImageProperties(1,key);
  cache.ImageProperties(1,key); assert(image_calls==10);
  assert(cache.FormatProperties(2,128).optimalTilingFeatures==130);
  assert(cache.images.empty() && format_calls==3);
  cache.ImageProperties(2,key); assert(image_calls==11);
  // Same physical handle after Presenter teardown must not inherit old data.
  cache={}; cache.ImageProperties(2,key); assert(image_calls==12);
  for(unsigned f=1000;f<1300;++f) {
    key.format=f; cache.FormatProperties(2,f); cache.ImageProperties(2,key);
    assert(cache.formats.size()<=Gen5FormatCapabilityCache::MaxEntries);
    assert(cache.images.size()<=Gen5FormatCapabilityCache::MaxEntries);
  }
}
''')
        presenter = block(text, 'struct Presenter {')
        self.assertIn('Gen5FormatCapabilityCache gen5_format_capabilities;', presenter)
        destroy = block(text, 'void DestroyPresenter(')
        self.assertIn('presenter = {};', destroy)


if __name__ == '__main__':
    unittest.main()

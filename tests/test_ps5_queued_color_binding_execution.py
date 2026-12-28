"""Execute exact GPU image binding admission without widening CPU authority."""
import unittest
from tests import test_ps5_queued_color_admission_execution as admission
from tests import test_ps5_queued_color_input_execution as copy_input
from tests import test_exact_snapshot_retry_execution as extract

BASE = copy_input.BASE


class ColorBinding(unittest.TestCase):
    execute = admission.QueuedColorAdmission.execute

    def fixture(self):
        return admission.QueuedColorAdmission().fixture() + '\n#include "gen5_queued_color_input.h"\n'

    def test_tiny_combined_creation_preserves_old_sampled_namespace_and_footprint_rules(self):
        self.execute(self.fixture() + r'''
int main(){Fixture f;tiny(f);
 assert(!Gen5PublishedSampledShapeEligible(f.shape));
 assert(Gen5QueuedColorSampledShapeEligible(f.shape));
 Gen5PublishedSampledKey key{};bool old_sampleable=true;
 f.image.usage|=VK_IMAGE_USAGE_SAMPLED_BIT;
 assert(queued(f,key,old_sampleable)&&!old_sampleable&&key[0]==UINT64_C(0x5155455545445241));
 assert(!Gen5PublishedSampledShapeEligible(f.shape));
 assert(Gen5QueuedColorSampledBindingCompatible(f.image.usage,VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT,false));
 assert(!Gen5QueuedColorSampledBindingCompatible(f.image.usage,VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT,true));
 assert(Gen5QueuedColorSampledBindingCompatible(f.image.usage,
  VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT|VK_FORMAT_FEATURE_SAMPLED_IMAGE_FILTER_LINEAR_BIT,true));
}
''', preamble='')

    def test_missing_usage_unsupported_features_or_changed_byte_representation_keep_copy_fallback(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned n=0;n<17;++n){Fixture f;tiny(f);f.image.usage|=VK_IMAGE_USAGE_SAMPLED_BIT;
 VkFormatFeatureFlags features=VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT;
 switch(n){
 case 0:f.image.usage&=~VK_IMAGE_USAGE_SAMPLED_BIT;break;
 case 1:f.image.usage|=VK_IMAGE_USAGE_STORAGE_BIT;break;
 case 2:features=0;break;
 case 3:f.shape.format=VK_FORMAT_D32_SFLOAT;break;
 case 4:f.shape.format=VK_FORMAT_BC1_RGBA_UNORM_BLOCK;break;
 case 5:f.shape.width=0;break;case 6:f.shape.height=8193;break;
 case 7:--f.shape.guest_bytes;break;case 8:++f.shape.linear_bytes;break;
 case 9:++f.shape.element_bytes;break;case 10:++f.shape.address;break;
 case 11:f.shape.tile=30;break;case 12:f.shape.address=UINT64_MAX-255;break;
 case 13:f.image.usage&=~VK_IMAGE_USAGE_TRANSFER_SRC_BIT;break;
 case 14:f.image.usage&=~VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT;break;
 case 15:f.shape.address=0;break;
 case 16:f.shape.format=VK_FORMAT_D24_UNORM_S8_UINT;break;
 }
 if(n<3||n==13||n==14)assert(!Gen5QueuedColorSampledBindingCompatible(f.image.usage,features,false));
 else assert(!Gen5QueuedColorSampledShapeEligible(f.shape));
}}
''', preamble='')

    def test_native_bgra_packed_and_signed_formats_bind_exactly_without_widening_old_cpu_cache(self):
        self.execute(self.fixture() + r'''
int main(){for(auto format:{VK_FORMAT_B8G8R8A8_UNORM,VK_FORMAT_B8G8R8A8_SRGB,
 VK_FORMAT_A2B10G10R10_UNORM_PACK32,VK_FORMAT_R16G16_SNORM,VK_FORMAT_R8G8B8A8_SINT}){
 Fixture f;tiny(f);f.shape.format=format;f.shape.element_bytes=Gen5QueuedNativeColorElementBytes(format);
 assert(f.shape.element_bytes==4);assert(!Gen5PublishedSampledShapeEligible(f.shape));
 assert(Gen5QueuedColorSampledShapeEligible(f.shape));
 f.image.format=f.view.format=format;f.image.usage|=VK_IMAGE_USAGE_SAMPLED_BIT;
 Gen5PublishedSampledKey key{};bool sampleable=true;
 assert(queued(f,key,sampleable)&&!sampleable&&key[0]==UINT64_C(0x5155455545445241));
 assert(Gen5QueuedColorSampledBindingCompatible(f.image.usage,VK_FORMAT_FEATURE_SAMPLED_IMAGE_BIT,false));
}}
''', preamble='')

    def test_actual_renderer_transfers_original_pin_without_reupload_or_depth_aliasing(self):
        text = (BASE / 'vulkan_presenter.cpp').read_text()
        source = extract.block(text, 'if (presenter.queued_color_input_copy && draw.native_raster_domain')
        self.assertIn('FindGen5QueuedColorInput', source)
        self.assertIn('Gen5PendingColorsOverlap', source)
        self.assertIn('AgcDepthRangesOverlap', source)
        self.assertIn('presenter.reference_combat_flow && !guest.depth_compare', source)
        self.assertIn('properties.optimalTilingFeatures', source)
        self.assertIn('native.queued_pin = std::move(native.depth_sample_pin);', source)
        self.assertIn('native.color_input_copy = false;', source)
        self.assertNotIn('read_bytes(', source)
        self.assertNotIn('vkCmdCopy', source)
        self.assertIn('native.depth_sample_pin || native.queued_pin || native.buffer_input_pin', text)
        self.assertIn('owned.queued_sampled_pins.push_back(std::move(image.queued_pin));', text)
        self.assertIn('native.queued_pin && !RecordGen5QueuedSampledDependency', text)

    def test_actual_small_target_creation_selects_combined_usage_only_in_trial_and_preserves_failure_fallback(self):
        source = (BASE / 'vulkan_presenter.cpp').read_text()
        create = extract.block(source, 'const auto create_color_target =') + ';\n'
        self.execute(self.fixture() + r'''
unsigned frees{},destroys{};
void vkDestroyImageView(VkDevice,VkImageView,const void*){++destroys;}
void vkDestroyImage(VkDevice,VkImage,const void*){++destroys;}
void vkFreeMemory(VkDevice,VkDeviceMemory,const void*){++frees;}
bool AgcDepthRangesOverlap(uint64_t a,size_t n,uint64_t b,size_t m){return n&&m&&a<b+m&&b<a+n;}
int main(){for(unsigned scenario=0;scenario<10;++scenario){
 struct Image{VkImage image{};VkDeviceMemory memory{};VkImageView view{};VkDeviceSize allocation_bytes{};
  bool retained_hit{},allocation_pool_eligible{};std::array<uint64_t,24>allocation_key{};
  struct{bool admitted{};}published_sampled_creation;
  unsigned element_bytes=4;VkFormat format=VK_FORMAT_R8G8B8A8_UNORM;size_t guest_size=65536,linear_size=512;};
 using NativeImage=Image;
 struct Color{uint64_t address=0x10000;unsigned tile=27;};
 struct {bool reference_combat_flow=true,graphics_cpu_linear_upload_diagnostic=true,graphics_sampled_shared_pins_diagnostic=true,permanently_failed{};
  VkDevice device=handle<VkDevice>(1);uint64_t graphics_published_sampled_creations{};
  struct{bool selected{};bool Selects(uint64_t,uint64_t)const{return selected;}}gpu_validation_scope;}presenter;
 struct {uint64_t vertex_shader_address=1,pixel_shader_address=2;struct{std::array<Color,8>slots;}color_targets;}draw;
 std::array<Image,8>color_images;auto&native=color_images[0];
 unsigned render_width=16,render_height=8,color_count=1,color_mask=1;bool defer_colors=true;
 std::array<unsigned,2>depth_bytes{};std::array<uint64_t,2>depth_addresses{};
 std::array<std::vector<uint8_t>,2>depth_guest_snapshots;std::vector<uint8_t>depth_htile_snapshot;
 struct{uint64_t htile_address{};}depth_attachment;VkResult image_create_failure=VK_SUCCESS;
 if(scenario==1)presenter.reference_combat_flow=false;
 if(scenario==4)presenter.graphics_sampled_shared_pins_diagnostic=false;
 if(scenario==5)presenter.graphics_cpu_linear_upload_diagnostic=false;
 if(scenario==6)presenter.gpu_validation_scope.selected=true;
 if(scenario==7)defer_colors=false;
 if(scenario==8){depth_bytes[0]=4;depth_addresses[0]=0x10000;depth_guest_snapshots[0].resize(65536);}
 if(scenario==9)native.format=VK_FORMAT_BC1_RGBA_UNORM_BLOCK;
 std::vector<VkImageUsageFlags>usages;frees=destroys=0;
 const auto create_image=[&](Image&n,unsigned w,unsigned h,unsigned,unsigned,VkImageUsageFlags usage,unsigned,bool){
  assert(w==16&&h==8);usages.push_back(usage);
  n.image=handle<VkImage>(3);n.memory=handle<VkDeviceMemory>(4);n.view=handle<VkImageView>(5);n.allocation_bytes=65536;
  if((usage&VK_IMAGE_USAGE_SAMPLED_BIT)&&(scenario==2||scenario==3)){
   image_create_failure=scenario==3?VK_ERROR_DEVICE_LOST:VK_ERROR_FORMAT_NOT_SUPPORTED;return false;}
  n.published_sampled_creation.admitted=true;return true;};
''' + create + r'''
 const bool result=create_color_target(native,draw.color_targets.slots[0],false);
 assert(result==(scenario!=3)&&presenter.permanently_failed==(scenario==3));
 const bool attempted=scenario==0||scenario==2||scenario==3;
 assert(bool(usages.front()&VK_IMAGE_USAGE_SAMPLED_BIT)==attempted);
 assert(usages.size()==(scenario==2?2:1));
 assert(frees==unsigned(scenario==2||scenario==3)&&destroys==2*unsigned(scenario==2||scenario==3));
 if(scenario==2)assert(!(usages.back()&VK_IMAGE_USAGE_SAMPLED_BIT));
 assert(presenter.graphics_published_sampled_creations==unsigned(scenario==0));
}}
''', preamble='')

    def test_original_upload_recording_with_color_pin_keeps_dependency_and_avoids_both_copies(self):
        original = copy_input.ColorInput.execute
        def extra_case(test, cpp, *args, **kwargs):
            cpp = cpp.replace('const bool gpu=mode==1,direct=mode>=2;',
                              'const bool gpu=mode==1,direct=mode>=2,color=mode==4;')
            cpp = cpp.replace('if(mode==3)n.format=VK_FORMAT_D32_SFLOAT;',
                'if(mode==3)n.format=VK_FORMAT_D32_SFLOAT;'
                'if(color){n.queued_pin=std::move(n.depth_sample_pin);n.direct_depth_binding=false;'
                'n.aspect_mask=VK_IMAGE_ASPECT_COLOR_BIT;}')
            cpp = cpp.replace('assert(presenter.queued_depth_binding_stats.reads==unsigned(direct));',
                              'assert(presenter.queued_depth_binding_stats.reads==unsigned(direct&&!color));')
            cpp = cpp.replace('b.aspect==(mode==3?', 'b.aspect==(color?VK_IMAGE_ASPECT_COLOR_BIT:mode==3?')
            cpp = cpp.replace('unsigned mode=0;mode<4;', 'unsigned mode=0;mode<5;')
            return original(test, cpp, *args, **kwargs)
        proxy = copy_input.ColorInput()
        proxy.execute = lambda cpp, *args, **kwargs: extra_case(proxy, cpp, *args, **kwargs)
        proxy.test_actual_upload_recording_preserves_both_final_barrier_routes_and_old_cpu_uploads()

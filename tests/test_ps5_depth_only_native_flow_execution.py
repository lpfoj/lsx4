"""Real no-color construction/recording -> original queued publication/retirement.

Vulkan PFNs and runtime gates are explicit host seams, not a real GPU or FPS
test. Production statement bodies/conditions are extracted without replacement.
Legacy color target control executes the same bodies with the selector absent.
"""
import unittest
from tests import test_ps5_dormant_depth_epoch_execution as dormant
from tests import test_exact_snapshot_retry_execution as extract


class DepthOnlyNativeFlow(unittest.TestCase):
    execute = dormant.DormantDepthEpoch.execute

    def test_actual_zero_color_shape_framebuffer_and_all_target_commands_under_both_driver_routes(self):
        text = dormant.epoch.whole.cohort.SOURCE.read_text()
        graphics = extract.block(text, 'bool ExecuteVulkanGen5Graphics(')
        shape_begin = graphics.index('    if (!depth_only_flow) {\n#endif\n    auto target_format')
        shape_end = graphics.index('    std::array<Gen5AttachmentSnapshot,8> color_snapshots;', shape_begin)


        shape = '#if defined(LSX4_PS5_DESKTOP_PATH)\n' + graphics[shape_begin:shape_end]
        create_begin = graphics.index('    if (\n#if defined(LSX4_PS5_DESKTOP_PATH)\n        !depth_only_flow &&')
        create_end = graphics.index('    for(unsigned slot=0;slot<color_count;++slot)', create_begin)
        create = graphics[create_begin:create_end]
        pass_begin = graphics.index('    std::vector<VkAttachmentDescription> attachments;')
        pass_end = graphics.index('#if defined(LSX4_PS5_DESKTOP_PATH)\n    if (measure_pipeline_creation', pass_begin)
        render_pass = graphics[pass_begin:pass_end]
        framebuffer = extract.block(graphics, '    const VkFramebufferCreateInfo framebuffer_info{') + ';'
        recording = graphics[graphics.index('    DriverCommandState driver_state{};'):]
        upload_begin = extract.block(recording, '    if (g_driver_optimization_enabled) {')
        upload_legacy = extract.block(recording, '    if (!g_driver_optimization_enabled && !target.retained_hit')
        copy_begin = recording.index('    const VkBufferImageCopy target_copy{')
        copy_end = recording.index('    std::array<VkBufferImageCopy,8> color_copies', copy_begin)
        upload_copy = recording[copy_begin:copy_end]
        finish_begin = recording.index('    if (g_driver_optimization_enabled) {\n        std::vector<DriverImageBarrier> upload_finish;')
        finish_end = recording.index('    const VkRenderPassBeginInfo render_begin', finish_begin)
        upload_finish = recording[finish_begin:finish_end]
        out_begin = recording.index('    if (!g_driver_optimization_enabled && !defer_colors) {')
        out_end = recording.index('    for(unsigned slot=0;slot<color_count;++slot)', out_begin)
        output_copy = recording[out_begin:out_end]
        prefix = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define VK_NO_PROTOTYPES 1
#include <vulkan/vulkan.h>
#include <array>
#include <vector>
#include <span>
#include <cassert>
#include <cstdint>
using std::size_t;
template<class T>T H(unsigned n){return reinterpret_cast<T>(uintptr_t(n));}
struct Gen5GuestFormat{VkFormat vulkan;unsigned element_bytes;};
Gen5GuestFormat GetGen5RenderTargetFormat(unsigned,unsigned,unsigned){return {VK_FORMAT_R8G8B8A8_UNORM,4};}
struct Image{VkImage image{};VkImageView view{};VkFormat format{};unsigned element_bytes{};
 size_t linear_size{},guest_size{},staging_offset{};bool retained_hit{},pending_adopted{},retained_sampled{};
 unsigned array_layers=1;VkImageAspectFlags aspect_mask=VK_IMAGE_ASPECT_COLOR_BIT;
 const Image&ResourceValue()const{return *this;}};
struct Pin{Image value;explicit operator bool()const{return false;}const Image*operator->()const{return &value;}};
struct DriverImageBarrier{VkImage image;VkImageLayout old_layout,new_layout;int old_access,new_access;
 int old_stage,new_stage;unsigned layers=1;VkImageAspectFlags aspect=VK_IMAGE_ASPECT_COLOR_BIT;};
unsigned allocations{},uploads{},downloads{},barriers{};
void EmitDriverImageBarriers(VkCommandBuffer,std::span<const DriverImageBarrier>list){for(auto&b:list){assert(b.image);++barriers;}}
template<class...A>void ImageBarrier(VkCommandBuffer,VkImage image,A...){assert(image);++barriers;}
template<class...A>bool RecordGen5PublishedAttachmentCopy(A...){assert(false);return false;}
void vkCmdCopyImage(VkCommandBuffer,VkImage,VkImageLayout,VkImage,VkImageLayout,unsigned,const VkImageCopy*){assert(false);}
void vkCmdCopyBufferToImage(VkCommandBuffer,VkBuffer,VkImage image,VkImageLayout,unsigned,const VkBufferImageCopy*){assert(image);++uploads;}
void vkCmdCopyImageToBuffer(VkCommandBuffer,VkImage image,VkImageLayout,VkBuffer,unsigned,const VkBufferImageCopy*){assert(image);++downloads;}
bool run(bool depth_only_flow,bool g_driver_optimization_enabled){
 const bool has_color_target=!depth_only_flow,defer_colors=depth_only_flow,readonly_depth_borrow=false;
 const unsigned render_width=128,render_height=128,color_count=depth_only_flow?0:1;
 const unsigned color_mask=depth_only_flow?0:1,primary_slot=0;
 struct{unsigned target_format{},target_number_type{},target_channel_order{},target_tile_mode{};
  bool native_raster_domain=true;struct{std::array<Image,8>slots;}color_targets;}draw;
 struct{bool enabled{};}blend_contract;
 struct{bool active=true;}depth_attachment;
 struct{VkDevice device=H<VkDevice>(1);}presenter;
 std::array<Image,8>color_images{};auto&target=color_images[0];
 Image depth_target;depth_target.image=H<VkImage>(2);depth_target.view=H<VkImageView>(2);depth_target.format=VK_FORMAT_D32_SFLOAT;
 std::vector<Image>images;
 size_t staging_size{};
 const auto guest_image_size=[](auto w,auto h,auto,auto b){return size_t(w)*h*b;};
 const auto cleanup=[](){};const auto reject=[](const char*){return false;};
 const auto create_color_target=[&](Image&image,const auto&,bool){++allocations;
  image.image=H<VkImage>(3);image.view=H<VkImageView>(3);return true;};
'''
        self.execute(prefix + shape + create + render_pass + r'''
 VkRenderPass render_pass=H<VkRenderPass>(4);
''' + framebuffer + r'''
 assert(subpass.colorAttachmentCount==color_count);
 assert(render_pass_info.attachmentCount==(depth_only_flow?1u:2u));
 assert(framebuffer_info.attachmentCount==render_pass_info.attachmentCount);
 assert(depth_ref.attachment==(depth_only_flow?0u:1u));
 if(depth_only_flow)assert(!target.image&&!target.linear_size&&!target.guest_size&&!staging_size);
 else assert(target.image&&target.linear_size==65536&&staging_size==65536);
 VkCommandBuffer command_buffer=H<VkCommandBuffer>(5);
 struct{VkBuffer buffer=H<VkBuffer>(6);}staging;
 std::array<Pin,8>queued_color_copy_sources{},protected_color_copy_sources{},color_copy_sources{};
 const auto has_color_copy_source=[](unsigned){return false;};
''' + upload_begin + upload_legacy + upload_copy + upload_finish + output_copy + r'''
 return true;
}
int main(){for(bool driver:{false,true})for(bool depth:{false,true}){
 allocations=uploads=downloads=barriers=0;assert(run(depth,driver));
 assert(allocations==unsigned(!depth)&&uploads==unsigned(!depth)&&downloads==unsigned(!depth));
 assert(depth?!barriers:barriers>0);
}}
''')

    def depth_publication_fixture(self):
        cpp = dormant.epoch.ResidentAttachmentFlow().epoch_fixture()


        self.assertEqual(cpp.count('requests.size()==11&&tickets.size()==11'), 1)
        return cpp.replace('requests.size()==11&&tickets.size()==11',
                           'requests.size()==3&&tickets.size()==3', 1) + r'''
void depth_only_source(Presenter&p,Gen5PrivateOutputMappings&maps){initialize_epoch(p,maps);
 // Explicit fixture input: no color allocations/receipts ever existed for this
 // pass. The original native depth creation receipt remains untouched.
 g_pending_colors.mask=0;g_pending_colors.slots={};g_pending_color_producers={};
}
'''

    def test_actual_depth_only_queue_on_nonfork_release_and_actual_native_retirement(self):
        self.execute(self.depth_publication_fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;depth_only_source(p,maps);
 enqueue(p,200);enqueue(p,201);
 assert(TryQueueGen5PendingOutputs(p,read,write,&maps)==Gen5DeferOutputResult::Protected);
 assert(commits==1&&native_submits==1&&preparations==2&&!downloads&&inflight);
 assert(p.queued_output_stats.groups==1&&!p.queued_output_stats.colors&&p.queued_output_stats.depth_groups==1);
 assert(!g_pending_colors.active&&!g_pending_colors.depth_image.image&&!fork_creates);
 assert(RetireQueuedGen5BeforeBoundary(p)&&!inflight&&!owners);
 cleanup_epoch(p);
}
''')

    def test_actual_depth_only_zero_gate_refusal_preserves_pending_and_unexecuted_suffix(self):
        self.execute(self.depth_publication_fixture() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;depth_only_source(p,maps);
 gate_result=Gen5DeferOutputResult::Fallback;enqueue(p,200);enqueue(p,201);
 const auto original=g_pending_colors.depth_image.image;
 assert(TryQueueGen5PendingOutputs(p,read,write,&maps)==Gen5DeferOutputResult::Fallback);
 assert(commits==1&&!native_submits&&!downloads&&g_pending_colors.active&&g_pending_colors.depth_image.image==original);
 assert(p.deferred_draws.size()==2&&!p.queued_draw_count);
 assert(DrainGen5DeferredDraws(p)==VK_SUCCESS);cleanup_epoch(p);
}
''')


if __name__ == '__main__':
    unittest.main()

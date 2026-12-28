"""Execute opt-in captures without a device; no rendering/synchronization changes."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class RenderCapture(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_same_shader_later_fade_is_not_deduplicated_with_intro_ui(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_render_capture.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <array>
using namespace Lsx4::Ps5Desktop;
int main() {
 std::filesystem::create_directory("shapes");
 std::ofstream("shapes/diag-ps5-render-capture").put('1');
 Gen5RenderCapture capture("shapes",3);
 std::array<Gen5RenderCapture::ImageShape,5> images{{{32,32,37},{1,1,37},{1,1,37},{1,1,37},{1,1,37}}};
 const auto intro=Gen5RenderCapture::DrawKey(0x601526100,0x601526900,1920,1080,44,54,true,images);
 assert(capture.Begin(intro)==1 && capture.Begin(intro)==0);
 images[0]={4,4,37};
 const auto fade=Gen5RenderCapture::DrawKey(0x601526100,0x601526900,1920,1080,44,6,true,images);
 assert(intro!=fade && capture.Begin(fade)==2 && capture.Begin(fade)==0);
 images[4]={999,999,99}; // Bound the signature to the four observed slots.
 assert(fade==Gen5RenderCapture::DrawKey(0x601526100,0x601526900,1920,1080,44,6,true,images));
 for(auto& image:images)image={UINT32_MAX,UINT32_MAX,UINT32_MAX};
 assert(Gen5RenderCapture::DrawKey(UINT64_MAX,UINT64_MAX,UINT32_MAX,UINT32_MAX,
     UINT32_MAX,UINT32_MAX,true,images).size()<=512);
}
''')

    def test_repeated_capture_requires_exact_optin_and_stays_bounded(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_render_capture.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main() {
 std::filesystem::create_directory("repeat");
 std::ofstream("repeat/diag-ps5-render-capture-repeat") << "a\r\nb\n";
 Gen5RenderCapture disabled("repeat",1);assert(disabled.Begin("a")==0);
 std::ofstream("repeat/diag-ps5-render-capture").put('1');
 Gen5RenderCapture active("repeat",2);
 assert(active.Begin("a-extra")==1 && active.Begin("a-extra")==0);
 unsigned captures=1;
 for(unsigned i=1;i<=100;++i) {
   const auto id=active.Begin("a");
   const bool expected=i==1||i==2||i==4||i==8||i==16||i==32;
   assert(bool(id)==expected);
   if(expected) assert(id==++captures);
 }
 for(unsigned i=1;i<=32;++i) {
   const auto id=active.Begin("b");
   if(id) assert(id==++captures);
 }
 assert(captures==13);
 for(unsigned i=0;i<51;++i) assert(active.Begin("unique"+std::to_string(i))==++captures);
 assert(active.Begin("excess")==0 && active.Begin("a")==0);
 assert(std::filesystem::file_size("repeat/ps5-render-captures/2/events.log")<8192);
}
''')

    def test_disabled_owned_bounded_sampling(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_render_capture.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <iterator>
using namespace Lsx4::Ps5Desktop;
int main() {
 std::filesystem::create_directory("capture");
 Gen5RenderCapture disabled("capture",12);
 assert(disabled.Begin("x")==0);
 assert(!std::filesystem::exists("capture/ps5-render-captures"));
 std::ofstream("capture/diag-ps5-render-capture").put('1');
 Gen5RenderCapture active("capture",12);
 assert(active.Begin("x")==1 && active.Begin("x")==0);
 std::vector<uint8_t> bytes(320*180*4);
 for(size_t i=0;i<bytes.size();++i)bytes[i]=uint8_t(i%251);
 const auto before=bytes;
 assert(!active.Image(1,"zero",bytes,0,180,4,37));
 assert(!active.Image(1,"short",bytes,321,180,4,37));
 assert(!active.Image(1,"overflow",bytes,UINT32_MAX,UINT32_MAX,16,37));
 assert(!active.Image(1,"format",bytes,320,180,17,37));
 assert(!active.Buffer(1,"../escape",bytes));
 assert(active.Image(1,"sample",bytes,320,180,4,37));
 assert(!active.Image(1,"sample",bytes,320,180,4,37));
 assert(active.Buffer(1,"head",bytes));
 const std::vector<uint32_t> module{0x07230203u,0x10300u,0,1,0};
 assert(active.Shader(1,"vertex-spirv",module));
 assert(!active.Shader(1,"vertex-spirv",module));
 assert(!active.Shader(1,"invalid-spirv",std::vector<uint32_t>(5,0)));
 assert(!active.Shader(1,"short-spirv",std::span(module).first(4)));
 auto oversized=module;oversized.resize(262145u);
 assert(!active.Shader(1,"large-spirv",oversized));
 assert(std::filesystem::file_size("capture/ps5-render-captures/12/1-vertex-spirv.bin")==20);
 assert(std::filesystem::file_size("capture/ps5-render-captures/12/1-head.bin")==128);
 std::ifstream in("capture/ps5-render-captures/12/1-sample.bin",std::ios::binary);
 const std::vector<uint8_t> sampled(std::istreambuf_iterator<char>(in),{});
 assert(sampled.size()==160*90*4 && bytes==before);
 for(unsigned y=0;y<90;++y)for(unsigned x=0;x<160;++x)for(unsigned c=0;c<4;++c)
  assert(sampled[(y*160+x)*4+c]==bytes[((y*2)*320+x*2)*4+c]);
 Gen5RenderCapture collision("capture",12);assert(collision.Begin("overwrite")==0);
 for(unsigned i=2;i<=64;++i)assert(active.Begin(std::to_string(i))==i);
 assert(active.Begin("excess")==0);
 assert(!active.Buffer(1,"stale",bytes));
}
''')

    def test_output_capture_is_after_retirement_and_disabled_by_default(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('draw.native_raster_domain && presenter.render_capture', body)
        self.assertLess(body.index('SubmitCommandBuffersAndRetire('),body.index('"target-after"'))
        self.assertLess(body.index('return fail("gen5 graphics submit/retire"'),body.index('"target-after"'))
        self.assertIn('std::shared_ptr<Gen5RenderCapture> render_capture;',source)
        self.assertIn('"diag-ps5-render-capture", error)',source)
        self.assertIn('capture.Shader(render_capture_id, "vertex-spirv", effective_vertex_spirv)',body)
        self.assertIn('capture.Shader(render_capture_id, "pixel-spirv", effective_pixel_spirv)',body)
        self.assertIn('std::min<std::size_t>(images.size(), 8u)',body)

    def test_scanout_observes_existing_input_without_guest_reads(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(source,'bool PresentVulkanFrame(')
        self.assertIn('g_presenter.render_capture && frame_number <= 8u',body)
        self.assertLess(body.index('const std::lock_guard lock{g_mutex}'),body.index('"scanout frame="'))
        self.assertIn('{rgba, byte_count}, width, height, 4u, VK_FORMAT_R8G8B8A8_UNORM',body)
        capture=body[body.index('if (g_presenter.render_capture'):body.index('if (!SubmitFrame(')]
        self.assertNotIn('ReadGuest',capture)
        self.assertNotIn('vkCmd',capture)

if __name__=='__main__': unittest.main()

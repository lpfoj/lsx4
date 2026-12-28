"""Execute exact disjoint scissor coverage and fail-closed write eligibility."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]

class RasterStripes(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_coverage_and_side_effect_rejection(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_raster_stripes.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <array>
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
struct Binding { bool written{},atomic{}; };
struct Program { std::array<Binding,1> buffers{},images{},addresses{}; };
int main() {
 Gen5RasterStripe whole{37,19,3840,2160};
 uint32_t covered{};
 for(unsigned i=0;i<17;++i) {
  auto r=Gen5RasterStripeAt(whole,128,i);
  assert(r.x==whole.x&&r.width==whole.width&&r.y==whole.y+covered);
  assert(r.height>0&&r.height<=128);covered+=r.height;
 }
 assert(covered==2160&&!Gen5RasterStripeAt(whole,128,17).height);
 assert(!Gen5RasterStripeAt(whole,0,0).height);
 assert(!Gen5RasterStripeAt({0,UINT32_MAX,1,9},4,1).height);
 Program p;assert(Gen5StripeResourcesReadOnly(p));
 p.buffers[0].written=true;assert(!Gen5StripeResourcesReadOnly(p));p={};
 p.images[0].atomic=true;assert(!Gen5StripeResourcesReadOnly(p));p={};
 p.addresses[0].written=true;assert(!Gen5StripeResourcesReadOnly(p));
 const std::array<uint32_t,6> valid{0x07230203,0x10300,0,20,0,1u<<16};
 assert(Gen5StripeShaderSafe(valid));
 auto bad=valid;bad[5]=0;assert(!Gen5StripeShaderSafe(bad));
 for(auto op:{99u,224u,225u,227u,242u,318u,319u,5056u,5364u,5365u,5614u,5615u,6035u}) {
  bad=valid;bad[5]=(1u<<16)|op;assert(!Gen5StripeShaderSafe(bad));
 }
 std::array<uint32_t,9> variable{0x07230203,0x10300,0,20,0,(4u<<16)|59u,1,2,4};
 assert(!Gen5StripeShaderSafe(variable));variable[8]=7;assert(Gen5StripeShaderSafe(variable));
}
''')
    def test_optin_native_only_and_complete_retirement(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('draw.native_raster_domain && presenter.raster_stripe_diagnostic',body)
        self.assertIn('Gen5StripeResourcesReadOnly(vertex_program)',body)
        self.assertIn('Gen5StripeResourcesReadOnly(pixel_program)',body)
        self.assertIn('Gen5StripeShaderSafe(effective_vertex_spirv)',body)
        self.assertIn('Gen5StripeShaderSafe(effective_pixel_spirv)',body)
        self.assertLess(body.index('Gen5RasterStripeAt('),body.index('vkCmdEndRenderPass(command_buffer)'))
        self.assertLess(body.index('vkCmdEndRenderPass(command_buffer)'),body.index('SubmitCommandBuffersAndRetire('))

if __name__=='__main__':unittest.main()

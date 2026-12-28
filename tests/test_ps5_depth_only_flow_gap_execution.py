"""Regression for the reproduced depth-only admission/lifetime gap.

The earlier dormant fixture explicitly supplies defer_depth=true. Here the
UNCHANGED production admission policy is executed BEFORE the original lifetime
adapter. This tests depth-only admission instead of assuming it away. Native
submission/physical validation use the original fixture's documented seams.
"""
import unittest
from tests import test_ps5_dormant_depth_epoch_execution as dormant


class DepthOnlyFlowGap(unittest.TestCase):
    execute = dormant.DormantDepthEpoch.execute

    def policy(self):
        text = dormant.epoch.whole.cohort.SOURCE.read_text()
        begin = text.index('    const bool depth_only_flow =', text.index('bool ExecuteVulkanGen5Graphics('))
        end = text.index('    const auto defer_signature =', begin)

        actual = text[begin:end].replace('#if defined(LSX4_PS5_DESKTOP_PATH)', '').replace('#endif', '')
        self.assertIn('has_color_target', actual)

        return r'''
#include "''' + (dormant.epoch.whole.BASE / 'agc_color_metadata.h').as_posix() + r'''"
using Lsx4::Ps5Desktop::AgcColorMode;
struct AdmissionPresenter { bool render_capture{},raster_stripe_diagnostic{},retained_colors_diagnostic{},depth_upload_diagnostic{},resident_attachment_flow=true;
 struct {bool enabled{};bool Selects(unsigned,unsigned)const{return enabled;}}gpu_validation_scope; };
bool production_depth_policy(bool has_color_target, bool disabled=false,bool selected=true,unsigned refusal=0) {
 AdmissionPresenter presenter;
 presenter.resident_attachment_flow=selected;
 presenter.render_capture=refusal==1;presenter.depth_upload_diagnostic=refusal==2;
 presenter.raster_stripe_diagnostic=refusal==3;presenter.retained_colors_diagnostic=refusal==4;
 presenter.gpu_validation_scope.enabled=refusal==5;
 struct {bool native_raster_domain=true;unsigned vertex_shader_address{},pixel_shader_address{};}draw;
 struct {bool active=true;}depth_attachment;
 struct {bool dual_source{};}blend_contract;
 const auto color_mode=disabled?AgcColorMode::Disabled:AgcColorMode::Normal;
 const bool native_colors=has_color_target,defer_depth_ok=refusal!=6;
 unsigned color_count=1,color_mask=1;
 const auto DeferredGen5ColorsEnabled=[](){return true;}; // Explicit config seam.
''' + actual + r'''
 if(depth_only_flow)assert(color_count==0&&color_mask==0);
 else assert(color_count==1&&color_mask==1);
 return defer_depth;
}
'''

    def test_actual_admission_depth_only_zero_colors_with_selector_and_original_refusals(self):
        self.execute('#include <cassert>\n' + self.policy() + r'''
int main(){
 assert(production_depth_policy(true));
 assert(production_depth_policy(false));
 assert(production_depth_policy(false,true));
 assert(!production_depth_policy(false,false,false));
 assert(production_depth_policy(true,false,false)); // Original color path.
 for(unsigned refusal=1;refusal<=6;++refusal)assert(!production_depth_policy(false,false,true,refusal));
}
''')

    def test_actual_policy_then_adapter_keeps_same_clean_depth_for_depth_only_next_draw(self):
        cpp = dormant.DormantDepthEpoch().fixture()
        old = 'void* context){\n const unsigned render_width=128,render_height=128;const bool defer_colors=true;\n const bool defer_depth=depth_attachment.active;'
        new = 'void* context,bool production_admission=true){\n const unsigned render_width=128,render_height=128;const bool defer_colors=production_admission;\n const bool defer_depth=production_admission&&depth_attachment.active;'
        self.assertEqual(cpp.count(old), 1)
        cpp = cpp.replace(old, new, 1)
        self.execute(cpp + self.policy() + r'''
int main(){auto&p=g_presenter;Gen5PrivateOutputMappings maps;publish_epoch(p,maps);
 const auto next=next_depth(g_pending_colors);
 // SAME private backing, geometry, live physical versions, no CPU write/remap.
 assert(epoch_valid&&g_pending_colors.depth_image.image&&!fresh_depths&&inflight);
 assert(begin_next(p,next,&maps,production_depth_policy(false)));
 assert(g_pending_colors.active&&g_pending_colors.depth&&!Gen5DormantDepthEpochOwned());
 assert(!fresh_depths&&inflight&&!downloads);
 cleanup_epoch(p);
}
''')


if __name__ == '__main__':
    unittest.main()

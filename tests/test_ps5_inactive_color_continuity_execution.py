from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]

class InactiveColorContinuity(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_only_existing_full_identity_owner_can_keep_an_inactive_attachment(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "' +
            (ROOT/'src/executor/ps5_desktop/gen5_inactive_color_continuity.h').as_posix() + '"\n' + r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
struct Creation { struct Image { unsigned format{7}; } image; uint64_t generation{4}; bool admitted{true}; };
struct Color { uint64_t address{0x100000},image{1},memory{2},view{3};
 unsigned tile{0},element_bytes{4}; size_t guest_size{16384},linear_size{16384}; Creation sampled_creation; };
struct Pending { bool active{true},stale{},depth{true},readonly_depth_input{}; unsigned device{8},width{64},height{64},mask{1};
 Color depth_image,slots[1]; uint64_t htile_address{}; unsigned depth_aspect{2};
 std::array<uint64_t,2> depth_addresses{0x200000,0}; std::array<unsigned,2> depth_tiles{},depth_bytes{4,0};
 std::array<size_t,2> depth_guest_sizes{16384,0},depth_linear_sizes{16384,0}; };
struct Draw { bool native_raster_domain{true}; AgcColorMetadata color_metadata; AgcColorTargets color_targets;
 uint64_t target_address{0x100000}; unsigned target_width{64},target_height{64},target_slot{},target_tile_mode{},
 target_format{12},target_number_type{7},target_channel_order{},blend_control{},color_write_mask{15}; };
int main(){
 Draw d;d.color_metadata.mode=AgcColorMode::Normal;d.color_targets.present=d.color_targets.valid=true;
 d.color_targets.enabled=d.color_targets.count=1;
 d.color_targets.slots[0]={0x100000,64,64,0,12,7,0,0,15,{}};
 d.color_targets.slots[0].metadata.mode=AgcColorMode::Normal;
 Pending p; AgcDepthAttachment depth;depth.active=true;depth.width=depth.height=64;
 depth.depth_address=0x200000;depth.depth_format=3;
 struct Format {unsigned element_bytes{4},vulkan{7};};
 auto format=[](auto,auto,auto){return Format{};};
 auto storage=[](auto w,auto h,auto,auto bytes){return size_t(w)*h*bytes;};
 auto keep=[&](const auto& draw,const auto& pending){return CanKeepGen5InactiveColor(draw,pending,depth,8u,4u,format,storage);};
 assert(keep(d,p));
 // Admission never changes the draw or claims color writes/content freshness.
 assert(d.color_write_mask==15&&d.target_width==64&&p.slots[0].image==1);
 for(unsigned i=0;i<15;++i){auto q=p;
  switch(i){case 0:q.stale=true;break;case 1:q.active=false;break;case 2:q.depth=false;break;
  case 3:q.readonly_depth_input=true;break;case 4:q.device++;break;case 5:q.mask=0;break;
  case 6:q.width++;break;case 7:q.slots[0].address++;break;case 8:q.slots[0].tile++;break;
  case 9:q.slots[0].element_bytes++;break;case 10:q.slots[0].guest_size--;break;
  case 11:q.slots[0].sampled_creation.generation++;break;case 12:q.slots[0].sampled_creation.admitted=false;break;
  case 13:q.slots[0].sampled_creation.image.format++;break;case 14:q.depth_addresses[0]++;break;}
  assert(!keep(d,q));
 }
 for(unsigned i=0;i<11;++i){auto q=d;
  switch(i){case 0:q.native_raster_domain=false;break;case 1:q.target_width*=2;break;
  case 2:q.color_targets.valid=false;break;case 3:q.color_targets.enabled=3;break;case 4:q.target_slot=1;break;
  case 5:q.color_metadata.mode=AgcColorMode::Metadata;break;case 6:q.color_metadata.dcc=true;break;
  case 7:q.color_targets.slots[0].metadata.cmask=true;break;case 8:q.color_targets.slots[0].mask=7;break;
  case 9:q.target_address++;break;case 10:q.color_targets.slots[0].format++;break;}
  assert(!keep(q,p));
 }
}
''')

    def test_adapter_retains_one_lock_and_zeroes_both_write_masks_only_on_success(self):
        body = support.block((ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(),
                             'bool ExecuteVulkanGen5Graphics(')
        selection = body[body.index('static const bool inactive_color_trial'):body.index('NoteGen5DrawRun')]
        for required in ('diag-ps5-reference-combat-flow-scoped', 'diag-ps5-inactive-color-continuity-scoped',
                         'PPSA28997', 'pixel_program.mrt_output_mask == 0u',
                         'pixel_program.images.empty()', 'pixel_program.addresses.empty()',
                         'CanKeepGen5InactiveColor(', 'draw_lock.lock()', 'draw_lock.unlock()',
                         'draw.color_write_mask = 0u', 'draw.color_targets.slots[0].mask = 0u',
                         'if (!keep_inactive_color)'):
            self.assertIn(required, selection)
        self.assertIn('if (!draw_lock.owns_lock()) draw_lock.lock();', body)
        for reason in ('color-target-primary-mismatch', 'color-metadata-address-alias',
                       'color-metadata-depth-alias', 'depth-raster-extent'):
            self.assertIn(reason, body)

if __name__ == '__main__':
    unittest.main()

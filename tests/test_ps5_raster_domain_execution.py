"""Execute production raster-domain and metadata admission, with real Astro CX."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
HEADER=(ROOT/'src/executor/ps5_desktop/agc_raster_domain.h').as_posix()

class RasterDomain(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_exact_extent_and_scissor_atomicity(self):
        self.execute('#include "'+HEADER+'"\n'+r'''
#include <cassert>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::unordered_map<uint32_t,uint32_t> cx{{0xc,0},{0xd,0x04380780},
  {0x80,0},{0x81,0x80000000},{0x82,0x40004000},
  {0x90,0x80000000},{0x91,0x40004000},{0x292,0},
  {0x200,0},{0x10,0},{0x11,0},{0,0}};
 auto read=[&](uint32_t r){return cx.contains(r)?cx.at(r):0u;};
 auto has=[&](uint32_t r){return cx.contains(r);};
 auto domain=ReadAgcRasterDomain(read,has);
 uint32_t w=55,h=66; assert(ResolveAgcScreenExtent(domain,w,h)&&w==1920&&h==1080);
 AgcScissor sc{11,22,33,44}; assert(ResolveAgcScissor(domain,960,540,sc));
 assert(sc.x==0&&sc.y==0&&sc.width==960&&sc.height==540);
 cx[0x292]=2;cx[0x94]=(100u<<16)|200u;cx[0x95]=(500u<<16)|900u;
 domain=ReadAgcRasterDomain(read,has); assert(ResolveAgcScissor(domain,1920,1080,sc));
 assert(sc.x==200&&sc.y==100&&sc.width==700&&sc.height==400);
 cx[0x90]=0x80000000|(300u<<16)|400u;
 cx[0x91]=(600u<<16)|1000u;
 domain=ReadAgcRasterDomain(read,has);assert(ResolveAgcScissor(domain,1920,1080,sc));
 assert(sc.x==400&&sc.y==300&&sc.width==500&&sc.height==200);
 auto previous=sc;domain.scissors[7]=1;
 assert(!ResolveAgcScissor(domain,1920,1080,sc)&&sc.x==previous.x&&sc.width==previous.width);
 domain=ReadAgcRasterDomain(read,has);domain.scissors[4]|=0x8000;
 assert(!ResolveAgcScissor(domain,1920,1080,sc));
 domain=ReadAgcRasterDomain(read,has);domain.window_offset=1;
 assert(!ResolveAgcScissor(domain,1920,1080,sc));
 cx.erase(0x95);domain=ReadAgcRasterDomain(read,has);assert(!domain.complete);
 w=55;h=66;assert(!ResolveAgcScreenExtent(domain,w,h)&&w==55&&h==66);
 cx[0x292]=0;domain=ReadAgcRasterDomain(read,has);assert(domain.complete);
 domain.screen_br=0x40004000;assert(!ResolveAgcScreenExtent(domain,w,h));
 // Empty intersection is real clipping, not an inverted guest rectangle.
 domain=ReadAgcRasterDomain(read,has);domain.scissors[4]=0x80000000|(600u<<16)|1000u;
 domain.scissors[5]=(800u<<16)|1200u;assert(ResolveAgcScissor(domain,960,540,sc));
 assert(sc.width==0&&sc.height==0);
 // Frozen depth-only Astro CX must not be admitted as a depthless success.
 cx[0x10]=0xa0000183;cx[0x11]=0x20000181;cx[0x200]=0x007007b6;
 domain=ReadAgcRasterDomain(read,has);assert(domain.depth_stencil_active);
 assert(!ResolveAgcScreenExtent(domain,w,h));
}
''')
    def test_metadata_noop_never_drops_real_effects(self):
        self.execute('#include "'+HEADER+'"\n'+r'''
#include <cassert>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::unordered_map<uint32_t,uint32_t> cx{{0,0x60},{0x200,0},{0x202,0xcc0000},
  {0x203,0},{0x1c4,0},{0x1c5,0},{0x2dc,0xaa00},{0x8e,0},{0x8f,0}};
 auto read=[&](uint32_t r){return cx.at(r);};auto has=[&](uint32_t r){return cx.contains(r);};
 assert(IsAgcDepthMetadataBlit(read,has));
 for(auto r:{0u,0x200u,0x202u,0x203u,0x1c4u,0x1c5u,0x2dcu,0x8eu,0x8fu}){
  auto v=cx.at(r);cx.erase(r);assert(!IsAgcDepthMetadataBlit(read,has));cx[r]=v;
 }
 for(auto bit:{1u,2u,4u,8u,0x1000u}){cx[0]=0x60|bit;assert(!IsAgcDepthMetadataBlit(read,has));}
 cx[0]=0x60;
 for(auto bit:{1u,2u,4u,8u}){cx[0x200]=bit;assert(!IsAgcDepthMetadataBlit(read,has));}cx[0x200]=0;
 for(auto bit:{1u,2u,4u,0x40u,0x100u,0x400u}){cx[0x203]=bit;assert(!IsAgcDepthMetadataBlit(read,has));}cx[0x203]=0;
 cx[0x202]=0xcc0010;cx[0x8e]=0xf;cx[0x8f]=0xf;assert(!IsAgcDepthMetadataBlit(read,has));
 cx[0x202]=0xcc0000;assert(IsAgcDepthMetadataBlit(read,has));
 cx[0x1c5]=4;assert(!IsAgcDepthMetadataBlit(read,has));cx[0x1c5]=0;
 cx[0x2dc]|=1;assert(!IsAgcDepthMetadataBlit(read,has));
}
''')
    def test_real_consumer_optin_and_legacy_domain(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        self.assertIn('native_queue && Lsx4::Ps5Desktop::IsAgcDepthMetadataBlit(',source)
        self.assertIn('.native_raster_domain = native_queue',source)
        presenter=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(encoding='utf-8')
        self.assertIn('draw.native_raster_domain && !has_color_target &&',presenter)
        self.assertIn('depth-stencil-attachment-required',presenter)
        self.assertIn('ResolveAgcScissor(draw.raster_domain',presenter)
        self.assertIn('guest_scissor.width,guest_scissor.height',presenter)

    def test_real_presenter_depth_only_extent_and_all_scissors(self):
        presenter=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(encoding='utf-8')
        start=presenter.index('    const auto has_color_target =')
        end=presenter.index('    if (vertex_spirv.empty()',start)
        consumer=presenter[start:end]
        self.execute('#include "'+HEADER+'"\n'+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
enum class AgcColorMode {Disabled,Normal};
struct Image {uint32_t width,height;};
struct Pixel {std::vector<Image> images;};
struct Depth {bool active;uint32_t width,height;};
struct Draw {uint64_t target_address{};uint32_t target_width{},target_height{};
 bool native_raster_domain=true;AgcRasterDomain raster_domain;};
int main(){
 Draw draw; auto& d=draw.raster_domain;
 d.complete=true;d.depth_stencil_active=true;d.screen_br=0x40004000;
 d.viewport_scissor=true;
 d.scissors={0,0x40004000,0x80000000,0x40004000,0,0x04380780,0,0x04380780};
 Depth depth_attachment{true,1920,1080};
 Pixel pixel_program;auto color_mode=AgcColorMode::Disabled;
 uint32_t w=0,h=0;AgcScissor result{};
 const char* reason=nullptr;
 auto run=[&](){auto storage_output=pixel_program.images.end();
  auto reject=[&](const char* why){reason=why;return false;};
''' + consumer + r'''
  w=render_width;h=render_height;result=guest_scissor;return true;
 };
 assert(run()&&w==1920&&h==1080&&result.width==1920&&result.height==1080);
 // The valid depth plane does not bypass incomplete, offset or invalid scissor state.
 d.complete=false;assert(!run());d.complete=true;
 d.window_offset=1;assert(!run());d.window_offset=0;
 d.scissors[6]=(100u<<16)|200u;d.scissors[7]=(500u<<16)|900u;
 assert(run()&&result.x==200&&result.y==100&&result.width==700&&result.height==400);
 d.scissors[7]=1;assert(!run());d.scissors[7]=0x04380780;
 depth_attachment.width=16384;assert(!run());depth_attachment.width=1920;
 depth_attachment.active=false;assert(!run()); // no fabricated attachment
 depth_attachment.active=true;
 color_mode=AgcColorMode::Normal;draw.target_address=0x100000;draw.target_width=960;draw.target_height=540;
 assert(!run()); // genuine color/depth extent mismatch is still rejected
 draw.target_width=1920;draw.target_height=1080;assert(run());
}
''')

if __name__=='__main__':unittest.main()

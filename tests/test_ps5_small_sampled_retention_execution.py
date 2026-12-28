from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as extract
from tests import test_ps5_vulkan_driver_dispatch_execution as vulkan
from tests.test_ps5_shared_sampled_cache_execution import PREAMBLE

ROOT=Path(__file__).resolve().parents[1]

class SmallSampled(unittest.TestCase):
    execute=vulkan.Ps5DriverDispatchTests.execute

    def test_current_admission_and_real_cache_fresh_complete_bytes_and_pin_lifetime(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        cpp='#define LSX4_PS5_DESKTOP_PATH 1\n#include <algorithm>\n#include "'+(ROOT/'externals/vulkan-headers/include/vulkan/vulkan.h').as_posix()+'"\n'
        cpp+='#include "'+(ROOT/'src/executor/ps5_desktop/gen5_graphics_sampled_residency.h').as_posix()+'"\n'
        cpp+='#include "'+(ROOT/'src/executor/ps5_desktop/gen5_sampled_source_window.h').as_posix()+'"\n'
        cpp+=PREAMBLE
        for name in ('bool Gen5CpuLinearUploadCandidate(','bool Gen5SharedSampledCreationCandidate('):
            cpp+='\ntemplate<class Binding,class Image>\n'+extract.block(text,name)
        cpp+=r'''
struct Binding{uint64_t guest_address=0x10000;unsigned type=9,width=16,height=16,depth=1,tile_mode=27;
 bool read=true,written{},atomic{};};
struct Image{unsigned aspect_mask=VK_IMAGE_ASPECT_COLOR_BIT,element_width=16,element_height=16,element_bytes=4;
 VkFormat format=VK_FORMAT_R8G8B8A8_UNORM;bool pending_adopted{};size_t linear_size=1024,guest_size=4096;
 AgcSampledMipZero sampled_mip_zero{};};
int main(){
 Binding b;Image n;
 auto admitted=[&](bool option,bool alias=false,bool capture=false){
  const bool shared=Gen5SharedSampledCreationCandidate(true,b,n,alias,capture);
  return Gen5CpuLinearUploadCandidate(true,b,n,alias,capture,option&&shared)&&
    Gen5CanRetainGraphicsSampled(true,b,alias,capture,n.guest_size,n.linear_size,0,option&&shared);
 };
 assert(!admitted(false)&&admitted(true));
 assert(!admitted(true,true)&&!admitted(true,false,true));
 for(unsigned mode=0;mode<10;++mode){auto save=b;auto image=n;
  if(mode==0)b.written=true;if(mode==1)b.atomic=true;if(mode==2)b.read=false;
  if(mode==3)b.guest_address=0;if(mode==4)b.type=11;if(mode==5)b.depth=2;
  if(mode==6)n.pending_adopted=true;if(mode==7)n.aspect_mask=VK_IMAGE_ASPECT_DEPTH_BIT;
  if(mode==8)n.linear_size=0;if(mode==9)n.element_width=8;
  assert(!admitted(true));b=save;n=image;
 }
 n.linear_size=4096;assert(admitted(false));n.linear_size=1024;
 // Real cache, not a simulated content decision. The 4KiB source includes
 // padding outside the 1KiB linear image; every changed byte must miss.
 Cache cache;Key key{};std::vector<uint8_t>bytes(n.guest_size,0x51);
 auto owner=adopt(cache,1,key,bytes,4096);assert(owner);
 auto a=cache.FindReady(key,bytes,11),d=cache.FindReady(key,bytes,11);
 assert(a==owner&&d==owner);
 for(size_t i=0;i<bytes.size();++i){bytes[i]^=1;assert(!cache.FindReady(key,bytes,11));bytes[i]^=1;}
 assert(!cache.FindReady(key,bytes,12));assert(!cache.FindReady(key,std::span(bytes).first(1024),11));
 bool fresh_read_allowed=false;unsigned checked{};
 assert(!cache.FindReadyCompared(key,bytes.size(),11,[&](auto expected,auto&){++checked;return fresh_read_allowed&&std::equal(expected.begin(),expected.end(),bytes.begin());}));
 assert(checked==1);
 cache.ClearLookup();assert(!destroyed[1]&&cache.LiveOwners()==1);
 owner.reset();a.reset();assert(!destroyed[1]);d.reset();assert(destroyed[1]==1&&!cache.LiveBytes());
}
'''
        self.execute(cpp)

    def test_wiring_is_private_title_scoped_and_does_not_change_proof_or_retirement(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        gfx=extract.block(text,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('#if defined(LSX4_PS5_SMALL_READONLY_SAMPLED)',gfx)
        self.assertIn('const bool retain_small_sampled=presenter.reference_combat_flow;',gfx)
        self.assertIn('constexpr bool retain_small_sampled=false;',gfx)
        self.assertEqual(gfx.count('retain_small_sampled && shared_candidate'),4)
        self.assertIn('FindReadyCompared(',gfx)
        self.assertIn('FindReadyWindowCompared(',gfx)
        self.assertIn('source_snapshot.ReadAll(',gfx)
        adopt=extract.block(text,'bool AdoptGen5SharedSampledAfterRetirement(')
        self.assertIn('retired_success',adopt)
        self.assertIn('!creation_admitted',adopt)

if __name__=='__main__':unittest.main()

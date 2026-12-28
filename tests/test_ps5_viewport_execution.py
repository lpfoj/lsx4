"""Execute the real signed AGC viewport contract and mobile capability routes."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class AgcViewportExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_signed_guest_transform_limits_and_fail_closed(self):
        header = (ROOT/'src/executor/ps5_desktop/agc_viewport_contract.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <limits>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
int main() {
 std::unordered_map<uint32_t,uint32_t> cx{
  {0x10f,0x44700000},{0x110,0x44700000},{0x111,0xc4070000},
  {0x112,0x44070000},{0x113,0x3f800000},{0x114,0},
  {0x204,0x80000},{0x206,0x43f}};
 const auto read=[&](uint32_t index){return cx.contains(index)?cx.at(index):0;};
 const auto has=[&](uint32_t index){return cx.contains(index);};
 auto regs=ReadAgcViewportRegisters(read,has);
 AgcViewport v{17,18,19,20,21,22};
 assert(!ResolveAgcViewport(regs,false,{16384,16384},{-32768,32767},v));
 assert(v.x==17); // no partial publication on a rejected legacy route
 assert(ResolveAgcViewport(regs,true,{16384,16384},{-32768,32767},v));
 assert(v.x==0 && v.y==1080 && v.width==1920 && v.height==-1080);
 assert(v.min_depth==0 && v.max_depth==1);
 // Positive orientation, offset viewport and reversed depth remain exact.
 regs.scale_offset={std::bit_cast<uint32_t>(320.f),std::bit_cast<uint32_t>(400.f),
  std::bit_cast<uint32_t>(180.f),std::bit_cast<uint32_t>(220.f),
  std::bit_cast<uint32_t>(-0.75f),std::bit_cast<uint32_t>(1.f)};
 assert(ResolveAgcViewport(regs,false,{16384,16384},{-32768,32767},v));
 assert(v.x==80 && v.y==40 && v.width==640 && v.height==360);
 assert(v.min_depth==1 && v.max_depth==0.25f);
 assert(!ResolveAgcViewport(regs,true,{639,16384},{-32768,32767},v));
 assert(!ResolveAgcViewport(regs,true,{16384,16384},{0,700},v));
 regs.scale_offset[0]=std::bit_cast<uint32_t>(std::numeric_limits<float>::infinity());
 assert(!ResolveAgcViewport(regs,true,{16384,16384},{-32768,32767},v));
 regs=ReadAgcViewportRegisters(read,has); regs.transform_control&=~1u;
 assert(!ResolveAgcViewport(regs,true,{16384,16384},{-32768,32767},v));
 regs=ReadAgcViewportRegisters(read,has); regs.clip_control=0;
 assert(!ResolveAgcViewport(regs,true,{16384,16384},{-32768,32767},v));
 regs=ReadAgcViewportRegisters(read,has); regs.clip_control|=1u<<16;
 assert(!ResolveAgcViewport(regs,true,{16384,16384},{-32768,32767},v));
 cx.erase(0x112); regs=ReadAgcViewportRegisters(read,has);
 assert(!regs.complete);
 assert(!ResolveAgcViewport(regs,true,{16384,16384},{-32768,32767},v));
}
''')

    def test_actual_profile_legacy_and_current_routes(self):
        profile = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        types = (ROOT/'funnel-arm/src/common/types.h').as_posix()
        profile = profile.replace('#include "common/types.h"', '#include "'+types+'"')
        self.execute(profile+r'''
#include <cassert>
int main() {
 using namespace Vulkan;
 CapabilityProfile mali, adreno;
 mali.mobile_driver_family=MobileDriverFamily::ArmProprietary;
 adreno.mobile_driver_family=MobileDriverFamily::QualcommProprietary;
 assert(mali.negative_viewport_height==CapabilityRoute::Unavailable);
 mali.negative_viewport_height=SelectPromotedRoute(VulkanApiVersion10,
  VulkanApiVersion11,false,true,CapabilityRoute::Unavailable);
 assert(mali.negative_viewport_height==CapabilityRoute::Unavailable);
 mali.negative_viewport_height=SelectPromotedRoute(VulkanApiVersion10,
  VulkanApiVersion11,true,true,CapabilityRoute::Unavailable);
 assert(mali.negative_viewport_height==CapabilityRoute::KhrExtension);
 adreno.negative_viewport_height=SelectPromotedRoute(VulkanApiVersion11,
  VulkanApiVersion11,false,true,CapabilityRoute::Unavailable);
 assert(adreno.negative_viewport_height==CapabilityRoute::Core);
 assert(SelectPromotedRoute(VulkanApiVersion11,VulkanApiVersion11,false,false,
  CapabilityRoute::Unavailable)==CapabilityRoute::Unavailable);
 assert(adreno.dynamic_rendering==CapabilityRoute::Legacy);
 assert(mali.dynamic_rendering==CapabilityRoute::Legacy);
}
''')
        presenter = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertIn('guest_viewport.min_depth, guest_viewport.max_depth', presenter)
        self.assertIn('std::min(requested_api_version, presenter.physical_properties.apiVersion)', presenter)
        self.assertIn('return reject("viewport-transform-contract")', presenter)


if __name__ == '__main__':
    unittest.main()

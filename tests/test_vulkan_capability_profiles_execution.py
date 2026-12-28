"""Execute production capability decisions for legacy Mali and current Adreno."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class VulkanCapabilityProfiles(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_ps5_static_feedback_needs_base_layout_not_dynamic_state(self):
        profile=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        types=(ROOT/'funnel-arm/src/common/types.h').as_posix()
        profile=profile.replace('#include "common/types.h"',f'#include "{types}"')
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n'+profile+r'''
#include <cassert>
int main(){for(unsigned mask=0;mask<16;++mask)
 assert(Vulkan::StaticAttachmentFeedbackLoopAvailable(mask&1,mask&2,mask&4,mask&8)==(mask==15));
 // Base-extension static pipeline flags have no dependency on the optional dynamic-state extension.
 assert(Vulkan::StaticAttachmentFeedbackLoopAvailable(true,true,true,true));
}
''')

    def test_attachment_store_none_requires_negotiated_core_or_enabled_standalone_extension(self):
        profile=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        types=(ROOT/'funnel-arm/src/common/types.h').as_posix()
        profile=profile.replace('#include "common/types.h"',f'#include "{types}"')
        self.execute(profile+r'''
#include <cassert>
int main(){using namespace Vulkan;
 for(auto api:{VulkanApiVersion10,VulkanApiVersion11,VulkanApiVersion12}){
  assert(!AttachmentStoreNoneAvailable(api,false,false));
  assert(AttachmentStoreNoneAvailable(api,true,false));
  assert(AttachmentStoreNoneAvailable(api,false,true));
 }
 assert(AttachmentStoreNoneAvailable(VulkanApiVersion13,false,false));
 // An Adreno physical1.3 device behind our Vulkan1.1 instance is still legacy
 // without an enabled extension; legacy Mali uses exactly the same rule.
 CapabilityProfile adreno;adreno.api_version=VulkanApiVersion13;
 assert(!AttachmentStoreNoneAvailable(VulkanApiVersion11,false,false));
}
''')

    def test_legacy_mali_and_current_adreno_routes_remain_independent(self):
        renderer = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'
        profile = (renderer / 'vk_capability_profile.h').read_text(encoding='utf-8')
        types = (ROOT / 'funnel-arm/src/common/types.h').as_posix()
        profile = profile.replace('#include "common/types.h"', f'#include "{types}"')
        self.execute(profile + r'''
#include <cassert>
int main() {
    using namespace Vulkan;
    CapabilityProfile mali;
    mali.api_version = VulkanApiVersion11;
    mali.mobile_driver_family = MobileDriverFamily::ArmProprietary;
    mali.gpu_compatibility_route = ResolveGpuCompatibilityRoute(
        MobileDriverFamily::ArmProprietary, 0x13b5, 0);
    mali.driver_quirks = DriverQuirksForFamily(mali.mobile_driver_family);
    mali.dynamic_rendering = SelectPromotedRoute(mali.api_version,
        VulkanApiVersion13, false, false, CapabilityRoute::Legacy);
    mali.synchronization2 = SelectPromotedRoute(mali.api_version,
        VulkanApiVersion13, false, false, CapabilityRoute::Legacy);
    assert(mali.gpu_compatibility_route == GpuCompatibilityRoute::MaliArmProprietary);
    assert(mali.dynamic_rendering == CapabilityRoute::Legacy);
    assert(mali.synchronization2 == CapabilityRoute::Legacy);
    assert(mali.HasQuirk(CapabilityQuirk::RequireStaticDepthStencil));
    assert(mali.HasQuirk(CapabilityQuirk::DisablePs5WaveShader));

    CapabilityProfile adreno;
    adreno.api_version = VulkanApiVersion13;
    adreno.mobile_driver_family = MobileDriverFamily::QualcommProprietary;
    adreno.gpu_compatibility_route = ResolveGpuCompatibilityRoute(
        adreno.mobile_driver_family, QualcommVendorId, Adreno840DeviceId);
    adreno.driver_quirks = DriverQuirksForFamily(adreno.mobile_driver_family);
    adreno.dynamic_rendering = SelectPromotedRoute(adreno.api_version,
        VulkanApiVersion13, false, true, CapabilityRoute::Legacy);
    adreno.synchronization2 = SelectPromotedRoute(adreno.api_version,
        VulkanApiVersion13, false, true, CapabilityRoute::Legacy);
    adreno.timeline_semaphore = SelectPromotedRoute(adreno.api_version,
        VulkanApiVersion12, false, true, CapabilityRoute::Unavailable);
    adreno.buffer_device_address = SelectPromotedRoute(adreno.api_version,
        VulkanApiVersion12, false, true, CapabilityRoute::Unavailable);
    assert(adreno.gpu_compatibility_route == GpuCompatibilityRoute::Adreno840QualcommProprietary);
    assert(adreno.dynamic_rendering == CapabilityRoute::Core);
    assert(adreno.synchronization2 == CapabilityRoute::Core);
    assert(adreno.RuntimeCompatible());
    assert(!adreno.HasQuirk(CapabilityQuirk::DisablePs5WaveShader));
    // API promotion alone cannot enable an unsupported feature.
    assert(SelectPromotedRoute(adreno.api_version, VulkanApiVersion13,
        true, false, CapabilityRoute::Legacy) == CapabilityRoute::Legacy);
    assert(mali.dynamic_rendering == CapabilityRoute::Legacy);
}
''')

    def test_fragment_rate_dependency_closure_negotiated_api_not_gpu_version(self):
        profile=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        types=(ROOT/'funnel-arm/src/common/types.h').as_posix()
        profile=profile.replace('#include "common/types.h"',f'#include "{types}"')
        self.execute(profile+r'''
#include <cassert>
int main(){using namespace Vulkan;
 assert(!FragmentShadingRateDependenciesAvailable(VulkanApiVersion11,false,false,true,true));
 assert(FragmentShadingRateDependenciesAvailable(VulkanApiVersion11,false,true,false,false));
 assert(FragmentShadingRateDependenciesAvailable(VulkanApiVersion12,false,false,false,false));
 assert(!FragmentShadingRateDependenciesAvailable(VulkanApiVersion10,false,true,true,true));
 assert(!FragmentShadingRateDependenciesAvailable(VulkanApiVersion10,true,true,false,true));
 assert(!FragmentShadingRateDependenciesAvailable(VulkanApiVersion10,true,true,true,false));
 assert(FragmentShadingRateDependenciesAvailable(VulkanApiVersion10,true,true,true,true));
}
''')


if __name__ == '__main__':
    unittest.main()

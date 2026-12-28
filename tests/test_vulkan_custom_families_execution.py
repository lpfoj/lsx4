"""Actual production decisions: custom ICD identity does not confer features."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class CustomDriverFamilies(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_real_driver_ids_and_cross_family_rejection(self):
        profile = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        profile = profile.replace('#include "common/types.h"',
            '#include "'+(ROOT/'funnel-arm/src/common/types.h').as_posix()+'"')
        self.execute(profile+r'''
#include <cassert>
int main(){using namespace Vulkan;
 assert(CustomDriverFamily(18,0x5143,"Adreno (TM) 750")=="turnip");
 assert(CustomDriverFamily(18,0x5143,"Turnip Adreno 840")=="turnip");
 assert(CustomDriverFamily(20,0x13b5,"Mali-G77 MC9")=="panvk");
 assert(CustomDriverFamily(20,0x13b5,"Immortalis-G720")=="panvk");
 assert(CustomDriverFamily(3,0x1002,"Samsung Xclipse 920")=="radv");
 assert(CustomDriverFamily(3,0x144d,"RADV Xclipse 940")=="radv");
 for(auto id:{3u,18u,20u})for(auto vendor:{0x1002u,0x144du,0x5143u,0x13b5u,0x10deu,0u}){
  auto name=CustomDriverFamily(id,vendor,"Mali-G77 MC9");
  assert((name=="panvk")== (id==20&&vendor==0x13b5));
 }
 assert(CustomDriverFamily(9,0x13b5,"Mali-G77").empty());
 assert(CustomDriverFamily(20,0x13b5,"unknown").empty());
 for(auto id:{3u,20u}) {
  auto family=MobileDriverFamilyFromDriverId(id);
  assert(family!=MobileDriverFamily::Unknown);
  assert(family!=MobileDriverFamily::ArmProprietary);
  assert(ResolveMobileDriverFamily(family,0x13b5)==family);
  assert(DriverQuirksForFamily(family)==0); // No proprietary/Turnip quirks inherited.
  assert(!MobileDriverFamilyName(family).empty());
 }
 assert(MobileDriverFamilyFromDriverId(8)==MobileDriverFamily::QualcommProprietary);
 assert(MobileDriverFamilyFromDriverId(9)==MobileDriverFamily::ArmProprietary);
 assert(MobileDriverFamilyFromDriverId(18)==MobileDriverFamily::MesaTurnip);
 assert(MobileDriverFamilyFromDriverId(999)==MobileDriverFamily::Unknown);
 assert(!IsCustomDriverFamily("mesa"));
}
''')

    def test_old_loader_negotiation_preserves_identity_and_device_probe(self):
        axis = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_driver_axis.cpp').read_text()
        for gate in ('std::min(loader_api_version, VK_API_VERSION_1_3)',
                     'VK_KHR_GET_PHYSICAL_DEVICE_PROPERTIES_2_EXTENSION_NAME',
                     '"vkGetPhysicalDeviceProperties2KHR"',
                     'VK_KHR_DRIVER_PROPERTIES_EXTENSION_NAME',
                     'CustomDriverFamily(', 'if (family.empty())',
                     'if (disposable_probe)', 'state.logical_device_probe_passed = true',
                     'state.mapping_verified = true', 'state.effective = family;'):
            self.assertIn(gate, axis)
        self.assertIn('if (turnip_options)', axis)
        main = (ROOT/'android-app/app/src/main/java/app/lsx4/android/MainActivity.java').read_text()
        self.assertIn('VulkanDriverManager.hasVerifiedDriverIdentity(status)', main)
        settings = (ROOT/'android-app/app/src/main/java/app/lsx4/android/SettingsActivity.java').read_text()
        labels_start = settings.index('boolean requestMatches =')
        labels = settings[labels_start:settings.index('return labels;', labels_start)]
        self.assertIn('VulkanDriverManager.hasVerifiedDriverIdentity(status)', labels)
        self.assertIn('status.optBoolean("mappingVerified", false)', labels)
        self.assertNotIn('"turnip".equals(status.optString("effective"', labels)

    def test_ps5_exports_forward_the_same_immutable_slot_and_probe_contract(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_driver_api.cpp').read_text()
        source = source.replace('#include "video_core/renderer_vulkan/vk_driver_axis.h"', '')
        source = source.replace('#include <dlfcn.h>', '')
        self.execute(r'''
#include <cassert>
#include <string>
using PFN_vkGetInstanceProcAddr = void(*)();
constexpr int RTLD_NOW=1, RTLD_LOCAL=2;
static void SystemLoader() {}
static void* dlopen(const char* name, int flags) {
 assert(std::string(name)=="libvulkan.so" && flags==(RTLD_NOW|RTLD_LOCAL));
 return reinterpret_cast<void*>(1);
}
static void* dlsym(void* owner, const char* name) {
 assert(owner && std::string(name)=="vkGetInstanceProcAddr");
 return reinterpret_cast<void*>(&SystemLoader);
}
namespace Vulkan::DriverAxis {
 static bool custom, disposable;
 static unsigned configurations, selections;
 static std::string native, slot, report, sha;
 static int Configure(bool requested, const char* n, const char* s,
                      const char* r, const char* h) {
  ++configurations; custom=requested; native=n; slot=s; report=r; sha=h;
  return requested ? 1 : 0;
 }
 static const char* StatusJson() { return "actual-family-status"; }
 static void SelectGetInstanceProcAddr(PFN_vkGetInstanceProcAddr system, bool probe) {
  assert(system==&SystemLoader); ++selections; disposable=probe;
 }
}
''' + source + r'''
int main() {
 using namespace Vulkan::DriverAxis;
 for(const auto family:{"turnip","panvk","radv"}) {
  const std::string path=std::string("/private/slots/")+family;
  assert(executor_lsx4_ps5_runtime_set_vulkan_driver_axis_v2(
    1,"/native",path.c_str(),"/status","sha256")==1);
  assert(custom && native=="/native" && slot==path && sha=="sha256");
  assert(report=="/status" && selections==0); // Never probe a live renderer.
 }
 assert(executor_lsx4_ps5_runtime_set_vulkan_driver_axis(
   0,"/native","/status","")==0);
 assert(!custom && slot==native);
 assert(std::string(executor_lsx4_ps5_runtime_probe_vulkan_driver_axis_v2(
   1,"/native","/private/slots/panvk","/probe","sha256"))==StatusJson());
 assert(custom && slot=="/private/slots/panvk" && report=="/probe");
 assert(configurations==5 && selections==1 && disposable);
 assert(std::string(executor_lsx4_ps5_runtime_vulkan_driver_status())==StatusJson());
}
''')

if __name__ == '__main__': unittest.main()

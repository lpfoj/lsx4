"""Execute exact opt-in GPU instrumentation selection; defaults never change."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT = Path(__file__).resolve().parents[1]

class GpuValidationScope(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute
    def test_exact_bounded_parse_atomic_and_selection(self):
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/gen5_gpu_validation_scope.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <string>
using namespace Lsx4::Ps5Desktop;
int main(){
 Gen5GpuValidationScope s{0x1100,0x2200};
 assert(!Gen5GpuValidationScope{}.Selects(0,0));
 assert(ParseGen5GpuValidationScope(" 0x50074e000 50074e900\n",s));
 assert(s.Selects(0x50074e000,0x50074e900));
 assert(!s.Selects(0x50074e100,0x50074e900));
 assert(!s.Selects(0x50074e000,0x50074ea00));
 for(auto input:{"", "0 50074e900", "50074e001 50074e900", "50074e000", "50074e000 nope", "50074e000 50074e900 extra", "1000000000000 50074e900", "-50074e000 50074e900"}){
  assert(!ParseGen5GpuValidationScope(input,s));
  assert(s.Selects(0x50074e000,0x50074e900));
 }
 assert(!ParseGen5GpuValidationScope(std::string(65,' '),s));
 assert(ParseGen5GpuValidationScope("all-shaders\n",s));
 assert(s.Selects(0x1100,0x2200)&&s.Selects(0x3300,0x4400));
 assert(!s.Selects(0,0x2200)&&!s.Selects(0x1100,0));
 assert(!ParseGen5GpuValidationScope("all-shaders extra",s));
 assert(ParseGen5GpuValidationScope("1100 2200",s));
 assert(!s.all_shaders&&s.Selects(0x1100,0x2200)&&!s.Selects(0x3300,0x4400));
}
''')
    def test_instance_extensions_are_queried_and_optin_modules_only(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(source,'bool CreateDeviceAndSurface(')
        self.assertIn('vkEnumerateInstanceLayerProperties(',body)
        self.assertIn('supported(VK_EXT_VALIDATION_FEATURES_EXTENSION_NAME)',body)
        self.assertIn('supported(VK_EXT_LAYER_SETTINGS_EXTENSION_NAME)',body)
        self.assertIn('requested_api_version >= VK_API_VERSION_1_1',body)
        self.assertIn('enable_gpu_validation ? &validation_features : nullptr',body)
        graphics=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('draw.vertex_shader_address, draw.pixel_shader_address',graphics)
        self.assertIn('instrument_draw ? &instrument_features : nullptr',graphics)
        cmake=(ROOT/'CMakeLists.txt').read_text()
        target=cmake[cmake.index('add_library(lsx4_executor_ps5_android SHARED'):]
        self.assertIn('src/executor/ps5_desktop/vulkan_presenter.cpp',target)

if __name__=='__main__':unittest.main()

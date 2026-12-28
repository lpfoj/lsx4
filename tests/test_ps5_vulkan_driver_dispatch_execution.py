"""Run the real PS5 dispatch loader, including every missing-command boundary."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/vulkan_driver_dispatch.h'
PRESENTER = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class Ps5DriverDispatchTests(unittest.TestCase):
    def test_android_selection_keeps_shared_safety_checks_for_both_platforms(self):
        java = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/MainActivity.java').read_text()
        selection = execution.block(java, 'private void applyVulkanDriverAxisSelection(')
        self.assertNotIn('!ps5Runtime', selection)
        for guard in ['gamePreferences()', 'VulkanDriverManager.recoveryNotice(this)',
                      'Build.VERSION.SDK_INT >= 28',
                      'VulkanDriverManager.isLoaderBundleAvailable(this)',
                      'VulkanDriverManager.resolveSelection(this, requestedSelection)',
                      'VulkanDriverManager.recoverUnavailableSelection(',
                      'VulkanDriverManager.beginGameLaunch(this, turnipPackage)',
                      'RuntimeBridge.setVulkanDriverAxis(',
                      'RuntimeBridge.vulkanDriverStatus()',
                      'armImportedTurnipHealthConfirmation(turnipPackage.sha256)']:
            self.assertIn(guard, selection)

    def execute(self, source):
        compiler, env, msvc = execution.compiler_command()
        includes = str(ROOT / 'externals/vulkan-headers/include')
        compiler += ['/I' + includes] if msvc else ['-I', includes]
        with tempfile.TemporaryDirectory(prefix='lsx4-ps5-dispatch-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            args = [str(cpp), '/Fe:' + str(exe)] if msvc else [str(cpp), '-o', str(exe)]
            result = subprocess.run(compiler + args, env=env, cwd=directory,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_complete_transactional_dispatch_and_each_missing_entry(self):
        vulkan = (ROOT / 'externals/vulkan-headers/include/vulkan/vulkan.h').as_posix()
        header = HEADER.read_text().replace('#include <vulkan/vulkan.h>',
            '#define VK_USE_PLATFORM_ANDROID_KHR 1\n#include "' + vulkan + '"')
        self.execute(header + r'''
#include <cassert>
#include <cstring>
#include <string_view>
using namespace Lsx4::Ps5Desktop;
static const auto instance = reinterpret_cast<VkInstance>(0x10);
static const auto device = reinterpret_cast<VkDevice>(0x20);
static const char* missing = "";
static unsigned calls{};
static void VKAPI_CALL CustomCommand() {}
static void VKAPI_CALL OldCommand() {}
static PFN_vkVoidFunction VKAPI_CALL DeviceProc(VkDevice owner, const char* name) {
    assert(owner == device);
    ++calls;
    if (std::strcmp(name, missing) == 0) return nullptr;
    return &CustomCommand;
}
static PFN_vkVoidFunction VKAPI_CALL InstanceProc(VkInstance owner, const char* name) {
    ++calls;
    if (std::strcmp(name, missing) == 0) return nullptr;
    if (!owner) {
        assert(std::string_view(name) == "vkCreateInstance" ||
               std::string_view(name) == "vkEnumerateInstanceExtensionProperties" ||
               std::string_view(name) == "vkEnumerateInstanceLayerProperties");
    } else {
        assert(owner == instance);
    }
    if (std::string_view(name) == "vkGetDeviceProcAddr")
        return reinterpret_cast<PFN_vkVoidFunction>(&DeviceProc);
    return &CustomCommand;
}
static void Same(const VulkanDriverDispatch& a, const VulkanDriverDispatch& b) {
    assert(a.vkGetInstanceProcAddr == b.vkGetInstanceProcAddr);
#define SAME(name) assert(a.name == b.name);
    LSX4_PS5_VK_GLOBAL_COMMANDS(SAME)
    LSX4_PS5_VK_INSTANCE_COMMANDS(SAME)
    LSX4_PS5_VK_DEVICE_COMMANDS(SAME)
#undef SAME
}
int main() {
    VulkanDriverDispatch table{};
    assert(table.LoadGlobal(nullptr));
    assert(table.LoadInstance(instance));
    assert(table.LoadDevice(device));
    assert(!table.LoadGlobal(&InstanceProc));
    assert(table.LoadInstance(VK_NULL_HANDLE));
    assert(!table.LoadInstance(instance));
    assert(table.LoadDevice(VK_NULL_HANDLE));
    assert(!table.LoadDevice(device));
    assert(table.vkCmdDraw == reinterpret_cast<PFN_vkCmdDraw>(&CustomCommand));
    assert(table.vkDestroyDevice == reinterpret_cast<PFN_vkDestroyDevice>(&CustomCommand));
    constexpr unsigned expected_calls = 0
#define COUNT_COMMAND(name) + 1
        LSX4_PS5_VK_GLOBAL_COMMANDS(COUNT_COMMAND)
        LSX4_PS5_VK_INSTANCE_COMMANDS(COUNT_COMMAND)
        LSX4_PS5_VK_DEVICE_COMMANDS(COUNT_COMMAND)
#undef COUNT_COMMAND
        ;
    assert(calls == expected_calls);

    // Seed OLD entries. An incomplete new ICD must never partially publish or
    // fill holes using the previous/system ICD.
    VulkanDriverDispatch old = table;
#define OLD(name) old.name = reinterpret_cast<PFN_##name>(&OldCommand);
    LSX4_PS5_VK_GLOBAL_COMMANDS(OLD)
    LSX4_PS5_VK_DEVICE_COMMANDS(OLD)
#undef OLD
#define FAIL_GLOBAL(name) { auto trial = old; missing = #name; \
    assert(std::strcmp(trial.LoadGlobal(&InstanceProc), #name) == 0); Same(trial, old); }
    LSX4_PS5_VK_GLOBAL_COMMANDS(FAIL_GLOBAL)
#undef FAIL_GLOBAL
#define FAIL_INSTANCE(name) { auto trial = old; missing = #name; \
    assert(std::strcmp(trial.LoadInstance(instance), #name) == 0); Same(trial, old); }
    LSX4_PS5_VK_INSTANCE_COMMANDS(FAIL_INSTANCE)
#undef FAIL_INSTANCE
#define FAIL_DEVICE(name) { auto trial = old; missing = #name; \
    assert(std::strcmp(trial.LoadDevice(device), #name) == 0); Same(trial, old); }
    LSX4_PS5_VK_DEVICE_COMMANDS(FAIL_DEVICE)
#undef FAIL_DEVICE
    missing = "";
    assert(!old.LoadGlobal(&InstanceProc));
    assert(!old.vkCmdDraw && !old.vkGetDeviceProcAddr); // no stale per-device pointers
    assert(!old.LoadInstance(instance));
    assert(!old.LoadDevice(device));
    Same(old, table);
}
''')

    def test_every_presenter_call_routes_through_one_loader(self):
        source, header = PRESENTER.read_text(), HEADER.read_text()
        query_source = (ROOT / 'src/executor/ps5_desktop/gen5_gpu_stage_probe.h').read_text()
        calls = set(re.findall(r'\b(vk[A-Z]\w*)\s*\(', source + query_source))
        commands = set(re.findall(r'X\((vk\w+)\)', header))
        self.assertEqual(calls, commands | {'vkGetInstanceProcAddr'})
        self.assertEqual(set(re.findall(r'::(vk[A-Z]\w*)', source)), {'vkGetInstanceProcAddr'})
        creation = execution.block(source, 'bool CreateDeviceAndSurface(')
        self.assertLess(creation.index('LoadGlobal('), creation.index('vkCreateInstance('))
        self.assertLess(creation.index('LoadInstance('), creation.index('vkCreateAndroidSurfaceKHR('))
        self.assertLess(creation.index('LoadDevice('), creation.index('vkGetDeviceQueue('))
        self.assertIn('selected_loader(presenter.instance, "vkDestroyInstance")', creation)
        self.assertIn('vkGetDeviceProcAddr(presenter.device, "vkDestroyDevice")', creation)
        self.assertIn('presenter.instance = VK_NULL_HANDLE;', creation)
        self.assertIn('presenter.device = VK_NULL_HANDLE;', creation)
        self.assertIn('Vulkan::ResolveMobileDriverFamily(', creation)
        self.assertIn('Vulkan::MobileDriverFamilyFromDriverId(actual_driver.driverID)', creation)
        cache = execution.block(source, 'std::shared_ptr<AsyncPipelineState> CreateAsyncPipelineState(')
        self.assertIn('Vulkan::DriverAxis::EffectivePackageSha256()', cache)
        self.assertIn('if (!driver_package.empty())', cache)
        self.assertIn('SanitizeCacheComponent(driver_package)', cache)
        teardown = execution.block(source, 'void DestroyPresenter(')
        self.assertLess(teardown.index('StopAsyncPipelineState('), teardown.index('vkDestroyDevice('))
        cmake = (ROOT / 'CMakeLists.txt').read_text()
        ps5 = cmake.split('add_library(lsx4_executor_ps5_android SHARED', 1)[1].split('set_property(', 1)[0]
        self.assertIn('vulkan_driver_api.cpp', ps5)
        self.assertIn('renderer_vulkan/vk_driver_axis.cpp', ps5)
        exports = (ROOT / 'src/executor/ps5_desktop/vulkan_driver_api.cpp').read_text()
        self.assertNotIn('executor_lsx4_runtime_', exports)
        for name in ['set_vulkan_driver_axis', 'set_vulkan_driver_axis_v2', 'vulkan_driver_status']:
            self.assertIn('executor_lsx4_ps5_runtime_' + name, exports)


if __name__ == '__main__':
    unittest.main()

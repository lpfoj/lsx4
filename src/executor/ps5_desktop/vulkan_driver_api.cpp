// SPDX-License-Identifier: GPL-2.0-or-later


#include "video_core/renderer_vulkan/vk_driver_axis.h"
#include <dlfcn.h>

extern "C" int executor_lsx4_ps5_runtime_set_vulkan_driver_axis(
    int requested_turnip, const char* native_library_dir,
    const char* report_path, const char* turnip_sha256) {
    return Vulkan::DriverAxis::Configure(requested_turnip != 0, native_library_dir,
        native_library_dir, report_path, turnip_sha256);
}

extern "C" int executor_lsx4_ps5_runtime_set_vulkan_driver_axis_v2(
    int requested_turnip, const char* native_library_dir,
    const char* turnip_library_dir, const char* report_path,
    const char* turnip_sha256) {
    return Vulkan::DriverAxis::Configure(requested_turnip != 0, native_library_dir,
        turnip_library_dir, report_path, turnip_sha256);
}

extern "C" const char* executor_lsx4_ps5_runtime_vulkan_driver_status() {
    return Vulkan::DriverAxis::StatusJson();
}



extern "C" const char* executor_lsx4_ps5_runtime_probe_vulkan_driver_axis_v2(
    int requested_turnip, const char* native_library_dir,
    const char* turnip_library_dir, const char* report_path,
    const char* turnip_sha256) {
    Vulkan::DriverAxis::Configure(requested_turnip != 0, native_library_dir,
        turnip_library_dir, report_path, turnip_sha256);
    static void* system_vulkan = dlopen("libvulkan.so", RTLD_NOW | RTLD_LOCAL);
    const auto system_gipa = system_vulkan == nullptr ? nullptr
        : reinterpret_cast<PFN_vkGetInstanceProcAddr>(
            dlsym(system_vulkan, "vkGetInstanceProcAddr"));
    Vulkan::DriverAxis::SelectGetInstanceProcAddr(system_gipa, true);
    return Vulkan::DriverAxis::StatusJson();
}

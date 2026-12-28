package app.lsx4.android;

import java.util.Locale;

enum VulkanDriverFamily {
    TURNIP(18), PANVK(20), RADV(3), UNKNOWN(-1);

    final int vulkanDriverId;
    VulkanDriverFamily(int id) { vulkanDriverId = id; }

    static VulkanDriverFamily fromLibrary(String name) {
        String value = name == null ? "" : name.toLowerCase(Locale.ROOT);
        if (value.equals("libvulkan_lsx4_turnip.so") || value.equals("libvulkan_freedreno.so")
                || value.equals("libvulkan_turnip.so") || value.matches("vulkan\\.ad[^/]*\\.so")) return TURNIP;
        if (value.equals("libvulkan_panfrost.so") || value.equals("libvulkan_panvk.so")) return PANVK;
        if (value.equals("vulkan.radeon.so") || value.equals("libvulkan_radeon.so")) return RADV;
        return UNKNOWN;
    }

    static VulkanDriverFamily fromDriverId(long id) {
        for (VulkanDriverFamily family : values()) if (family != UNKNOWN && family.vulkanDriverId == id) return family;
        return UNKNOWN;
    }

    boolean supportsVendor(long vendor) {
        vendor &= 0xffffffffL;
        switch (this) {
            case TURNIP: return vendor == 0x5143L;
            case PANVK: return vendor == 0x13b5L;
            case RADV: return vendor == 0x1002L || vendor == 0x144dL;
            default: return false;
        }
    }

    static boolean knownHardware(long vendor, String name) {
        String value = name == null ? "" : name.toLowerCase(Locale.ROOT);
        return TURNIP.supportsVendor(vendor) && value.contains("adreno")
                || PANVK.supportsVendor(vendor) && (value.contains("mali") || value.contains("immortalis"))
                || RADV.supportsVendor(vendor) && (value.contains("xclipse") || value.contains("radv"));
    }

    String effectiveName() { return name().toLowerCase(Locale.ROOT); }
}

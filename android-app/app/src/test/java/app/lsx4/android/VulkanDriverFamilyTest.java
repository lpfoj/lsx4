package app.lsx4.android;

import org.junit.Test;
import static org.junit.Assert.*;

public final class VulkanDriverFamilyTest {
    @Test public void eachDriverStaysOnItsRealHardwareFamily() {
        assertTrue(VulkanDriverFamily.PANVK.supportsVendor(0x13b5));
        assertFalse(VulkanDriverFamily.RADV.supportsVendor(0x13b5));
        assertFalse(VulkanDriverFamily.TURNIP.supportsVendor(0x13b5));
        assertTrue(VulkanDriverFamily.RADV.supportsVendor(0x1002));
        assertTrue(VulkanDriverFamily.RADV.supportsVendor(0x144d));
        assertFalse(VulkanDriverFamily.UNKNOWN.supportsVendor(0x5143));
        assertFalse(VulkanDriverFamily.PANVK.supportsVendor(0));
    }
    @Test public void systemIdentityNeedsBothNumericVendorAndGpuName() {
        assertTrue(VulkanDriverFamily.knownHardware(0x13b5, "Mali-G77 MC9"));
        assertTrue(VulkanDriverFamily.knownHardware(0x13b5, "Immortalis-G715"));
        assertTrue(VulkanDriverFamily.knownHardware(0x144d, "Samsung Xclipse 920"));
        assertFalse(VulkanDriverFamily.knownHardware(0x5143, "Mali-G77"));
        assertFalse(VulkanDriverFamily.knownHardware(0x13b5, "Adreno 840"));
        assertFalse(VulkanDriverFamily.knownHardware(0x9999, "Mali-G77"));
    }
    @Test public void filenamesAndNumericDriverIdentityAreIndependent() {
        assertEquals(VulkanDriverFamily.PANVK, VulkanDriverFamily.fromLibrary("libvulkan_panfrost.so"));
        assertEquals(VulkanDriverFamily.RADV, VulkanDriverFamily.fromLibrary("vulkan.radeon.so"));
        assertEquals(VulkanDriverFamily.TURNIP, VulkanDriverFamily.fromLibrary("vulkan.ad0800.so"));
        assertEquals(VulkanDriverFamily.UNKNOWN, VulkanDriverFamily.fromLibrary("../../libvulkan_panfrost.so"));
        assertEquals(VulkanDriverFamily.UNKNOWN, VulkanDriverFamily.fromLibrary("libvulkan_fake.so"));
        assertEquals(VulkanDriverFamily.PANVK, VulkanDriverFamily.fromDriverId(20));
        assertEquals(VulkanDriverFamily.TURNIP, VulkanDriverFamily.fromDriverId(18));
        assertEquals(VulkanDriverFamily.RADV, VulkanDriverFamily.fromDriverId(3));
        assertEquals(VulkanDriverFamily.UNKNOWN, VulkanDriverFamily.fromDriverId(0));
    }
}

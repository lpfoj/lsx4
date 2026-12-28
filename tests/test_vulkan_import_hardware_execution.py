"""Execute the production hardware-ID rules independently of Android stubs."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from tests.test_vulkan_driver_import_contract import braced_block

ROOT = Path(__file__).resolve().parents[1]
JAVA = Path(r'C:\Program Files\Android\Android Studio\jbr\bin')


class ImportHardwareExecution(unittest.TestCase):
    def test_hardware_query_isolated_and_import_evidence_not_bypassed(self):
        import xml.etree.ElementTree as ET
        base = ROOT / 'android-app/app/src/main'
        java = base / 'java/app/lsx4/android'
        manager = (java / 'VulkanDriverManager.java').read_text()
        settings = (java / 'SettingsActivity.java').read_text()
        parent = (java / 'VulkanDriverProbe.java').read_text()
        hardware = (java / 'VulkanHardwareProbeActivity.java').read_text()
        android = '{http://schemas.android.com/apk/res/android}'
        activities = {a.get(android+'name'): a for a in ET.parse(base / 'AndroidManifest.xml').findall('.//activity')}
        component = activities['app.lsx4.android.VulkanHardwareProbeActivity']
        self.assertEqual(component.get(android+'process'), ':hardwareprobe')
        self.assertEqual(component.get(android+'exported'), 'false')
        self.assertIn('VulkanHardwareProbeActivity.class', parent)
        self.assertIn('isExpectedProbeProcess(owner, childPid[0], processSuffix)', parent)
        self.assertIn('DeviceGraphicsInfo.collectVulkanIdentity()', hardware)
        self.assertNotIn('RuntimeBridge', hardware)
        self.assertNotIn('DeviceGraphicsInfo.collectVulkanIdentity()', settings)
        self.assertIn('VulkanDriverProbe.identifyHardware(this', settings)
        self.assertIn('hasProbedHardwareIdentity(this)', settings)
        import_flow = settings[settings.index('private void importTurnipDriver('):
                               settings.index('private boolean isVulkanDriverBusy(')]
        self.assertNotIn('R.string.optimization_vulkan_driver_importing', import_flow)
        self.assertNotIn('R.string.optimization_vulkan_driver_probing', import_flow)
        completion = braced_block(settings, 'private void finishTurnipDriverImport(VulkanDriverManager.ImportResult staged,\n'
                                           '                                          VulkanDriverProbe.ProbeResult probe, boolean selectOnSuccess)')
        self.assertEqual(completion.count('Toast.makeText('), 1)
        wrapper = braced_block(settings, 'private void finishTurnipDriverImport(')
        self.assertIn('finishTurnipDriverImport(staged, probe, false)', wrapper)
        self.assertNotIn('Toast.makeText(', wrapper)
        cache = braced_block(manager, 'private static HardwareIdentity readSystemHardwareIdentity(')
        for guard in ('Build.FINGERPRINT', 'Build.MODEL', 'Build.VERSION.SDK_INT',
                      'MAX_METADATA_BYTES', 'hardwareIdentityFromMetadata(status)', 'VulkanDriverFamily.knownHardware'):
            self.assertIn(guard, cache)
        record = braced_block(manager, 'static JSONObject recordSystemHardwareIdentity(')
        self.assertIn('"vk.vendorId"', record)
        self.assertIn('"vk.deviceId"', record)
        self.assertIn('writeJsonAtomic(', record)
        self.assertLess(record.index('ensureDirectory(root)'), record.index('writeJsonAtomic('))
        probe = braced_block(manager, 'private static JSONObject validateProbeStatus(')
        for evidence in ('logicalDeviceProbePassed', 'mappingVerified', 'expectedSha.equals(sha256(candidate.library))',
                         'hardwareIdentityFromProbeStatus(status)', 'expectedPath.equals(effectivePath)'):
            self.assertIn(evidence, probe)
        native = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_driver_axis.cpp').read_text()
        self.assertIn('{"vulkanVendorId", state.vendor_id}', native)
        self.assertIn('{"vulkanDeviceId", state.device_id}', native)
        self.assertEqual(native.count('state.vendor_id = properties.vendorID;'), 2)
        self.assertEqual(native.count('state.device_id = properties.deviceID;'), 2)
        self.assertIn('state.vendor_id = 0;', native)
        self.assertIn('state.device_id = 0;', native)

    def test_external_driver_admission_is_not_the_bundled_gpu_allowlist(self):
        source = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/VulkanDriverManager.java').read_text()
        constants = '\n'.join(re.findall(
            r'private static final long (?:QUALCOMM_VULKAN_VENDOR_ID|ADRENO_750_VULKAN_DEVICE_ID|ADRENO_840_VULKAN_DEVICE_ID) = [^;]+;', source))
        body = '\n'.join(braced_block(source, marker) for marker in (
            'private static final class HardwareIdentity',
            'private static HardwareIdentity supportedHardwareIdentity(',
            'private static String normalizedGpuSignal(',
            'private static boolean isAdrenoGpuName(',
            'static boolean isBundledTurnipSupportedHardware('))
        harness = '''import java.util.Locale;
class ImportHardwareHarness {
%s
%s
public static void main(String[] args) {
    long vendor = QUALCOMM_VULKAN_VENDOR_ID;
    // Synthetic non-whitelisted ID: no real device number is guessed here.
    long external = 0x12345678L;
    HardwareIdentity id = supportedHardwareIdentity(vendor, external);
    if (id == null || id.deviceId != external || id.vendorId != vendor)
        throw new AssertionError("External driver rejected before its live device probe");
    if (isBundledTurnipSupportedHardware(vendor, external))
        throw new AssertionError("External import expanded the bundled allowlist");
    for (long known : new long[]{ADRENO_750_VULKAN_DEVICE_ID, ADRENO_840_VULKAN_DEVICE_ID}) {
        if (supportedHardwareIdentity(vendor, known) == null ||
            !isBundledTurnipSupportedHardware(vendor, known))
            throw new AssertionError("Existing hardware route lost");
    }
    for (long invalid : new long[]{0, 0xffffffffL})
        if (supportedHardwareIdentity(vendor, invalid) != null)
            throw new AssertionError("Unknown device accepted");
    for (long supported : new long[]{0x13b5L, 0x1002L, 0x144dL})
        if (supportedHardwareIdentity(supported, external) == null)
            throw new AssertionError("Known custom-driver family rejected");
    for (long other : new long[]{0, 0x10deL})
        if (supportedHardwareIdentity(other, external) != null)
            throw new AssertionError("Non-Adreno vendor accepted");
    for (String name : new String[]{"Adreno (TM) 650", "Adreno750v2", "Turnip Adreno (TM) 830", "Adreno 840"})
        if (!isAdrenoGpuName(name)) throw new AssertionError("Adreno name rejected: " + name);
    for (String name : new String[]{"Mali-G715", "unknown", "Adreno", "not Adreno 750", "Adreno 750 extra", ""})
        if (isAdrenoGpuName(name)) throw new AssertionError("Unknown GPU name accepted: " + name);
}
}
''' % (constants, body)
        family = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/VulkanDriverFamily.java').read_text()
        harness += '\n' + family.replace('package app.lsx4.android;', '').replace('import java.util.Locale;', '')
        with tempfile.TemporaryDirectory(prefix='lsx4-import-hardware-') as temporary:
            work = Path(temporary)
            path = work / 'ImportHardwareHarness.java'
            path.write_text(harness)
            subprocess.run([str(JAVA / 'javac.exe'), '-J-Xmx64m', '-d', str(work), str(path)], check=True, capture_output=True)
            result = subprocess.run([str(JAVA / 'java.exe'), '-Xmx64m', '-cp', str(work), 'ImportHardwareHarness'], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()

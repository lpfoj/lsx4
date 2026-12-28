package app.lsx4.android;

import org.junit.Test;
import java.io.File;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.util.HashSet;
import java.util.Set;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import static org.junit.Assert.*;

public final class BuiltInDriverCatalogTest {
    private static BuiltInDriverCatalog.Entry entry(String id) {
        BuiltInDriverCatalog.Entry found = BuiltInDriverCatalog.find("builtin:" + id);
        assertNotNull(id, found);
        return found;
    }

    @Test public void threeAdditionalDistinctPayloadsPerFamily() {
        assertEquals(11, BuiltInDriverCatalog.ENTRIES.length);
        Set<String> payloads = new HashSet<>(), ids = new HashSet<>(), archives = new HashSet<>();
        int turnip = 0, panvk = 0, radv = 0;
        for (BuiltInDriverCatalog.Entry entry : BuiltInDriverCatalog.ENTRIES) {
            assertTrue(payloads.add(entry.payloadSha));
            assertTrue(ids.add(entry.id));
            assertTrue(archives.add(entry.archive));
            assertSame(entry, BuiltInDriverCatalog.byPayload(entry.payloadSha));
            if (entry.family == VulkanDriverFamily.TURNIP) turnip++;
            if (entry.family == VulkanDriverFamily.PANVK) panvk++;
            if (entry.family == VulkanDriverFamily.RADV) radv++;
        }
        assertEquals(3, turnip); assertEquals(4, panvk); assertEquals(4, radv);
    }

    @Test public void familyAndApiNeverCrossOver() {
        for (BuiltInDriverCatalog.Entry entry : BuiltInDriverCatalog.ENTRIES) {
            assertFalse(entry.supportsDevice(null, 36));
            assertFalse(entry.supportsDevice("unknown", 36));
            assertFalse(entry.supportsDevice("PowerVR GE8320", 36));
            assertFalse(entry.supportsDevice("Intel Iris Xe", 36));
            String own = entry.family == VulkanDriverFamily.TURNIP ? "Qualcomm Adreno (TM) 740"
                    : entry.family == VulkanDriverFamily.PANVK ? "Mali-G710 MC7" : "Samsung Xclipse 920";
            assertTrue(entry.id, entry.supportsDevice(own, 36));
            assertFalse(entry.supportsDevice(own, entry.minApi - 1));
            if (entry.family != VulkanDriverFamily.TURNIP) assertFalse(entry.supportsDevice("Adreno 740", 36));
            if (entry.family != VulkanDriverFamily.PANVK) assertFalse(entry.supportsDevice("Mali-G710 MC7", 36));
            if (entry.family != VulkanDriverFamily.RADV) assertFalse(entry.supportsDevice("Xclipse 920", 36));
        }
    }

    @Test public void maliRestrictedBuildsDoNotMatchAllMaliModels() {
        BuiltInDriverCatalog.Entry faux = entry("panvk-faux-1.1");
        assertTrue(faux.supportsDevice("Mali-G77 MC9", 34));
        assertTrue(faux.supportsDevice("Mali-G57 MC2", 29));
        assertFalse(faux.supportsDevice("Mali-G52 MC2", 36));
        assertFalse(faux.supportsDevice("Mali-G715", 36));
        BuiltInDriverCatalog.Entry minegraph = entry("panvk-minegraph-4");
        assertTrue(minegraph.supportsDevice("Immortalis-G720 MC12", 34));
        assertTrue(minegraph.supportsDevice("Mali-G615 MC6", 30));
        assertFalse(minegraph.supportsDevice("Mali-G77 MC9", 36));
        assertFalse(minegraph.supportsDevice("Mali-G6100", 36));
        BuiltInDriverCatalog.Entry rc3 = entry("panvk-rc3-android");
        assertFalse(rc3.supportsDevice("Mali-G77 MC9", 34));
        assertTrue(rc3.supportsDevice("Mali-G77 MC9", 35));
        assertFalse(rc3.supportsDevice("Immortalis-G925", 36));
    }

    @Test public void xclipseOlderFallbacksDoNotAdvertiseUnknownHardware() {
        for (String id : new String[]{"radv-xclipse-1.7", "radv-xclipse-1.6", "radv-xclipse-1.5"}) {
            BuiltInDriverCatalog.Entry entry = entry(id);
            assertTrue(entry.supportsDevice("Samsung Xclipse 530", 34));
            assertTrue(entry.supportsDevice("Samsung Xclipse 920", 36));
            assertEquals(!id.equals("radv-xclipse-1.5"), entry.supportsDevice("Samsung Xclipse 940", 36));
            assertEquals(id.equals("radv-xclipse-1.7"), entry.supportsDevice("Samsung Xclipse 550", 36));
            assertFalse(entry.supportsDevice("Samsung Xclipse 950", 36));
            assertFalse(entry.supportsDevice("Samsung Xclipse 960", 36));
            assertFalse(entry.supportsDevice("Samsung Xclipse 9200", 36));
            assertFalse(entry.supportsDevice("RADV desktop AMD", 36));
        }
    }

    @Test public void turnipLimitsDoNotExpandLegacyBundledAllowlist() {
        BuiltInDriverCatalog.Entry stable = entry("turnip-white-stable-v2");
        assertTrue(stable.supportsDevice("Adreno (TM) 660", 28));
        assertTrue(stable.supportsDevice("Adreno (TM) 740", 28));
        for (int model : new int[]{510, 710, 720, 722, 812, 830, 850, 940}) {
            assertFalse(stable.supportsDevice("Adreno " + model, 36));
        }
        for (String id : new String[]{"turnip-faux-1.2", "turnip-faux-1.1.20"}) {
            assertTrue(entry(id).supportsDevice("Qualcomm Adreno (TM) 830", 30));
            assertFalse(entry(id).supportsDevice("Adreno 7400", 36));
            assertFalse(entry(id).supportsDevice("Adreno 940", 36));
        }
    }

    @Test public void fourKilobyteOnlyPanvkBuildsAreNotOfferedOn16kDevices() {
        for (BuiltInDriverCatalog.Entry entry : BuiltInDriverCatalog.ENTRIES) {
            assertTrue(entry.supportsPageSize(4096));
            assertFalse(entry.supportsPageSize(0));
            assertFalse(entry.supportsPageSize(8192));
            assertFalse(entry.supportsPageSize(65536));
            boolean only4k = entry.id.equals("builtin:panvk-faux-1.1")
                    || entry.id.equals("builtin:panvk-minegraph-4");
            assertEquals(!only4k, entry.supportsPageSize(16384));
        }
    }

    @Test public void publisherReportsHaveASeparateBoundWithoutRelaxingMetadataOrCode() {
        assertTrue(VulkanDriverManager.isAllowedDriverSupplement("extension-gap.json", 140735));
        assertTrue(VulkanDriverManager.isAllowedDriverSupplement("NOTICE.txt".toLowerCase(java.util.Locale.ROOT), 256 * 1024));
        assertFalse(VulkanDriverManager.isAllowedDriverSupplement("meta.json", 140735));
        assertFalse(VulkanDriverManager.isAllowedDriverSupplement("extension-gap.json", 256 * 1024 + 1));
        assertFalse(VulkanDriverManager.isAllowedDriverSupplement("extension-gap.json", -1));
        assertFalse(VulkanDriverManager.isAllowedDriverSupplement("code.so", 140735));
        assertFalse(VulkanDriverManager.isAllowedDriverSupplement("script.sh", 128));
        assertFalse(VulkanDriverManager.isAllowedDriverSupplement("document.html", 128));
        assertFalse(VulkanDriverManager.isAllowedDriverSupplement(null, 0));
    }

    private static String sha(byte[] bytes) throws Exception {
        StringBuilder out = new StringBuilder();
        for (byte value : MessageDigest.getInstance("SHA-256").digest(bytes))
            out.append(String.format(java.util.Locale.ROOT, "%02x", value & 255));
        return out.toString();
    }

    @Test public void actualOfflineArchivesPassProductionElfValidator() throws Exception {
        File folder = new File("src/main/assets/drivers/builtin");
        assertTrue(folder.getAbsolutePath(), folder.isDirectory());
        for (BuiltInDriverCatalog.Entry entry : BuiltInDriverCatalog.ENTRIES) {
            File archive = new File(folder, entry.archive);
            assertTrue(entry.archive, archive.length() <= 16L * 1024 * 1024);
            assertEquals(entry.archive, entry.archiveSha, sha(Files.readAllBytes(archive.toPath())));
            try (ZipFile zip = new ZipFile(archive)) {
                ZipEntry library = null;
                for (java.util.Enumeration<? extends ZipEntry> files = zip.entries(); files.hasMoreElements();) {
                    ZipEntry candidate = files.nextElement();
                    String name = candidate.getName().toLowerCase(java.util.Locale.ROOT);
                    if (name.endsWith(".so")) { assertNull(library); library = candidate; }
                    else if (name.equals("meta.json")) assertTrue(candidate.getSize() <= 64 * 1024);
                    else assertTrue(entry.archive + ": " + name,
                            VulkanDriverManager.isAllowedDriverSupplement(name, candidate.getSize()));
                }
                assertNotNull(library);
                byte[] bytes;
                try (java.io.InputStream input = zip.getInputStream(library)) { bytes = input.readAllBytes(); }
                assertEquals(entry.archive, entry.payloadSha, sha(bytes));
                File temp = File.createTempFile("lsx4-real-catalog-", ".so");
                try { Files.write(temp.toPath(), bytes); ElfVulkanDriverValidator.validate(temp); }
                finally { Files.deleteIfExists(temp.toPath()); }
            }
        }
    }
}

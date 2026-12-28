package app.lsx4.android;

import android.content.Context;
import android.net.Uri;
import android.os.Build;
import android.system.Os;
import android.system.OsConstants;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;


final class BuiltInDriverCatalog {
    static final class Entry {
        final String id, name, archive, archiveSha, payloadSha;
        final int minApi;
        final VulkanDriverFamily family;
        final String models;
        final int maxPageSize;
        Entry(String id, String name, String archive, String archiveSha, String payloadSha,
              int minApi, VulkanDriverFamily family) {
            this(id, name, archive, archiveSha, payloadSha, minApi, family, null);
        }
        Entry(String id, String name, String archive, String archiveSha, String payloadSha,
              int minApi, VulkanDriverFamily family, String models) {
            this(id, name, archive, archiveSha, payloadSha, minApi, family, models, 16384);
        }
        Entry(String id, String name, String archive, String archiveSha, String payloadSha,
              int minApi, VulkanDriverFamily family, String models, int maxPageSize) {
            this.id = id; this.name = name; this.archive = archive; this.archiveSha = archiveSha;
            this.payloadSha = payloadSha; this.minApi = minApi; this.family = family;
            this.models = models;
            this.maxPageSize = maxPageSize;
        }

        boolean supportsPageSize(long pageSize) {
            return (pageSize == 4096 || pageSize == 16384) && pageSize <= maxPageSize;
        }


        boolean supportsDevice(String gpuName, int api) {
            if (api < minApi || gpuName == null) return false;
            String gpu = gpuName.toLowerCase(Locale.ROOT);
            boolean sameFamily = family == VulkanDriverFamily.TURNIP && gpu.contains("adreno")
                    || family == VulkanDriverFamily.PANVK && (gpu.contains("mali") || gpu.contains("immortalis"))
                    || family == VulkanDriverFamily.RADV && gpu.contains("xclipse");
            if (!sameFamily) return false;
            if (models == null) return true;
            gpu = gpu.replace("(tm)", " ").replace("(r)", " ").replaceAll("[^a-z0-9]", " ");
            String prefix = family == VulkanDriverFamily.TURNIP ? "adreno\\s*"
                    : family == VulkanDriverFamily.PANVK ? "(?:mali|immortalis)\\s*g" : "xclipse\\s*";
            Matcher model = Pattern.compile("\\b" + prefix + "([0-9]{2,3})\\b").matcher(gpu);
            return model.find() && model.group(1).matches(models);
        }
    }

    static final Entry[] ENTRIES = {
        new Entry("builtin:panvk-rc4", "PanVK 0.1.0 RC4", "panvk-rc4.zip",
                "03a151f798efcbfe7bee2b44ac5a274186e3cfe4f70caf4f9480c468c1af7efa",
                "977c0c4c0803b9940c453d691f50f14c9f8f732fe945d93bdde637880befd791", 29, VulkanDriverFamily.PANVK),
        new Entry("builtin:radv-xclipse-1.8", "RADV Xclipse 1.8", "radv-xclipse-1.8.zip",
                "0545b1b24817cc0ed4a9e4fc440a7080cbaf69a9ce5d1e4bb22b0e697129c223",
                "286aacb0dece09fc8e33c616b8a8a7e4ef5c827feb1d1bfc2bf12cc8b9e19f56", 34, VulkanDriverFamily.RADV),

        new Entry("builtin:turnip-faux-1.2", "Turnip faux123 1.2.0", "turnip-faux-1.2.zip",
                "112954defe85c2ca0f185fbb0d1f8563bff8dc8d7e6b5015225acf62d85f5829",
                "47761a30ffdb063938c354d83246534c7f905807e0116a0402b5d88e73d5ad89", 30, VulkanDriverFamily.TURNIP, "[678][0-9]{2}"),
        new Entry("builtin:turnip-white-stable-v2", "Turnip Stable v2 (Mesa 26.2.3)", "turnip-white-stable-v2.zip",
                "426846964f9b9c3f182b9298a805e85c1f062a590f622cf4ddc9b0b5934a581e",
                "c2dc3ff00a1016bfc96e1513a7b0e21b92ea79d33fc8076b34e5fa70b0af8e9e", 28, VulkanDriverFamily.TURNIP,
                "6[0-9]{2}|7(?!(?:10|20|22)$)[0-9]{2}|810|825|829|840"),
        new Entry("builtin:turnip-faux-1.1.20", "Turnip faux123 1.1.20", "turnip-faux-1.1.20.zip",
                "79c92062f825534884cd1d40bbab24dcf642c95e8c04d6c1a25d2627897c06eb",
                "e0d6c59170793755a225259c1248086ed96b8837ff883077090efccd33ee9a71", 30, VulkanDriverFamily.TURNIP, "[678][0-9]{2}"),
        new Entry("builtin:panvk-rc3-android", "PanVK 0.1.0 RC3 (Android)", "panvk-rc3-android.zip",
                "4ef95dfd5118f1f7854de97ed342a551971c1e339bea3160566a5725a792c85f",
                "b46b9f0416f207a05482349dffb37b6f3d84c20762151c623774831ce3939445", 35, VulkanDriverFamily.PANVK,
                "57|68|77|78|610|710|615|715|720"),
        new Entry("builtin:panvk-faux-1.1", "PanVK faux123 1.1.0", "panvk-faux-1.1.zip",
                "299e067bfea161e26178bd147bc8c1079809f313b6d2431b658eac67cccaeaa0",
                "765688adc56fb5738e90cb44f16687b8291333ca48b7147c6431a353326e0bc2", 29, VulkanDriverFamily.PANVK, "57|77|610|710", 4096),
        new Entry("builtin:panvk-minegraph-4", "PanVK MineGraph 26.3.0 .4", "panvk-minegraph-4.zip",
                "5164c9a6cda7f25ed6288918ff6ac5b3c9c0bcb08b9e77c616d0664adff75db7",
                "1473315e42d70bf1c6035b2c09c73f742669be4f04187db03ba7328a8de4de33", 30, VulkanDriverFamily.PANVK, "610|710|615|715|720", 4096),
        new Entry("builtin:radv-xclipse-1.7", "RADV Xclipse 1.7", "radv-xclipse-1.7.zip",
                "0155e9114f8f8b975107c49495e4730161b45805d52fe955cd1e4aed888b4763",
                "ac33d85daeb2d828ae194b4c74d09a5661103ef4c3076ad664917bd19efd5b2b", 34, VulkanDriverFamily.RADV, "530|540|550|920|940"),
        new Entry("builtin:radv-xclipse-1.6", "RADV Xclipse 1.6", "radv-xclipse-1.6.zip",
                "2b2fd55f24143fff1008789efdb9fe4c1a4b02855fdfe1c68af4d40760cbee3f",
                "14a9a945d6fff6bcedee577fa5e0c5a17bf1de3e8d8e477af75f354808c4d032", 34, VulkanDriverFamily.RADV, "530|920|940"),
        new Entry("builtin:radv-xclipse-1.5", "RADV Xclipse 1.5", "radv-xclipse-1.5.zip",
                "b9e34d18150df1c7644078306e6e6bb271d8fdc225ca87fda4cd525f19a07486",
                "4f082a41e58a5b609bb2c4913561938768ddcdab65960fab3bc3bfa6e427c810", 34, VulkanDriverFamily.RADV, "530|920")
    };

    static Entry find(String id) {
        for (Entry entry : ENTRIES) if (entry.id.equals(id)) return entry;
        return null;
    }

    static Entry byPayload(String sha) {
        for (Entry entry : ENTRIES) if (entry.payloadSha.equals(sha)) return entry;
        return null;
    }

    static List<Entry> available(Context context) {
        List<Entry> entries = new ArrayList<>();
        String gpu = VulkanDriverManager.systemGpuName(context).toLowerCase(Locale.ROOT);
        if (!VulkanDriverManager.isLoaderBundleAvailable(context)) return entries;
        long page;
        try { page = Os.sysconf(OsConstants._SC_PAGESIZE); }
        catch (Exception unavailable) { return entries; }
        if (page != 4096 && page != 16384) return entries;
        for (Entry entry : ENTRIES) {
            if (!entry.supportsDevice(gpu, Build.VERSION.SDK_INT) || !entry.supportsPageSize(page)) continue;
            try (InputStream ignored = context.getAssets().open("drivers/builtin/" + entry.archive)) {
                entries.add(entry);
            } catch (Exception absent) {                                         }
        }
        return entries;
    }

    static VulkanDriverManager.ImportResult stage(Context context, Entry entry) throws Exception {
        if (!available(context).contains(entry)) throw new IllegalStateException("Built-in driver is not compatible with this device");
        File archive = File.createTempFile("lsx4-builtin-", ".zip", context.getCacheDir());
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            try (InputStream in = context.getAssets().open("drivers/builtin/" + entry.archive);
                 FileOutputStream out = new FileOutputStream(archive)) {
                byte[] buffer = new byte[65536];
                long bytes = 0;
                for (int count; (count = in.read(buffer)) != -1;) {
                    bytes += count;
                    if (bytes > 16L * 1024 * 1024) throw new IllegalStateException("Built-in driver archive exceeds limit");
                    digest.update(buffer, 0, count); out.write(buffer, 0, count);
                }
                out.getFD().sync();
            }
            StringBuilder hash = new StringBuilder();
            for (byte b : digest.digest()) hash.append(String.format(Locale.ROOT, "%02x", b & 255));
            if (!entry.archiveSha.equals(hash.toString())) throw new IllegalStateException("Built-in driver archive hash mismatch");
            VulkanDriverManager.ImportResult staged = VulkanDriverManager.importZip(context, Uri.fromFile(archive), entry.archive);
            if (!entry.payloadSha.equals(staged.driverPackage.sha256)) {
                VulkanDriverManager.discardInactiveImport(context, staged);
                throw new IllegalStateException("Built-in driver payload hash mismatch");
            }
            return staged;
        } finally { archive.delete(); }
    }

    private BuiltInDriverCatalog() { }
}

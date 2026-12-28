package app.lsx4.android;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.HashSet;
import java.util.Set;


final class CompatibilityCatalog {
    static final class Sample {
        final String video;
        final int second, fps;
        Sample(JSONObject json) throws Exception {
            video = json.getString("video"); second = json.getInt("second"); fps = json.getInt("fps");
            int duration = video.equals("CQpTIQlKarM") ? 4382 : video.equals("4UmC0u8DJmY") ? 4541 : -1;
            if (second < 0 || second >= duration || fps <= 0 || fps > 240)
                throw new IllegalArgumentException("Invalid video FPS sample");
        }
    }
    static final class Performance {
        final List<Sample> samples;
        final boolean smallIndie, aaa;
        Performance(JSONArray json, boolean smallIndie, boolean aaa) throws Exception {
            List<Sample> parsed = new ArrayList<>();
            if (json != null && json.length() > 32) throw new IllegalArgumentException("Too many FPS samples");
            if (json != null) for (int i = 0; i < json.length(); i++) parsed.add(new Sample(json.getJSONObject(i)));
            samples = Collections.unmodifiableList(parsed); this.smallIndie = smallIndie; this.aaa = aaa;
        }
        String range(int delta) {
            if (samples.isEmpty()) return "";
            int low = Integer.MAX_VALUE, high = 0;
            for (Sample sample : samples) { low = Math.min(low, sample.fps); high = Math.max(high, sample.fps); }
            low = Math.max(0, low + delta); high = Math.max(0, high + delta);
            return low == high ? Integer.toString(low) : low + "–" + high;
        }
    }
    static final class Entry {
        final String title, image, platform, notes, imageUrl;
        final Performance performance;
        Entry(JSONObject json, JSONObject samples, Set<String> indie, Set<String> aaa) throws Exception {
            title = json.getString("title"); image = json.getString("image");
            platform = json.getString("platform"); notes = json.optString("notes");
            if (title.trim().isEmpty() || title.length() > 256 || notes.length() > 2048
                    || !(platform.equals("PS1") || platform.equals("PS4") || platform.equals("PS5")))
                throw new IllegalArgumentException("Invalid catalogue entry");
            if (!image.matches("assets/screenshots/[a-z0-9-]+\\.(png|jpg)"))
                throw new IllegalArgumentException("Invalid screenshot path");
            imageUrl = json.optString("image_url");
            if (!imageUrl.isEmpty() && !imageUrl.matches("https://lsx45\\.app/compatibility/images/[a-f0-9]{64}\\.(png|jpg)"))
                throw new IllegalArgumentException("Invalid public screenshot URL");
            String file = image.substring(image.lastIndexOf('/') + 1);
            performance = new Performance(samples.optJSONArray(file), indie.contains(file), aaa.contains(file));
        }
    }
    final String revision, captured;
    String videoUrl = "", measuredDevice = "Snapdragon 8 Gen 5 · Adreno 840";
    String estimatedDevice = "Snapdragon 8 Gen 3 · Adreno 750", indieRange = "50–60";
    int aaaDelta = -10;
    final List<Entry> entries;
    CompatibilityCatalog(Context context) throws Exception {
        this(localJson(context, R.raw.compatibility_catalog),
                localJson(context, R.raw.compatibility_performance));
    }
    private static JSONObject localJson(Context context, int resource) throws Exception {
        try (InputStream input = context.getResources().openRawResource(resource)) {
            return new JSONObject(new String(readBounded(input, 256 * 1024), StandardCharsets.UTF_8));
        }
    }
    static CompatibilityCatalog fromServer(byte[] bytes) throws Exception {
        JSONObject document = new JSONObject(new String(bytes, StandardCharsets.UTF_8));
        if (document.getInt("schema_version") != 1) throw new IllegalArgumentException("Unknown catalogue schema");
        CompatibilityCatalog parsed = new CompatibilityCatalog(document.getJSONObject("catalog"), document.getJSONObject("performance"));
        JSONObject display = document.optJSONObject("display");
        if (display != null) {
            parsed.videoUrl = display.optString("video_url");
            if (!parsed.videoUrl.isEmpty() && !parsed.videoUrl.matches("https://www\\.youtube\\.com/watch\\?v=[A-Za-z0-9_-]{11}"))
                throw new IllegalArgumentException("Invalid catalogue video");
            parsed.measuredDevice = display.optString("measured_device", parsed.measuredDevice);
            parsed.estimatedDevice = display.optString("estimated_device", parsed.estimatedDevice);
            if (parsed.measuredDevice.length() > 256 || parsed.estimatedDevice.length() > 256)
                throw new IllegalArgumentException("Invalid device label");
        }
        JSONObject estimate = document.getJSONObject("performance").getJSONObject("gen3_user_estimate");
        JSONArray range = estimate.optJSONArray("small_indie_fps");
        if (range != null) {
            int low = range.getInt(0), high = range.getInt(1);
            if (range.length() != 2 || low < 0 || high < low || high > 240) throw new IllegalArgumentException("Invalid estimate");
            parsed.indieRange = low == high ? Integer.toString(low) : low + "–" + high;
        }
        parsed.aaaDelta = estimate.optInt("aaa_delta_fps", -10);
        if (parsed.aaaDelta < -240 || parsed.aaaDelta > 240) throw new IllegalArgumentException("Invalid estimate delta");
        return parsed;
    }
    static CompatibilityCatalog refresh(CompatibilityCatalog packaged) throws Exception {
        return CompatibilityCatalogClient.load(new URL(CompatibilityCatalogClient.URL_TEXT),
                packaged, CompatibilityCatalog::fromServer);
    }
    CompatibilityCatalog(JSONObject snapshot, JSONObject performance) throws Exception {
        revision = snapshot.getString("revision"); captured = snapshot.getString("captured");
        if (!revision.matches("[a-f0-9]{40}") || !captured.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}"))
            throw new IllegalArgumentException("Invalid catalogue provenance");
        JSONArray games = snapshot.getJSONArray("games");
        if (games.length() == 0 || games.length() > 2000)
            throw new IllegalArgumentException("Invalid catalogue size");
        JSONObject estimates = performance.getJSONObject("gen3_user_estimate");
        Set<String> indie = stringSet(estimates.getJSONArray("small_indie"));
        Set<String> aaa = stringSet(estimates.getJSONArray("aaa"));
        List<Entry> parsed = new ArrayList<>();
        Set<String> images = new HashSet<>();
        for (int i = 0; i < games.length(); i++) {
            Entry entry = new Entry(games.getJSONObject(i), performance.getJSONObject("samples"), indie, aaa);
            if (!images.add(entry.image)) throw new IllegalArgumentException("Duplicate catalogue image");
            parsed.add(entry);
        }
        entries = Collections.unmodifiableList(parsed);
    }
    private static Set<String> stringSet(JSONArray array) throws Exception {
        Set<String> values = new HashSet<>();
        for (int i = 0; i < array.length(); i++) values.add(array.getString(i));
        return values;
    }
    File imageFile(Context context, Entry entry) {
        return new File(new File(context.getCacheDir(), "compatibility-menu/" + revision),
                entry.imageUrl.isEmpty() ? entry.image.substring(entry.image.lastIndexOf('/') + 1)
                        : entry.imageUrl.substring(entry.imageUrl.lastIndexOf('/') + 1));
    }

    Bitmap screenshot(Context context, Entry entry) throws Exception {
        File destination = imageFile(context, entry);
        if (!destination.isFile()) {
            if (!destination.getParentFile().isDirectory() && !destination.getParentFile().mkdirs())
                throw new IllegalStateException("Screenshot cache unavailable");
            HttpURLConnection connection = (HttpURLConnection) new URL(
                    entry.imageUrl.isEmpty() ? "https://raw.githubusercontent.com/llayerlinux/lsx4/" + revision + "/" + entry.image : entry.imageUrl)
                    .openConnection();
            connection.setConnectTimeout(6000); connection.setReadTimeout(8000);
            connection.setInstanceFollowRedirects(false);
            File temporary = File.createTempFile("screenshot-", ".part", destination.getParentFile());
            try {
                if (connection.getResponseCode() != 200) throw new IllegalStateException("Screenshot unavailable");
                byte[] bytes;
                try (InputStream input = connection.getInputStream()) { bytes = readBounded(input, 8 * 1024 * 1024); }
                BitmapFactory.Options bounds = new BitmapFactory.Options(); bounds.inJustDecodeBounds = true;
                BitmapFactory.decodeByteArray(bytes, 0, bytes.length, bounds);
                if (bounds.outWidth <= 0 || bounds.outHeight <= 0 || bounds.outWidth > 16384 || bounds.outHeight > 16384)
                    throw new IllegalArgumentException("Invalid screenshot dimensions");
                try (FileOutputStream output = new FileOutputStream(temporary)) { output.write(bytes); }
                if (!temporary.renameTo(destination)) throw new IllegalStateException("Screenshot cache write failed");
            } finally { connection.disconnect(); temporary.delete(); }
        }
        BitmapFactory.Options bounds = new BitmapFactory.Options(); bounds.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(destination.getPath(), bounds);
        BitmapFactory.Options options = new BitmapFactory.Options(); options.inSampleSize = 1;
        while (bounds.outWidth / options.inSampleSize > 1280 || bounds.outHeight / options.inSampleSize > 1280)
            options.inSampleSize *= 2;
        Bitmap bitmap = BitmapFactory.decodeFile(destination.getPath(), options);
        if (bitmap == null) throw new IllegalArgumentException("Screenshot decode failed");
        return bitmap;
    }
    private static byte[] readBounded(InputStream input, int limit) throws Exception {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192]; int count;
        while ((count = input.read(buffer)) != -1) {
            if (output.size() + count > limit) throw new IllegalArgumentException("Response too large");
            output.write(buffer, 0, count);
        }
        return output.toByteArray();
    }
}

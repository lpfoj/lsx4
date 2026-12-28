package app.lsx4.android;

import android.content.Context;
import android.content.SharedPreferences;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONObject;


final class GoldOffer {
    static final String PLAY_URL = "https://play.google.com/store/apps/details?id=com.jetcalls.lsx4.gold";
    static final String ENDPOINT = "https://lsx45.app/compatibility/gold-offer.json";
    static final int DEFAULT_EXTRA_THEMES = SkinSpec.values().length - 1;
    static final int MAX_BYTES = 4096;
    private static final long CACHE_MS = 6 * 60 * 60 * 1000L;
    private GoldOffer() {}

    static boolean visible(String packageName) { return "com.jetcalls.lsx4".equals(packageName); }

    static int decode(byte[] bytes) throws Exception {
        if (bytes.length > MAX_BYTES) throw new java.io.IOException("Offer too large");
        JSONObject object = new JSONObject(new String(bytes, StandardCharsets.UTF_8));
        Object version = object.get("schemaVersion"), count = object.get("additionalThemeCount");
        if (!(version instanceof Integer) || (Integer) version != 1
                || !(count instanceof Integer) || (Integer) count < 0 || (Integer) count > 100)
            throw new java.io.IOException("Unsupported offer metadata");
        return (Integer) count;
    }

    static int cached(Context context) {
        int count = context.getSharedPreferences("lsx4_gold_offer", 0)
                .getInt("extra_themes", DEFAULT_EXTRA_THEMES);
        return count >= 0 && count <= 100 ? count : DEFAULT_EXTRA_THEMES;
    }

    static int refresh(Context context) throws Exception {
        SharedPreferences cache = context.getSharedPreferences("lsx4_gold_offer", 0);
        long age = System.currentTimeMillis() - cache.getLong("checked_at", 0);
        if (age >= 0 && age < CACHE_MS) return cached(context);
        HttpsURLConnection connection = (HttpsURLConnection) new URL(ENDPOINT).openConnection();
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(2500); connection.setReadTimeout(3000);
        connection.setRequestProperty("Accept", "application/json");
        connection.setUseCaches(false);
        try {
            if (connection.getResponseCode() != 200 || connection.getContentLengthLong() > MAX_BYTES)
                throw new java.io.IOException("Offer unavailable");
            try (InputStream input = connection.getInputStream();
                    ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                byte[] block = new byte[1024];
                for (int length; (length = input.read(block)) != -1;) {
                    if (Thread.currentThread().isInterrupted()) throw new java.io.InterruptedIOException();
                    if (output.size() + length > MAX_BYTES) throw new java.io.IOException("Offer too large");
                    output.write(block, 0, length);
                }
                int count = decode(output.toByteArray());
                cache.edit().putInt("extra_themes", count)
                        .putLong("checked_at", System.currentTimeMillis()).apply();
                return count;
            }
        } finally { connection.disconnect(); }
    }
}

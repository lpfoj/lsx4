package app.lsx4.android;

import android.content.Context;
import android.content.SharedPreferences;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import javax.net.ssl.HttpsURLConnection;

final class CommunityRecognitionRepository {
    private final SharedPreferences cache;
    private final CommunityRecognitionFeed.Kind kind;
    CommunityRecognitionRepository(Context context) {
        this(context, CommunityRecognitionFeed.Kind.THANKS);
    }
    CommunityRecognitionRepository(Context context, CommunityRecognitionFeed.Kind kind) {
        this.kind = kind;
        cache = context.getSharedPreferences("lsx4_public_recognition", Context.MODE_PRIVATE);
    }
    CommunityRecognitionFeed cached() {
        try {
            String json = cache.getString(kind.cacheKey, null);
            return json == null ? null : CommunityRecognitionFeed.decode(json.getBytes(StandardCharsets.UTF_8), kind);
        } catch (Exception invalid) { return null; }
    }
    CommunityRecognitionFeed refresh() throws Exception {
        URL endpoint = new URL(kind.endpoint);
        HttpsURLConnection connection = (HttpsURLConnection) endpoint.openConnection();
        connection.setInstanceFollowRedirects(false);
        connection.setConnectTimeout(3000);
        connection.setReadTimeout(4000);
        connection.setRequestProperty("Accept", "application/json");
        connection.setRequestProperty("Cache-Control", "no-cache");
        connection.setUseCaches(false);
        try {
            if (connection.getResponseCode() != 200 || connection.getContentLengthLong() > CommunityRecognitionFeed.MAX_BYTES)
                throw new java.io.IOException("Public feed unavailable");
            byte[] bytes;
            try (InputStream input = connection.getInputStream(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                byte[] block = new byte[8192];
                for (int count; (count = input.read(block)) != -1;) {
                    if (Thread.currentThread().isInterrupted()) throw new java.io.InterruptedIOException();
                    if (output.size() + count > CommunityRecognitionFeed.MAX_BYTES)
                        throw new java.io.IOException("Public feed too large");
                    output.write(block, 0, count);
                }
                bytes = output.toByteArray();
            }
            CommunityRecognitionFeed feed = CommunityRecognitionFeed.decode(bytes, kind);
            cache.edit().putString(kind.cacheKey, new String(bytes, StandardCharsets.UTF_8)).apply();
            return feed;
        } finally { connection.disconnect(); }
    }
}

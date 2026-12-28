package app.lsx4.android;

import android.content.Context;
import android.content.SharedPreferences;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import javax.net.ssl.HttpsURLConnection;


final class GoldSupportRequest {
    static final String ENDPOINT = "https://lsx45.app/api/gold-supporter-requests";
    private GoldSupportRequest() {}

    static void send(Context context, String nickname) throws Exception {
        if (!GoldFeatures.available() || !GoldWelcomePolicy.validNickname(nickname))
            throw new IllegalArgumentException("Invalid supporter request");
        String name = GoldWelcomePolicy.nickname(nickname);
        SharedPreferences prefs = context.getSharedPreferences("lsx4_gold_welcome", Context.MODE_PRIVATE);
        String previous = prefs.getString("request_nickname", "");
        String id = name.equals(previous) ? prefs.getString("request_id", "") : "";
        if (id.isEmpty()) {
            id = UUID.randomUUID().toString();
            if (!prefs.edit().putString("request_id", id).putString("request_nickname", name).commit())
                throw new java.io.IOException("Could not save request receipt");
        }
        JSONObject body = new JSONObject().put("requestId", id).put("nickname", name)
                .put("publicConsent", true).put("clientPlatform", "android")
                .put("appVersion", BuildConfig.VERSION_NAME);
        byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
        HttpsURLConnection connection = (HttpsURLConnection) new URL(ENDPOINT).openConnection();
        connection.setConnectTimeout(4000);
        connection.setReadTimeout(5000);
        connection.setInstanceFollowRedirects(false);
        connection.setRequestMethod("POST");
        connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        connection.setRequestProperty("Accept", "application/json");
        connection.setRequestProperty("Origin", "https://lsx45.app");
        connection.setFixedLengthStreamingMode(bytes.length);
        connection.setDoOutput(true);
        try {
            try (java.io.OutputStream output = connection.getOutputStream()) { output.write(bytes); }
            int status = connection.getResponseCode();
            if (status != 200 && status != 202) throw new java.io.IOException("Request not accepted: " + status);
            try (InputStream input = connection.getInputStream(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                byte[] block = new byte[1024];
                for (int count; (count = input.read(block)) != -1;) {
                    if (Thread.currentThread().isInterrupted() || output.size() + count > 4096)
                        throw new java.io.IOException("Invalid request receipt");
                    output.write(block, 0, count);
                }
                JSONObject receipt = new JSONObject(new String(output.toByteArray(), StandardCharsets.UTF_8));
                if (!receipt.optBoolean("accepted") || !id.equals(receipt.optString("requestId")))
                    throw new java.io.IOException("Mismatched request receipt");
            }
            prefs.edit().putString("sent_nickname", name).apply();
        } finally { connection.disconnect(); }
    }
}

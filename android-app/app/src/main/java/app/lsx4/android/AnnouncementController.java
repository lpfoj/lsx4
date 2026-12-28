package app.lsx4.android;

import android.app.Activity;
import android.app.Dialog;
import android.content.SharedPreferences;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.Window;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.URL;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import javax.net.ssl.HttpsURLConnection;


final class AnnouncementController {
    private final Activity activity;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final String channel;
    private final SharedPreferences preferences;
    private Dialog dialog;
    private Runnable after;
    private boolean disposed, ready, resumed, started;
    private AppAnnouncement announcement;

    AnnouncementController(Activity activity) {
        this.activity = activity;
        channel = AppAnnouncement.channel(activity.getPackageName());
        preferences = activity.getSharedPreferences("lsx4_announcements", 0);
    }

    void start(Runnable after) {
        if (started || disposed) return;
        started = true; this.after = after;
        if (channel == null) { ready = true; present(); return; }
        worker.execute(() -> {
            AppAnnouncement result = null;
            try {
                byte[] data = fetch(channel);
                result = AppAnnouncement.decode(data, channel);
                preferences.edit().putString(channel + ".cache", new String(data, java.nio.charset.StandardCharsets.UTF_8)).apply();
            } catch (Exception unavailable) {
                try {
                    String cached = preferences.getString(channel + ".cache", "");
                    if (!cached.isEmpty()) result = AppAnnouncement.decode(cached.getBytes(java.nio.charset.StandardCharsets.UTF_8), channel);
                } catch (Exception ignored) {                                       }
            }
            AppAnnouncement received = result;
            activity.runOnUiThread(() -> { if (!disposed) { announcement = received; ready = true; present(); } });
        });
    }

    void resumed(boolean value) { resumed = value; if (value) present(); }

    private void present() {
        if (!ready || !resumed || disposed || dialog != null || activity.isFinishing() || activity.isDestroyed()) return;
        if (announcement == null || !announcement.shouldShow(BuildConfig.VERSION_CODE,
                preferences.getBoolean(seenKey(announcement), false) ? announcement.fingerprint : "")) { finish(); return; }
        AppAnnouncement shown = announcement;
        String[] copy = shown.localized(activity.getResources().getConfiguration().getLocales().get(0).toLanguageTag());
        dialog = new Dialog(activity); dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dialog.setCanceledOnTouchOutside(false);
        LinearLayout root = new LinearLayout(activity); root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(24), dp(24), dp(24), dp(16));
        GradientDrawable background = new GradientDrawable(); background.setColor(0xff101a2a);
        background.setCornerRadius(dp(24)); background.setStroke(dp(1), "gold".equals(channel) ? 0xffa78a46 : 0xff405e83);
        root.setBackground(background);
        LinearLayout header = new LinearLayout(activity); header.setGravity(Gravity.CENTER_VERTICAL);
        ImageView icon = new ImageView(activity); icon.setImageResource(activity.getApplicationInfo().icon);
        header.addView(icon, new LinearLayout.LayoutParams(dp(56), dp(56)));
        TextView title = new TextView(activity); title.setText(copy[0]); title.setTextSize(21);
        title.setTextColor("gold".equals(channel) ? 0xfff5e4b6 : 0xffe9f2ff); title.setTypeface(null, Typeface.BOLD);
        title.setPadding(dp(16), 0, 0, 0); header.addView(title, new LinearLayout.LayoutParams(0, -2, 1)); root.addView(header);
        TextView body = new TextView(activity); body.setText(copy[1]); body.setTextSize(15); body.setTextColor(0xffd0d8e6);
        body.setLineSpacing(dp(4), 1); body.setPadding(0, dp(24), 0, dp(24));
        ScrollView scroll = new ScrollView(activity); scroll.addView(body);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        LinearLayout actions = new LinearLayout(activity); actions.setGravity(Gravity.END);
        Button close = new Button(activity); close.setAllCaps(false); close.setText(R.string.gold_welcome_close);
        close.setOnClickListener(v -> dialog.dismiss()); actions.addView(close); root.addView(actions);
        dialog.setContentView(root);
        dialog.setOnDismissListener(ignored -> {
            if (!disposed) {

                preferences.edit().putBoolean(seenKey(shown), true).apply();
                finish();
            }
        });
        dialog.show();
        dialog.getWindow().setBackgroundDrawable(new ColorDrawable(android.graphics.Color.TRANSPARENT));
        resize();
    }

    private String seenKey(AppAnnouncement value) { return value.channel + ".read." + value.fingerprint; }
    private void finish() { ready = false; worker.shutdownNow(); Runnable callback = after; after = null; if (callback != null) callback.run(); }
    void resize() {
        if (dialog == null || dialog.getWindow() == null) return;
        android.util.DisplayMetrics display = activity.getResources().getDisplayMetrics();
        dialog.getWindow().setLayout(Math.min(dp(600), display.widthPixels - dp(32)),
                Math.min(dp(520), display.heightPixels - dp(64)));
    }
    void dispose() { disposed = true; worker.shutdownNow(); if (dialog != null) dialog.dismiss(); }
    private int dp(int value) { return Math.round(value * activity.getResources().getDisplayMetrics().density); }

    static byte[] fetch(String channel) throws Exception {
        if (!("gold".equals(channel) || "free".equals(channel))) throw new IllegalArgumentException("Channel");
        HttpsURLConnection connection = (HttpsURLConnection) new URL(
                "https://lsx45.app/compatibility/announcements/" + channel + ".json").openConnection();
        connection.setInstanceFollowRedirects(false); connection.setConnectTimeout(2500); connection.setReadTimeout(3000);
        connection.setRequestProperty("Accept", "application/json"); connection.setUseCaches(false);
        try {
            if (connection.getResponseCode() != 200 || connection.getContentLengthLong() > AppAnnouncement.MAX_BYTES)
                throw new java.io.IOException("Announcement unavailable");
            try (InputStream input = connection.getInputStream(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                byte[] block = new byte[1024];
                for (int length; (length = input.read(block)) != -1;) {
                    if (Thread.currentThread().isInterrupted()) throw new java.io.InterruptedIOException();
                    if (output.size() + length > AppAnnouncement.MAX_BYTES) throw new java.io.IOException("Announcement too large");
                    output.write(block, 0, length);
                }
                return output.toByteArray();
            }
        } finally { connection.disconnect(); }
    }
}

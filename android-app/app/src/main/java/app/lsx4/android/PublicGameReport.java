package app.lsx4.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.text.InputFilter;
import android.widget.ArrayAdapter;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Consumer;

final class PublicGameReport {
    private static final String ENDPOINT = "https://lsx45.app/api/community-reports";
    private static final String REPORTS_URL = "https://lsx45.app/playable/#community-reports";
    private static final ExecutorService NETWORK = Executors.newSingleThreadExecutor(task -> {
        Thread thread = new Thread(task, "lsx4-public-report");
        thread.setDaemon(true);
        return thread;
    });
    private static final String[] RESULTS = {"", "playable", "low-fps", "not-playable", "in-game"};

    private PublicGameReport() {}

    static void show(Activity activity, String title, String titleId, String platform,
                     GameCompatibilityStatus localStatus, Consumer<String> onSent) {
        if (!"PS4".equalsIgnoreCase(platform) && !"PS5".equalsIgnoreCase(platform)) {
            new AlertDialog.Builder(activity).setMessage(R.string.public_report_platform_note)
                    .setPositiveButton(android.R.string.ok, null).show();
            return;
        }
        String device = Build.MANUFACTURER + " " + Build.MODEL;
        String appVersion;
        try {
            appVersion = activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0).versionName;
        } catch (android.content.pm.PackageManager.NameNotFoundException error) {
            return;
        }
        final String version = appVersion;
        LinearLayout content = new LinearLayout(activity);
        content.setOrientation(LinearLayout.VERTICAL);
        int padding = Math.round(20 * activity.getResources().getDisplayMetrics().density);
        content.setPadding(padding, padding / 2, padding, padding / 2);
        TextView identity = new TextView(activity);
        identity.setText(title + "\n" + titleId + " · " + platform + "\n" + device
                + " · Android " + Build.VERSION.RELEASE + " · LSX4 " + version);
        content.addView(identity);
        Spinner result = new Spinner(activity);
        ArrayAdapter<CharSequence> adapter = ArrayAdapter.createFromResource(activity,
                R.array.public_report_results, android.R.layout.simple_spinner_item);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        result.setAdapter(adapter);
        result.setSelection(localStatus == GameCompatibilityStatus.SUPPORTED ? 1
                : localStatus == GameCompatibilityStatus.UNSUPPORTED ? 3 : 0);
        content.addView(result);
        EditText notes = new EditText(activity);
        notes.setHint(R.string.public_report_notes);
        notes.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE
                | android.text.InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        notes.setMinLines(3);
        notes.setMaxLines(6);
        notes.setFilters(new InputFilter[]{new InputFilter.LengthFilter(1200)});
        content.addView(notes);
        CheckBox consent = new CheckBox(activity);
        consent.setText(R.string.public_report_consent);
        content.addView(consent);
        TextView privacy = new TextView(activity);
        privacy.setText(R.string.public_report_privacy);
        privacy.setPadding(0, padding / 2, 0, padding / 2);
        privacy.setOnClickListener(view -> open(activity, "https://lsx45.app/privacy/#9-optional-game-compatibility-reports"));
        content.addView(privacy);
        ScrollView scroll = new ScrollView(activity);
        scroll.addView(content);
        AlertDialog dialog = new AlertDialog.Builder(activity)
                .setTitle(R.string.public_report_title).setView(scroll)
                .setPositiveButton(R.string.public_report_send, null)
                .setNegativeButton(android.R.string.cancel, null).create();
        dialog.setOnShowListener(ignored -> dialog.getButton(AlertDialog.BUTTON_POSITIVE)
                .setOnClickListener(view -> {
                    String comment = notes.getText().toString().trim();
                    int index = result.getSelectedItemPosition();
                    if (index <= 0 || index >= RESULTS.length || comment.length() < 10 || !consent.isChecked()) {
                        notes.setError(activity.getString(R.string.public_report_required));
                        return;
                    }
                    JSONObject body = new JSONObject();
                    try {
                        body.put("gameTitle", title).put("titleId", titleId)
                                .put("platform", platform.toUpperCase(java.util.Locale.ROOT))
                                .put("device", device).put("androidVersion", Build.VERSION.RELEASE)
                                .put("appVersion", version).put("result", RESULTS[index])
                                .put("notes", comment).put("publicConsent", true);
                    } catch (org.json.JSONException error) {
                        notes.setError(activity.getString(R.string.public_report_failed));
                        return;
                    }
                    dialog.setCancelable(false);
                    result.setEnabled(false);
                    notes.setEnabled(false);
                    consent.setEnabled(false);
                    dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
                    dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(false);
                    dialog.getButton(AlertDialog.BUTTON_POSITIVE).setText(R.string.public_report_sending);
                    NETWORK.execute(() -> {
                        try {
                            JSONObject response = post(body);
                            String id = response.getJSONObject("report").getString("id");
                            String key = response.getString("deleteToken");
                            if (!id.matches("[0-9]{13}-[a-f0-9-]{36}") || !key.matches("[a-f0-9]{64}")) {
                                throw new IOException("Invalid receipt");
                            }
                            activity.getApplicationContext().getSharedPreferences("lsx4_public_report_receipts", Context.MODE_PRIVATE)
                                    .edit().putString(id, key).apply();
                            activity.runOnUiThread(() -> {
                                if (activity.isFinishing() || activity.isDestroyed()) return;
                                dialog.dismiss();
                                onSent.accept(RESULTS[index]);
                                new AlertDialog.Builder(activity).setTitle(R.string.public_report_sent)
                                        .setMessage(R.string.public_report_sent_note)
                                        .setPositiveButton(R.string.public_report_view, (d, which) -> open(activity, REPORTS_URL))
                                        .setNeutralButton(R.string.public_report_copy_key, (d, which) -> {
                                            ClipboardManager clipboard = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
                                            clipboard.setPrimaryClip(ClipData.newPlainText("Private report removal key", id + "\n" + key));
                                        }).setNegativeButton(android.R.string.ok, null).show();
                            });
                        } catch (Exception error) {
                            activity.runOnUiThread(() -> {
                                if (activity.isFinishing() || activity.isDestroyed()) return;
                                dialog.setCancelable(true);
                                result.setEnabled(true);
                                notes.setEnabled(true);
                                consent.setEnabled(true);
                                dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(true);
                                dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(true);
                                dialog.getButton(AlertDialog.BUTTON_POSITIVE).setText(R.string.public_report_send);
                                notes.setError(activity.getString(R.string.public_report_failed));
                            });
                        }
                    });
                }));
        dialog.show();
    }

    private static JSONObject post(JSONObject body) throws Exception {
        byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
        if (bytes.length > 8192) throw new IOException("Report too large");
        HttpURLConnection connection = (HttpURLConnection) new URL(ENDPOINT).openConnection();
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(10000);
            connection.setReadTimeout(15000);
            connection.setRequestMethod("POST");
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            connection.setRequestProperty("Origin", "https://lsx45.app");
            connection.setFixedLengthStreamingMode(bytes.length);
            connection.setDoOutput(true);
            try (java.io.OutputStream output = connection.getOutputStream()) { output.write(bytes); }
            if (connection.getResponseCode() != 201) throw new IOException("Report not accepted");
            try (InputStream input = connection.getInputStream(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[2048];
                for (int count; (count = input.read(buffer)) != -1;) {
                    if (output.size() + count > 16384) throw new IOException("Response too large");
                    output.write(buffer, 0, count);
                }
                return new JSONObject(output.toString("UTF-8"));
            }
        } finally { connection.disconnect(); }
    }

    private static void open(Activity activity, String url) {
        WebLink.open(activity, Uri.parse(url));
    }
}

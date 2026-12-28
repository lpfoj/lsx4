package app.lsx4.android;

import android.content.Context;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

public final class CommunityMembersActivity extends UiActivity {
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final LinkedHashMap<String, CommunityMemberPage.Member> users = new LinkedHashMap<>();
    private final CommunityMembersRepository repository = new CommunityMembersRepository();
    private DeviceInfoBackground backdrop;
    private MenuSoundEngine sounds;
    private EditText search;
    private LinearLayout records;
    private ProgressBar progress;
    private TextView status, more, retry;
    private Future<?> pending;
    private String cursor;
    private int generation;
    private boolean active, loaded;
    @Override protected void attachBaseContext(Context base) { super.attachBaseContext(AppLocale.wrap(base)); }
    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved); UiChrome.preparePortraitWindow(this); UiOrientation.apply(this);
        FrameLayout scene = new FrameLayout(this);
        backdrop = new DeviceInfoBackground(this);
        backdrop.setTheme(getSharedPreferences("lsx4_library_layout", 0).getInt("launcher_home_theme_v1", 0));
        scene.addView(backdrop, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout root = new LinearLayout(this); root.setOrientation(LinearLayout.VERTICAL);
        UiChrome.applyInsets(root, dp(20), dp(14), dp(20), dp(16));
        UiCompactLayout.watch(root);
        LinearLayout header = new LinearLayout(this); header.setGravity(Gravity.CENTER_VERTICAL);
        TextView back = text("‹ " + getString(R.string.back), 16, 0xffb9d8ff);
        back.setMinHeight(dp(48)); back.setGravity(Gravity.CENTER_VERTICAL); back.setOnClickListener(v -> finish()); header.addView(back);
        TextView title = text(getString(R.string.members_title), 21, 0xfff4f6fa);
        title.setPadding(dp(16), 0, 0, 0); title.setTypeface(null, android.graphics.Typeface.BOLD);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1)); root.addView(header);
        search = new EditText(this); search.setSingleLine(true); search.setTextSize(15);
        search.setHint(R.string.members_search); search.setTextColor(0xfff4f6fa); search.setHintTextColor(0xffa8b7ca);
        search.setPadding(dp(14), dp(12), dp(14), dp(12)); search.setBackground(backdrop.glass(search, 12));
        root.addView(search, new LinearLayout.LayoutParams(-1, -2));
        progress = new ProgressBar(this); progress.setContentDescription(getString(R.string.recognition_refreshing));
        LinearLayout.LayoutParams spinner = new LinearLayout.LayoutParams(dp(28), dp(28)); spinner.gravity = Gravity.CENTER_HORIZONTAL;
        spinner.setMargins(0, dp(12), 0, dp(8)); root.addView(progress, spinner);
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true);
        LinearLayout page = new LinearLayout(this); page.setOrientation(LinearLayout.VERTICAL); page.setPadding(0, dp(8), 0, dp(20));
        records = new LinearLayout(this); records.setOrientation(LinearLayout.VERTICAL); page.addView(records);
        status = text("", 16, 0xffb8c6d6); status.setPadding(0, dp(20), 0, dp(12)); page.addView(status);
        retry = text(getString(R.string.thanks_retry), 16, 0xffb9d8ff); retry.setMinHeight(dp(48));
        retry.setVisibility(View.GONE); retry.setOnClickListener(v -> load(false)); page.addView(retry);
        more = text(getString(R.string.members_more), 16, 0xffb9d8ff); more.setMinHeight(dp(48));
        more.setVisibility(View.GONE); more.setOnClickListener(v -> load(true)); page.addView(more);
        scroll.addView(page); root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1)); scene.addView(root); setContentView(scene);
        search.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) { }
            public void onTextChanged(CharSequence s, int start, int before, int count) { render(); }
            public void afterTextChanged(Editable value) { }
        });
        sounds = new MenuSoundEngine(this, getSharedPreferences("lsx4_library_layout", 0), true, null);
    }
    private void render() {
        records.removeAllViews();
        String query = search.getText().toString().trim().toLowerCase(Locale.ROOT);
        for (CommunityMemberPage.Member user : users.values()) {
            if (!user.username.toLowerCase(Locale.ROOT).contains(query)) continue;
            LinearLayout card = new LinearLayout(this); card.setGravity(Gravity.CENTER_VERTICAL);
            card.setPadding(dp(14), dp(14), dp(14), dp(14)); card.setBackground(backdrop.glass(card, 16));
            LinearLayout icons = new LinearLayout(this); icons.setGravity(Gravity.CENTER_VERTICAL);
            java.util.List<String> displayed = user.platforms.isEmpty() ? java.util.Collections.singletonList("unknown") : user.platforms;
            for (String platform : displayed) {
                ImageView icon = new ImageView(this); String label = getString(platformLabel(platform));
                icon.setImageResource("android".equals(platform) ? R.drawable.ic_member_android
                        : "unknown".equals(platform) ? R.drawable.ic_members : R.drawable.ic_member_apple);
                icon.setContentDescription(label);
                LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(dp(26), dp(30));
                params.setMargins(0, 0, dp(6), 0); icons.addView(icon, params);
            }
            LinearLayout.LayoutParams iconParams = new LinearLayout.LayoutParams(-2, -2);
            iconParams.setMargins(0, 0, dp(8), 0); card.addView(icons, iconParams);
            LinearLayout labels = new LinearLayout(this); labels.setOrientation(LinearLayout.VERTICAL);
            TextView name = text(user.username + (user.supporter ? "  ♛" : ""), 17, user.supporter ? 0xffffd47a : 0xfff4f6fa);
            name.setTypeface(null, android.graphics.Typeface.BOLD); labels.addView(name);
            String description = user.reports > 0 ? getString(R.string.members_reports, user.reports) : "";
            if (!description.isEmpty()) {
                TextView detail = text(description, 12, 0xffb8c6d6);
                detail.setPadding(0, dp(4), 0, 0); labels.addView(detail);
            }
            card.addView(labels, new LinearLayout.LayoutParams(0, -2, 1));
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2); params.setMargins(0, 0, 0, dp(10)); records.addView(card, params);
        }
        if (loaded) {
            int message = users.isEmpty() ? R.string.members_empty
                    : records.getChildCount() == 0 ? R.string.members_no_matches : 0;
            status.setText(message == 0 ? "" : getString(message));
            status.setVisibility(message == 0 ? View.GONE : View.VISIBLE);
        }
        more.setVisibility(cursor == null ? View.GONE : View.VISIBLE);
    }
    private void load(boolean next) {
        if (!active || pending != null && !pending.isDone() || next && cursor == null) return;
        final String requested = next ? cursor : null; final int token = ++generation;
        progress.setVisibility(View.VISIBLE); retry.setVisibility(View.GONE); status.setText(""); more.setVisibility(View.GONE);
        pending = worker.submit(() -> {
            CommunityMemberPage result = null;
            try { result = repository.page(requested); } catch (Exception unavailable) { }
            final CommunityMemberPage page = result;
            runOnUiThread(() -> {
                if (!active || token != generation || isFinishing()) return;
                progress.setVisibility(View.GONE);
                if (page == null) { status.setText(R.string.thanks_refresh_failed); status.setVisibility(View.VISIBLE); retry.setVisibility(View.VISIBLE); more.setVisibility(cursor == null ? View.GONE : View.VISIBLE); return; }
                if (!next) users.clear();
                for (CommunityMemberPage.Member user : page.users) users.put(user.id, user);
                cursor = page.cursor; loaded = true; render();
            });
        });
    }
    private int platformLabel(String platform) {
        switch (platform) {
            case "android": return R.string.members_android;
            case "ios": return R.string.members_ios;
            case "macos": return R.string.members_macos;
            default: return R.string.members_unknown;
        }
    }
    @Override protected void onResume() { super.onResume(); active = true; UiOrientation.apply(this); backdrop.setActive(true); sounds.setAmbientActive(true); load(false); }
    @Override protected void onPause() {
        active = false; generation++; backdrop.setActive(false); sounds.setAmbientActive(false);
        if (pending != null) pending.cancel(true); pending = null; super.onPause();
    }
    @Override protected void onDestroy() { worker.shutdownNow(); sounds.release(); super.onDestroy(); }
    private TextView text(String value, int size, int color) { TextView view = new TextView(this); view.setText(value); view.setTextSize(size); view.setTextColor(color); return view; }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}

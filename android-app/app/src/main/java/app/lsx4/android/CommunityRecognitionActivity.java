package app.lsx4.android;

import android.content.Context;
import android.net.Uri;
import android.os.Bundle;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.method.LinkMovementMethod;
import android.text.style.URLSpan;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;

public final class CommunityRecognitionActivity extends UiActivity {
    static final String EXTRA_ADDITIONAL_INFORMATION = "additional_information";
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private CommunityRecognitionRepository repository;
    private CommunityRecognitionFeed feed;
    private DeviceInfoBackground backdrop;
    private MenuSoundEngine sounds;
    private LinearLayout records;
    private ProgressBar progress;
    private TextView error, retry;
    private boolean active;
    private int generation;
    private Future<?> pending;
    private boolean additionalInformation;
    private GoldWelcomeDialog goldWelcomeDialog;

    @Override protected void attachBaseContext(Context base) { super.attachBaseContext(AppLocale.wrap(base)); }
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        UiChrome.preparePortraitWindow(this);
        UiOrientation.apply(this);
        additionalInformation = getIntent().getBooleanExtra(EXTRA_ADDITIONAL_INFORMATION, false);
        repository = new CommunityRecognitionRepository(this, additionalInformation
                ? CommunityRecognitionFeed.Kind.ADDITIONAL_INFORMATION : CommunityRecognitionFeed.Kind.THANKS);
        feed = repository.cached();
        setContentView(buildScreen());
        sounds = new MenuSoundEngine(this, getSharedPreferences("lsx4_library_layout", 0));
        render();
    }
    private View buildScreen() {
        FrameLayout scene = new FrameLayout(this);
        backdrop = new DeviceInfoBackground(this);
        backdrop.setTheme(getSharedPreferences("lsx4_library_layout", 0).getInt("launcher_home_theme_v1", 0));
        scene.addView(backdrop, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout root = new LinearLayout(this); root.setOrientation(LinearLayout.VERTICAL);
        UiChrome.applyInsets(root, dp(20), dp(14), dp(20), dp(16));
        UiCompactLayout.watch(root);
        LinearLayout header = new LinearLayout(this); header.setGravity(Gravity.CENTER_VERTICAL);
        TextView back = text("‹ " + getString(R.string.back), 16, 0xffb9d8ff);
        back.setMinHeight(dp(48)); back.setGravity(Gravity.CENTER_VERTICAL); back.setOnClickListener(v -> finish());
        header.addView(back);
        TextView title = text(getString(additionalInformation ? R.string.bloggers_title : R.string.thanks_title), 21, 0xfff4f6fa);
        title.setTypeface(null, android.graphics.Typeface.BOLD); title.setPadding(dp(16), 0, 0, 0);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        root.addView(header);
        ScrollView scroll = new ScrollView(this); scroll.setFillViewport(true);
        LinearLayout page = new LinearLayout(this); page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(4), dp(20), dp(4), dp(20));
        TextView intro = text(getString(additionalInformation ? R.string.bloggers_intro : R.string.thanks_intro), 16, 0xffedf1f6);
        if (!additionalInformation) {
            SpannableString linked = new SpannableString(intro.getText());
            int offset = linked.toString().indexOf("ko-fi.com/lsx");
            if (offset >= 0) linked.setSpan(new URLSpan("https://ko-fi.com/lsx"), offset, offset + "ko-fi.com/lsx".length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            intro.setText(linked); intro.setMovementMethod(LinkMovementMethod.getInstance()); intro.setLinkTextColor(0xff9dceff);
        }
        page.addView(intro);
        if (!additionalInformation && GoldFeatures.available()) {
            TextView addNickname = text(getString(R.string.gold_welcome_open), 15, 0xffe6bf69);
            addNickname.setMinHeight(dp(48));
            addNickname.setGravity(Gravity.CENTER_VERTICAL);
            addNickname.setOnClickListener(v -> goldWelcomeDialog = GoldWelcomeDialog.open(this));
            page.addView(addNickname);
        }
        progress = new ProgressBar(this); progress.setContentDescription(getString(R.string.recognition_refreshing));
        LinearLayout.LayoutParams spinner = new LinearLayout.LayoutParams(dp(28), dp(28));
        spinner.gravity = Gravity.CENTER_HORIZONTAL; spinner.setMargins(0, dp(16), 0, dp(8)); page.addView(progress, spinner);
        records = new LinearLayout(this); records.setOrientation(LinearLayout.VERTICAL);
        page.addView(records, new LinearLayout.LayoutParams(-1, -2));
        error = text(getString(R.string.thanks_refresh_failed), 13, 0xffcbd3de); error.setVisibility(View.GONE); page.addView(error);
        retry = text(getString(R.string.thanks_retry), 16, 0xffa9d3ff); retry.setMinHeight(dp(48));
        retry.setGravity(Gravity.CENTER_VERTICAL); retry.setVisibility(View.GONE); retry.setOnClickListener(v -> refresh()); page.addView(retry);

        android.widget.Space footerGap = new android.widget.Space(this);
        footerGap.setMinimumHeight(dp(40));
        page.addView(footerGap, new LinearLayout.LayoutParams(-1, 0, 1));
        LinearLayout footer = new LinearLayout(this); footer.setOrientation(LinearLayout.VERTICAL);
        TextView note = text(getString(additionalInformation ? R.string.bloggers_ios_note : R.string.thanks_ios_note), 13, 0xffa8b7ca);
        note.setPadding(0, dp(16), 0, dp(4)); footer.addView(note);
        page.addView(footer, new LinearLayout.LayoutParams(-1, -2));
        scroll.addView(page); root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        scene.addView(root);
        return scene;
    }
    private void render() {
        records.removeAllViews();
        if (feed == null) return;
        if (feed.people.isEmpty()) {
            TextView empty = text(getString(additionalInformation ? R.string.bloggers_empty : R.string.thanks_empty), 20, 0xffa8b7ca);
            empty.setGravity(Gravity.CENTER);
            empty.setMinHeight(dp(Math.max(96, getResources().getConfiguration().screenHeightDp * 3 / 10)));
            records.addView(empty); return;
        }
        String language = getResources().getConfiguration().getLocales().get(0).getLanguage();
        for (CommunityRecognitionFeed.Person person : feed.people) {
            LinearLayout card = new LinearLayout(this); card.setOrientation(LinearLayout.VERTICAL);
            card.setPadding(dp(16), dp(14), dp(16), dp(14));
            TextView name = text((additionalInformation ? "" : "♥  ") + person.name
                    + (person.url == null ? "" : "  ↗"), 17, additionalInformation ? 0xff9dceff : 0xffffb7d5);
            name.setTypeface(null, android.graphics.Typeface.BOLD); card.addView(name);
            if (person.url != null) {
                card.setOnClickListener(v -> WebLink.open(this, Uri.parse(person.url))); card.setFocusable(true);
            }
            String description = person.description(language);
            if (!description.isEmpty()) {
                TextView body = text(description, 14, 0xffc2d0df); body.setPadding(0, dp(8), 0, 0); card.addView(body);
            }
            card.setBackground(backdrop.glass(card, 18));
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
            params.setMargins(0, dp(12), 0, 0); records.addView(card, params);
        }
    }
    private void refresh() {
        if (!active || pending != null && !pending.isDone()) return;
        final int token = ++generation;
        progress.setVisibility(View.VISIBLE); error.setVisibility(View.GONE); retry.setVisibility(View.GONE);
        pending = worker.submit(() -> {
            CommunityRecognitionFeed next = null;
            try { next = repository.refresh(); } catch (Exception unavailable) { }
            final CommunityRecognitionFeed result = next;
            runOnUiThread(() -> {
                if (!active || token != generation || isFinishing()) return;
                progress.setVisibility(View.GONE);
                if (result != null) { feed = result; render(); }
                else { error.setVisibility(View.VISIBLE); retry.setVisibility(View.VISIBLE); }
            });
        });
    }
    @Override protected void onResume() {
        super.onResume(); active = true; UiOrientation.apply(this);
        backdrop.setActive(true); sounds.setAmbientActive(true); refresh();
    }
    @Override protected void onPause() {
        active = false; generation++; backdrop.setActive(false); sounds.setAmbientActive(false);
        if (pending != null) pending.cancel(true); pending = null;
        super.onPause();
    }
    @Override protected void onDestroy() {
        if (goldWelcomeDialog != null) goldWelcomeDialog.dispose();
        worker.shutdownNow(); sounds.release(); super.onDestroy();
    }
    private TextView text(String value, int size, int color) {
        TextView view = new TextView(this); view.setText(value); view.setTextSize(size); view.setTextColor(color); return view;
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}

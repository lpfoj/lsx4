package app.lsx4.android;

import android.app.Activity;
import android.app.Dialog;
import android.app.LocaleManager;
import android.content.Context;
import android.content.res.Configuration;
import android.content.res.Resources;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.LocaleList;
import android.text.Editable;
import android.text.InputFilter;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.ContextThemeWrapper;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;


final class GoldWelcomeDialog {
    private final Activity activity;
    private final Context context;
    private final Dialog dialog;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Runnable after;
    private final EditText nickname;
    private final Button send;
    private final TextView status;
    private final LinearLayout body, form;
    private final TextView message;
    private boolean sending, sent, disposed;

    static GoldWelcomeDialog maybeShow(Activity activity, Runnable after) {
        boolean seen = activity.getSharedPreferences("lsx4_gold_welcome", Context.MODE_PRIVATE)
                .getBoolean(GoldWelcomePolicy.SEEN, false);
        if (!GoldWelcomePolicy.shouldShow(GoldFeatures.available(), seen)) {
            after.run();
            return null;
        }
        return new GoldWelcomeDialog(activity, after);
    }

    static GoldWelcomeDialog open(Activity activity) {
        return GoldFeatures.available() ? new GoldWelcomeDialog(activity, () -> {}) : null;
    }

    private GoldWelcomeDialog(Activity activity, Runnable after) {
        this.activity = activity;
        this.after = after;
        context = systemLanguageContext(activity);
        dialog = new Dialog(context);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dialog.setCanceledOnTouchOutside(false);
        LinearLayout root = new LinearLayout(context);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(24), dp(24), dp(24), dp(16));
        root.setBackground(surface(0xff101a2a, 0xff7d6636, 24));

        LinearLayout header = new LinearLayout(context);
        header.setGravity(Gravity.CENTER_VERTICAL);
        ImageView icon = new ImageView(context);
        icon.setImageResource(activity.getApplicationInfo().icon);
        header.addView(icon, new LinearLayout.LayoutParams(dp(60), dp(60)));
        TextView title = text(R.string.gold_welcome_title, 21, 0xfff5e4b6);
        title.setTypeface(null, Typeface.BOLD);
        title.setPadding(dp(16), 0, 0, 0);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        root.addView(header);

        ScrollView scroll = new ScrollView(context);
        scroll.setFillViewport(false);
        body = new LinearLayout(context);
        body.setOrientation(LinearLayout.VERTICAL);
        message = text(R.string.gold_welcome_message, 15, 0xffd0d8e6);
        message.setLineSpacing(dp(3), 1);
        message.setPadding(0, dp(20), 0, dp(18));
        body.addView(message);
        form = new LinearLayout(context);
        form.setOrientation(LinearLayout.VERTICAL);
        body.addView(form);
        TextView label = text(R.string.gold_welcome_nickname, 13, 0xffb8c7dc);
        form.addView(label);
        nickname = new EditText(context);
        nickname.setId(View.generateViewId());
        nickname.setSingleLine(true);
        nickname.setTextSize(16);
        nickname.setTextColor(0xfff4f7fc);
        nickname.setHintTextColor(0xff8292aa);
        nickname.setHint(R.string.gold_welcome_hint);
        nickname.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS
                | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        nickname.setFilters(new InputFilter[]{new InputFilter.LengthFilter(80)});
        nickname.setPadding(dp(14), dp(12), dp(14), dp(12));
        nickname.setBackground(surface(0xff081220, 0xff384963, 12));
        LinearLayout.LayoutParams input = new LinearLayout.LayoutParams(-1, -2);
        input.setMargins(0, dp(8), 0, dp(10));
        form.addView(nickname, input);
        label.setLabelFor(nickname.getId());
        TextView note = text(R.string.gold_welcome_public_note, 12, 0xff91a4bf);
        note.setLineSpacing(dp(2), 1);
        form.addView(note);
        status = text(R.string.gold_welcome_sending, 13, 0xffb9d6ff);
        status.setPadding(0, dp(12), 0, 0);
        status.setVisibility(View.GONE);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        form.addView(status);
        scroll.addView(body);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));

        LinearLayout actions = new LinearLayout(context);
        actions.setGravity(Gravity.CENTER_VERTICAL);
        actions.setPadding(0, dp(20), 0, 0);
        send = button(R.string.gold_welcome_send, true);
        send.setVisibility(View.INVISIBLE);
        send.setOnClickListener(v -> submit());
        actions.addView(send, new LinearLayout.LayoutParams(-2, dp(48)));
        actions.addView(new View(context), new LinearLayout.LayoutParams(0, 1, 1));
        Button close = button(R.string.gold_welcome_close, false);
        close.setOnClickListener(v -> dialog.dismiss());
        actions.addView(close, new LinearLayout.LayoutParams(-2, dp(48)));
        root.addView(actions);
        nickname.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                if (!sending && !sent) status.setVisibility(View.GONE);
                updateSend();
            }
            public void afterTextChanged(Editable s) {}
        });
        dialog.setContentView(root);
        dialog.setOnDismissListener(ignored -> {
            worker.shutdownNow();
            if (!disposed && !activity.isFinishing() && !activity.isDestroyed()) after.run();
            disposed = true;
        });
        dialog.show();
        Window window = dialog.getWindow();
        if (window != null) {
            window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            window.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            window.setDimAmount(0.65f);
            window.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
                    | WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);
        }
        resize();

        activity.getSharedPreferences("lsx4_gold_welcome", Context.MODE_PRIVATE).edit()
                .putBoolean(GoldWelcomePolicy.SEEN, true).apply();
    }

    void resize() {
        Window window = dialog.getWindow();
        if (window == null) return;
        Configuration config = activity.getResources().getConfiguration();
        boolean landscape = config.orientation == Configuration.ORIENTATION_LANDSCAPE;
        body.setOrientation(landscape ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
        message.setLayoutParams(landscape ? new LinearLayout.LayoutParams(0, -2, 1)
                : new LinearLayout.LayoutParams(-1, -2));
        message.setPadding(0, dp(landscape ? 16 : 20), dp(landscape ? 24 : 0), dp(18));
        form.setLayoutParams(landscape ? new LinearLayout.LayoutParams(0, -2, 1)
                : new LinearLayout.LayoutParams(-1, -2));
        form.setPadding(0, dp(landscape ? 16 : 0), 0, 0);
        int width = Math.min(dp(landscape ? 760 : 480),
                activity.getResources().getDisplayMetrics().widthPixels - dp(32));
        int height = Math.min(dp(480), activity.getResources().getDisplayMetrics().heightPixels - dp(64));
        window.setLayout(Math.max(dp(240), width), Math.max(dp(220), height));
    }

    void dispose() { disposed = true; worker.shutdownNow(); dialog.dismiss(); }

    private void updateSend() {
        String name = GoldWelcomePolicy.nickname(nickname.getText().toString());
        send.setVisibility(name.isEmpty() || sent ? View.INVISIBLE : View.VISIBLE);
        send.setEnabled(!sending && GoldWelcomePolicy.validNickname(name));
        send.setAlpha(send.isEnabled() ? 1f : 0.45f);
    }

    private void submit() {
        String name = GoldWelcomePolicy.nickname(nickname.getText().toString());
        if (sending || sent || !GoldWelcomePolicy.validNickname(name)) return;
        sending = true;
        nickname.setEnabled(false);
        status.setText(R.string.gold_welcome_sending);
        status.setVisibility(View.VISIBLE);
        updateSend();
        Context app = activity.getApplicationContext();
        worker.execute(() -> {
            boolean accepted;
            try { GoldSupportRequest.send(app, name); accepted = true; }
            catch (Exception unavailable) { accepted = false; }
            final boolean success = accepted;
            activity.runOnUiThread(() -> {
                if (disposed || !dialog.isShowing() || activity.isDestroyed()) return;
                sending = false;
                sent = success;
                nickname.setEnabled(!success);
                status.setText(success ? R.string.gold_welcome_sent : R.string.gold_welcome_failed);
                updateSend();
            });
        });
    }

    private static Context systemLanguageContext(Activity activity) {
        LocaleList locales = Resources.getSystem().getConfiguration().getLocales();
        if (Build.VERSION.SDK_INT >= 33) {
            LocaleManager manager = activity.getSystemService(LocaleManager.class);
            if (manager != null) {
                try { locales = manager.getSystemLocales(); }
                catch (RuntimeException unavailable) {                                          }
            }
        }
        String[] tags = new String[locales == null ? 0 : locales.size()];
        for (int i = 0; i < tags.length; i++) tags[i] = locales.get(i).toLanguageTag();
        Configuration config = new Configuration();
        Locale locale = Locale.forLanguageTag(GoldWelcomePolicy.language(tags));
        config.setLocale(locale);
        config.setLocales(new LocaleList(locale));
        ContextThemeWrapper wrapped = new ContextThemeWrapper(activity, android.R.style.Theme_Material_Dialog_NoActionBar);
        wrapped.applyOverrideConfiguration(config);
        return wrapped;
    }

    private TextView text(int resource, int size, int color) {
        TextView view = new TextView(context);
        view.setText(resource); view.setTextSize(size); view.setTextColor(color);
        return view;
    }
    private Button button(int resource, boolean primary) {
        Button view = new Button(context);
        view.setText(resource); view.setAllCaps(false); view.setTextSize(14);
        view.setTextColor(primary ? 0xff152035 : 0xffd8e2f0);
        view.setMinWidth(dp(100)); view.setMinimumHeight(dp(48));
        view.setPadding(dp(20), 0, dp(20), 0);
        view.setBackground(surface(primary ? 0xffe6bf69 : 0xff18263a,
                primary ? 0xffedcf92 : 0xff40516c, 12));
        return view;
    }
    private GradientDrawable surface(int fill, int stroke, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(fill); shape.setCornerRadius(dp(radius)); shape.setStroke(dp(1), stroke);
        return shape;
    }
    private int dp(int value) { return Math.round(value * activity.getResources().getDisplayMetrics().density); }
}

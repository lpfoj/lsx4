package app.lsx4.android;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.view.Gravity;
import android.view.Window;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;


final class GoldPromotionDialog {
    private final Activity activity;
    private final Dialog dialog;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private boolean disposed;
    static GoldPromotionDialog open(Activity activity) {
        return GoldOffer.visible(BuildConfig.APPLICATION_ID) ? new GoldPromotionDialog(activity) : null;
    }
    private GoldPromotionDialog(Activity activity) {
        this.activity = activity;
        dialog = new Dialog(activity);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout root = new LinearLayout(activity); root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(24), dp(24), dp(24), dp(18));
        root.setBackground(surface(0xff101a2a, 0xff7d6636, 24));
        LinearLayout header = new LinearLayout(activity); header.setGravity(Gravity.CENTER_VERTICAL);
        ImageView icon = new ImageView(activity); icon.setImageResource(R.drawable.gold_promo_icon);
        icon.setImportantForAccessibility(android.view.View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        header.addView(icon, new LinearLayout.LayoutParams(dp(60), dp(60)));
        TextView title = text(activity.getString(R.string.gold_promo_title), 20, 0xfff5e4b6);
        title.setTypeface(null, Typeface.BOLD); title.setPadding(dp(16), 0, 0, 0);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1)); root.addView(header);
        ScrollView scroll = new ScrollView(activity);
        LinearLayout body = new LinearLayout(activity); body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(0, dp(14), 0, dp(4));
        body.addView(benefit(activity.getString(R.string.gold_promo_thanks)));
        body.addView(benefit(activity.getString(R.string.gold_promo_updates)));
        TextView themes = benefit(activity.getResources().getQuantityString(R.plurals.gold_promo_themes,
                GoldOffer.cached(activity), GoldOffer.cached(activity)));
        body.addView(themes);
        body.addView(benefit(activity.getString(R.string.gold_promo_platforms)));
        scroll.addView(body); root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        LinearLayout actions = new LinearLayout(activity); actions.setGravity(Gravity.CENTER_VERTICAL);
        actions.setPadding(0, dp(16), 0, 0);
        Button get = button(R.string.gold_promo_get, true);
        get.setOnClickListener(v -> WebLink.open(activity, Uri.parse(GoldOffer.PLAY_URL)));
        actions.addView(get, new LinearLayout.LayoutParams(0, dp(48), 1));
        android.view.View gap = new android.view.View(activity);
        actions.addView(gap, new LinearLayout.LayoutParams(dp(12), 1));
        Button close = button(R.string.gold_welcome_close, false);
        close.setOnClickListener(v -> dialog.dismiss());
        actions.addView(close, new LinearLayout.LayoutParams(0, dp(48), 1)); root.addView(actions);
        dialog.setContentView(root);
        dialog.setOnDismissListener(ignored -> { disposed = true; worker.shutdownNow(); });
        dialog.show();
        if (dialog.getWindow() != null) {
            dialog.getWindow().setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            dialog.getWindow().setDimAmount(.65f);
        }
        resize();
        worker.execute(() -> {
            try {
                int count = GoldOffer.refresh(activity.getApplicationContext());
                activity.runOnUiThread(() -> {
                    if (!disposed && dialog.isShowing() && !activity.isDestroyed())
                        themes.setText(activity.getResources().getQuantityString(R.plurals.gold_promo_themes, count, count));
                });
            } catch (Exception unavailable) {                                                        }
        });
    }
    void resize() {
        if (dialog.getWindow() == null) return;
        android.util.DisplayMetrics display = activity.getResources().getDisplayMetrics();
        int width = Math.min(dp(620), display.widthPixels - dp(32));
        int height = Math.min(dp(520), display.heightPixels - dp(56));
        dialog.getWindow().setLayout(Math.max(dp(240), width), Math.max(dp(200), height));
    }
    void dispose() { disposed = true; worker.shutdownNow(); dialog.dismiss(); }
    private TextView benefit(String value) {
        TextView view = text("•  " + value, 15, 0xffd0d8e6);
        view.setPadding(0, dp(10), 0, dp(8)); view.setLineSpacing(dp(3), 1); return view;
    }
    private TextView text(String value, int size, int color) {
        TextView view = new TextView(activity); view.setText(value); view.setTextSize(size);
        view.setTextColor(color); return view;
    }
    private Button button(int resource, boolean primary) {
        Button view = new Button(activity); view.setText(resource); view.setAllCaps(false);
        view.setTextSize(14); view.setMinWidth(0); view.setPadding(dp(10), 0, dp(10), 0);
        view.setTextColor(primary ? 0xff152035 : 0xffd8e2f0);
        view.setBackground(surface(primary ? 0xffe6bf69 : 0xff18263a,
                primary ? 0xffedcf92 : 0xff40516c, 12)); return view;
    }
    private GradientDrawable surface(int fill, int stroke, int radius) {
        GradientDrawable shape = new GradientDrawable(); shape.setColor(fill);
        shape.setCornerRadius(dp(radius)); shape.setStroke(dp(1), stroke); return shape;
    }
    private int dp(int value) { return Math.round(value * activity.getResources().getDisplayMetrics().density); }
}

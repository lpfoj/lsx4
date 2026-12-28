package app.lsx4.android;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;


final class GoldPromotionView extends LinearLayout {
    private final GradientDrawable surface = new GradientDrawable();
    private ValueAnimator pulse;
    private boolean animated;
    GoldPromotionView(Context context, Runnable open) {
        super(context); setGravity(Gravity.CENTER_VERTICAL);
        setPadding(dp(10), dp(5), dp(12), dp(5));
        surface.setColor(0xf0182030); surface.setCornerRadius(dp(12));
        surface.setStroke(dp(1), 0xff8e713b); setBackground(surface);
        ImageView icon = new ImageView(context); icon.setImageResource(R.drawable.gold_promo_icon);
        icon.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        addView(icon, new LayoutParams(dp(34), dp(34)));
        TextView title = new TextView(context); title.setText(R.string.gold_promo_row);
        title.setTextSize(14); title.setTextColor(0xfff3d99f); title.setTypeface(null, Typeface.BOLD);
        title.setMaxLines(2); title.setPadding(dp(12), 0, dp(8), 0);
        addView(title, new LayoutParams(0, -2, 1));
        TextView arrow = new TextView(context); arrow.setText("›"); arrow.setTextSize(22);
        arrow.setTextColor(0xffe6bf69); arrow.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        addView(arrow); setMinimumHeight(dp(48)); setClickable(true); setFocusable(true);
        setContentDescription(context.getString(R.string.gold_promo_row)); setOnClickListener(v -> open.run());
    }
    @Override protected void onAttachedToWindow() { super.onAttachedToWindow(); startPulse(); }
    @Override protected void onWindowVisibilityChanged(int visibility) {
        super.onWindowVisibilityChanged(visibility);
        if (visibility == VISIBLE) startPulse(); else stopPulse();
    }
    private void startPulse() {
        if (surface == null || animated || !isAttachedToWindow() || getWindowVisibility() != VISIBLE
                || !ValueAnimator.areAnimatorsEnabled() || !UiSkin.effects(getContext())) return;
        animated = true;
        pulse = ValueAnimator.ofFloat(0, 1, 0); pulse.setDuration(4400); pulse.setRepeatCount(2);
        pulse.addUpdateListener(value -> {
            float part = (float) value.getAnimatedValue();
            surface.setStroke(dp(1), Color.rgb((int)(142 + 30 * part), (int)(113 + 23 * part), (int)(59 + 15 * part)));
        });
        pulse.start();
    }
    private void stopPulse() { if (pulse != null) { pulse.cancel(); pulse = null; } }
    @Override protected void onDetachedFromWindow() { stopPulse(); super.onDetachedFromWindow(); }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}

package app.lsx4.android;

import android.content.Context;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;


final class SettingsFieldRow extends LinearLayout {
    private final TextView caption;
    private final View control;
    private boolean inline;
    private boolean compactCaption;

    SettingsFieldRow compactCaption() { compactCaption = true; return this; }

    SettingsFieldRow(Context context, TextView caption, View control) {
        super(context);
        this.caption = caption; this.control = control;
        setTag("ui:field"); setOrientation(VERTICAL); setGravity(Gravity.CENTER_VERTICAL);
        setPadding(dp(14), dp(10), dp(14), dp(10));
        GradientDrawable gap = new GradientDrawable(); gap.setColor(Color.TRANSPARENT);
        gap.setSize(dp(16), dp(4)); setDividerDrawable(gap); setShowDividers(SHOW_DIVIDER_MIDDLE);
        addView(caption, new LayoutParams(-1, -2));
        addView(control, new LayoutParams(-1, -2));
        control.setMinimumHeight(Math.max(control.getMinimumHeight(), dp(48)));
        if (control.getId() == View.NO_ID) control.setId(View.generateViewId());
        caption.setLabelFor(control.getId());
    }

    @Override protected void onMeasure(int widthSpec, int heightSpec) {
        int width = Math.round(MeasureSpec.getSize(widthSpec) / getResources().getDisplayMetrics().density);
        boolean next = SettingsFieldPolicy.inline(width) || compactCaption && width >= 280;
        if (inline != next) {
            inline = next; setOrientation(inline ? HORIZONTAL : VERTICAL);
            caption.setLayoutParams(inline ? new LayoutParams(0, -2, .42f) : new LayoutParams(-1, -2));
            control.setLayoutParams(inline ? new LayoutParams(0, -2, .58f) : new LayoutParams(-1, -2));
        }
        super.onMeasure(widthSpec, heightSpec);
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}

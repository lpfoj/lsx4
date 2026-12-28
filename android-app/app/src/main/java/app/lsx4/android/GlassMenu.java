package app.lsx4.android;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.content.res.ColorStateList;
import android.os.Build;
import android.view.Gravity;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.PopupMenu;
import android.widget.ScrollView;
import android.widget.TextView;


final class GlassMenu {
    private final Activity activity;
    private final View anchor;
    private final Menu menu;
    private final String title;
    private PopupMenu.OnMenuItemClickListener listener;
    private Dialog dialog;

    GlassMenu(Activity activity, View anchor, int title) {
        this.activity = activity;
        this.anchor = anchor;
        this.title = activity.getString(title);
        menu = new PopupMenu(activity, anchor).getMenu();
    }

    Menu getMenu() { return menu; }
    void setOnMenuItemClickListener(PopupMenu.OnMenuItemClickListener value) { listener = value; }
    void dismiss() { if (dialog != null) dialog.dismiss(); }

    void show() {
        dialog = new Dialog(activity, R.style.GlassMenuTheme);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout body = new LinearLayout(activity);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(8), dp(8), dp(8), dp(8));
        TextView heading = text(title, 13, 0xffa8c7ed);
        heading.setPadding(dp(16), dp(10), dp(16), dp(12));
        body.addView(heading);
        for (int index = 0; index < menu.size(); index++) {
            MenuItem item = menu.getItem(index);
            TextView row = text(item.getTitle().toString(), 14, Color.WHITE);
            row.setId(item.getItemId());
            row.setMinimumHeight(dp(48));
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(16), dp(10), dp(12), dp(10));
            row.setCompoundDrawablePadding(dp(16));
            GradientDrawable mark = new GradientDrawable();
            mark.setShape(GradientDrawable.OVAL);
            mark.setSize(dp(8), dp(8));
            mark.setColor(item.isChecked() ? 0xff9fcaff : 0x337e9abc);
            mark.setBounds(0, 0, dp(8), dp(8));
            row.setCompoundDrawables(null, null, mark, null);
            GradientDrawable selected = surface(item.isChecked() ? 0x305c98dc : 0x00000000, 12);
            row.setBackground(new RippleDrawable(ColorStateList.valueOf(0x4079b6ff), selected, null));
            row.setFocusable(true);
            row.setContentDescription(item.getTitle());
            row.setAccessibilityDelegate(new View.AccessibilityDelegate() {
                @Override public void onInitializeAccessibilityNodeInfo(View host,
                        android.view.accessibility.AccessibilityNodeInfo info) {
                    super.onInitializeAccessibilityNodeInfo(host, info);
                    info.setCheckable(item.isCheckable());
                    info.setChecked(item.isChecked());
                }
            });
            row.setOnClickListener(v -> {
                dialog.dismiss();
                if (listener != null) listener.onMenuItemClick(item);
            });
            body.addView(row, new LinearLayout.LayoutParams(-1, -2));
        }
        ScrollView scroll = new ScrollView(activity);
        scroll.setFillViewport(false);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.addView(body);
        dialog.setContentView(scroll);
        Window window = dialog.getWindow();
        if (window == null) return;
        window.clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        window.clearFlags(WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL);
        window.getDecorView().setElevation(dp(20));
        window.getDecorView().setClipToOutline(true);
        dialog.setCanceledOnTouchOutside(true);
        WindowManager manager = activity.getSystemService(WindowManager.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && manager != null) {
            java.util.function.Consumer<Boolean> blurListener = enabled -> {
                window.setBackgroundDrawable(surface(enabled ? 0x99141e30 : 0xe11a2435, 22));
                window.setBackgroundBlurRadius(enabled ? dp(28) : 0);
            };
            manager.addCrossWindowBlurEnabledListener(activity.getMainExecutor(), blurListener);
            blurListener.accept(manager.isCrossWindowBlurEnabled());
            dialog.setOnDismissListener(d -> manager.removeCrossWindowBlurEnabledListener(blurListener));
        } else {
            window.setBackgroundDrawable(surface(0xe11a2435, 22));
        }
        View decor = activity.getWindow().getDecorView();
        int width = Math.min(dp(304), Math.max(dp(160), decor.getWidth() - dp(32)));
        int maxHeight = Math.max(dp(96), decor.getHeight() - dp(40));
        body.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
        int height = Math.min(maxHeight, body.getMeasuredHeight());
        int[] location = new int[2], origin = new int[2];
        anchor.getLocationOnScreen(location);
        decor.getLocationOnScreen(origin);
        int x = Math.max(dp(16), Math.min(decor.getWidth() - width - dp(16),
                location[0] - origin[0] + anchor.getWidth() - width));
        int y = location[1] - origin[1] + anchor.getHeight() + dp(8);
        if (y + height > decor.getHeight() - dp(20)) y = location[1] - origin[1] - height - dp(8);
        y = Math.max(dp(20), Math.min(decor.getHeight() - height - dp(20), y));
        window.setGravity(Gravity.TOP | Gravity.LEFT);
        WindowManager.LayoutParams attributes = window.getAttributes();
        attributes.x = x;
        attributes.y = y;
        window.setAttributes(attributes);
        window.setLayout(width, height);
        dialog.show();
        window.setLayout(width, height);
    }

    private TextView text(String label, int size, int color) {
        TextView view = new TextView(activity);
        view.setText(label);
        view.setTextSize(size);
        view.setTextColor(color);
        return view;
    }

    private GradientDrawable surface(int color, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(dp(radius));
        shape.setStroke(dp(1), 0x337daada);
        return shape;
    }

    private int dp(int value) { return Math.round(value * activity.getResources().getDisplayMetrics().density); }
}

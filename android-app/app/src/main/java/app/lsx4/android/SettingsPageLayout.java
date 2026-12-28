package app.lsx4.android;

import android.content.Context;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import java.util.ArrayList;
import java.util.List;


final class SettingsPageLayout extends LinearLayout {
    private final List<View> original = new ArrayList<>();
    private final List<LayoutParams> originalParams = new ArrayList<>();
    private boolean columns;
    private boolean sidebarNavigation, layoutDirty;
    private CharSequence pageTitle;
    void setPageTitle(CharSequence title) { pageTitle = title; }
    CharSequence pageTitle() { return pageTitle; }
    SettingsPageLayout(Context context) { super(context); setOrientation(VERTICAL); }
    void freeze() {
        original.clear(); originalParams.clear();
        for (int index = 0; index < getChildCount(); index++) {
            View child = getChildAt(index); original.add(child);
            originalParams.add(new LayoutParams(child.getLayoutParams()));
        }
    }
    List<View> takeNavigation() {
        List<View> navigation = new ArrayList<>();
        for (View child : original) if (isNavigation(child)) navigation.add(child);
        return navigation;
    }
    void useSidebarNavigation(boolean value) {
        if (sidebarNavigation != value) { sidebarNavigation = value; layoutDirty = true; }
    }
    private static boolean isNavigation(View child) {
        return child.getTag() instanceof String && ((String) child.getTag()).startsWith("settings:");
    }
    void arrange(boolean compact) {
        if (compact == columns && !layoutDirty) return;
        columns = compact; layoutDirty = false;
        for (View child : original) {
            if (sidebarNavigation && isNavigation(child)) continue;
            if (child.getParent() instanceof ViewGroup) ((ViewGroup) child.getParent()).removeView(child);
        }
        removeAllViews();
        for (int index = 0; index < original.size(); index++) {
            View child = original.get(index);
            if (sidebarNavigation && isNavigation(child)) continue;
            LayoutParams params = new LayoutParams(originalParams.get(index));
            View next = index + 1 < original.size() ? original.get(index + 1) : null;
            if (compact && next != null && SettingsFieldPolicy.canPair(kind(child), kind(next),
                    child.getVisibility() != GONE, next.getVisibility() != GONE)) {
                LinearLayout row = new LinearLayout(getContext());
                row.setOrientation(HORIZONTAL); row.setBaselineAligned(false); row.setGravity(android.view.Gravity.TOP);
                addView(row, new LayoutParams(-1, -2));
                params.width = 0; params.weight = 1; row.addView(child, params);
                View gap = new View(getContext()); row.addView(gap, new LayoutParams(dp(12), 1));
                LayoutParams second = new LayoutParams(originalParams.get(++index));
                second.width = 0; second.weight = 1; row.addView(next, second);
            } else {
                addView(child, params);
            }
        }
    }
    private static String kind(View child) {
        if (child instanceof SettingsFieldRow) return "field";
        if (child instanceof android.widget.CheckBox) return "toggle";
        return child.getTag() instanceof String && ((String) child.getTag()).startsWith("settings:")
                ? "directory" : null;
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}

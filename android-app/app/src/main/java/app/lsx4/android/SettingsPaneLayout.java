package app.lsx4.android;

import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.HashMap;
import java.util.Map;
import java.util.ArrayList;
import java.util.List;
import java.util.WeakHashMap;


final class SettingsPaneLayout extends LinearLayout {
    private final ScrollView body;
    private final LinearLayout split;
    private final ScrollView navigationScroll;
    private final LinearLayout navigation;
    private final List<View> navigationRows = new ArrayList<>();
    private final TextView heading, scope;
    private final CharSequence rootTitle;
    private final boolean scoped;
    private final UiCompactLayout density = new UiCompactLayout();
    private final Map<String, Integer> positions = new HashMap<>();
    private LinearLayout content;
    private String current = "";
    private boolean compact;
    private Boolean narrowNavigation;
    private Boolean horizontalNavigation;
    private SettingsPageLayout directory;
    private DeviceInfoBackground backdrop;
    private final WeakHashMap<View, Boolean> glassCards = new WeakHashMap<>();

    SettingsPaneLayout(Context context, LinearLayout content, SettingsPageLayout directory,
                       CharSequence title, boolean scoped, Runnable back, Runnable general) {
        super(context);
        this.rootTitle = title; this.scoped = scoped;
        setOrientation(VERTICAL);
        LinearLayout bar = new LinearLayout(context); bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setBaselineAligned(false);
        TextView close = new TextView(context); close.setText("‹"); close.setTextSize(28);
        close.setTextColor(0xff9bc6ef); close.setGravity(Gravity.CENTER);
        close.setContentDescription(context.getString(R.string.back));
        close.setOnClickListener(view -> back.run());
        bar.addView(close, new LayoutParams(dp(48), dp(48)));
        heading = new TextView(context); heading.setTextSize(18); heading.setTextColor(0xfff4f7fa);
        heading.setMaxLines(2); heading.setEllipsize(android.text.TextUtils.TruncateAt.END);
        bar.addView(heading, new LayoutParams(0, -2, 1));
        scope = new TextView(context); scope.setTextSize(11); scope.setTextColor(0xffa9b8c9);
        scope.setMaxLines(2); scope.setEllipsize(android.text.TextUtils.TruncateAt.END);
        scope.setPadding(dp(12), 0, dp(8), 0);
        bar.addView(scope, new LayoutParams(dp(112), -2));
        addView(bar, new LayoutParams(-1, dp(48)));
        split = new LinearLayout(context); split.setOrientation(HORIZONTAL);
        split.setBaselineAligned(false);
        navigationScroll = new ScrollView(context);
        navigationScroll.setFillViewport(false); navigationScroll.setScrollBarSize(dp(2));
        navigationScroll.setClipToPadding(false); navigationScroll.setPadding(0, dp(6), 0, dp(4));
        navigation = new LinearLayout(context); navigation.setOrientation(VERTICAL);
        navigationScroll.addView(navigation, new ScrollView.LayoutParams(-1, -2));
        split.addView(navigationScroll, new LayoutParams(dp(104), -1));
        body = new ScrollView(context); body.setFillViewport(true); body.setClipToPadding(false);
        body.setScrollBarSize(dp(2));
        body.setScrollBarStyle(android.view.View.SCROLLBARS_OUTSIDE_OVERLAY);
        body.setScrollbarFadingEnabled(true);
        body.setPadding(dp(4), dp(6), dp(4), dp(4));
        LayoutParams detail = new LayoutParams(0, -1, 1f); detail.leftMargin = dp(10);
        split.addView(body, detail);
        addView(split, new LayoutParams(-1, 0, 1f));
        showPage(content, "");
        setNavigation(directory, general);
        UiChrome.applyInsets(this, dp(16), dp(6), dp(16), dp(10));
    }

    void setNavigation(SettingsPageLayout root, Runnable general) {
        navigation.removeAllViews(); navigationRows.clear();
        directory = root; horizontalNavigation = null; narrowNavigation = null;
        LinearLayout generalRow = new LinearLayout(getContext());
        generalRow.setTag("settings:root"); generalRow.setClickable(true); generalRow.setFocusable(true);
        generalRow.setContentDescription(getContext().getString(R.string.section_general));
        ImageView icon = new ImageView(getContext()); icon.setImageResource(R.drawable.ic_tune);
        icon.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        generalRow.addView(icon, new LayoutParams(dp(20), dp(20)));
        LinearLayout caption = new LinearLayout(getContext()); caption.setOrientation(VERTICAL);
        TextView name = new TextView(getContext()); name.setText(R.string.section_general);
        caption.addView(name, new LayoutParams(-1, -2));
        generalRow.addView(caption, new LayoutParams(0, -2, 1));
        generalRow.setOnClickListener(view -> general.run());
        List<View> entries = root.takeNavigation();
        boolean hasGeneralPage = false;
        for (View row : entries) if ("settings:general".equals(row.getTag())) hasGeneralPage = true;

        if (!hasGeneralPage) navigationRows.add(generalRow);
        navigationRows.addAll(entries);
        updateNavigation(); requestLayout();
    }

    private void configureNavigation(boolean horizontal) {
        if (horizontalNavigation != null && horizontalNavigation == horizontal) return;
        horizontalNavigation = horizontal;
        directory.useSidebarNavigation(horizontal);
        directory.arrange(compact);
        navigation.removeAllViews(); narrowNavigation = null;
        navigationScroll.setVisibility(horizontal ? VISIBLE : GONE);
        LayoutParams detail = (LayoutParams) body.getLayoutParams();
        detail.leftMargin = horizontal ? dp(10) : 0; body.setLayoutParams(detail);
        if (horizontal) {
            for (View row : navigationRows) {
                if (row.getParent() instanceof ViewGroup) ((ViewGroup) row.getParent()).removeView(row);
                LayoutParams params = new LayoutParams(-1, -2);
                params.setMargins(0, 0, 0, dp(6)); navigation.addView(row, params);
            }
        } else {

            for (int index = 0; index < navigationRows.size(); index++) {
                LinearLayout row = (LinearLayout) navigationRows.get(index);
                row.setOrientation(HORIZONTAL); row.setGravity(Gravity.CENTER_VERTICAL);
                row.setPadding(dp(16), dp(10), dp(14), dp(10)); row.setMinimumHeight(dp(52));
                LayoutParams icon = new LayoutParams(dp(22), dp(22)); icon.rightMargin = dp(14);
                row.getChildAt(0).setLayoutParams(icon);
                LinearLayout caption = (LinearLayout) row.getChildAt(1);
                caption.setLayoutParams(new LayoutParams(0, -2, 1));
                TextView name = (TextView) caption.getChildAt(0);
                name.setTextSize(16); name.setGravity(Gravity.START); name.setTextColor(0xffeef2f6);
                if (row.getChildCount() > 2) row.getChildAt(2).setVisibility(VISIBLE);
                row.setSelected(false);
            }
        }
        updateNavigation(); applyGlass(directory);
    }

    private void arrangeNavigation(boolean narrow) {
        if (narrowNavigation != null && narrowNavigation == narrow) return;
        narrowNavigation = narrow;
        for (View view : navigationRows) {
            LinearLayout row = (LinearLayout) view;
            row.setOrientation(narrow ? VERTICAL : HORIZONTAL);
            row.setGravity(narrow ? Gravity.CENTER : Gravity.CENTER_VERTICAL);
            row.setPadding(dp(8), dp(10), dp(8), dp(10)); row.setMinimumHeight(dp(narrow ? 64 : 48));
            row.setElevation(0);
            ImageView icon = (ImageView) row.getChildAt(0);
            LayoutParams image = new LayoutParams(dp(20), dp(20));
            image.rightMargin = narrow ? 0 : dp(10); image.bottomMargin = narrow ? dp(5) : 0;
            row.getChildAt(0).setLayoutParams(image);
            LinearLayout caption = (LinearLayout) row.getChildAt(1);
            caption.setLayoutParams(narrow ? new LayoutParams(-1, -2) : new LayoutParams(0, -2, 1));
            TextView name = (TextView) caption.getChildAt(0);
            name.setTextSize(narrow ? 12 : 14); name.setMaxLines(4);
            name.setGravity(narrow ? Gravity.CENTER : Gravity.START);
            name.setEllipsize(android.text.TextUtils.TruncateAt.END);
            if (row.getChildCount() > 2) row.getChildAt(2).setVisibility(GONE);
        }
    }

    private void updateNavigation() {
        if (!Boolean.TRUE.equals(horizontalNavigation)) return;
        for (View view : navigationRows) {
            boolean selected = ("settings:" + current).equals(view.getTag());
            view.setSelected(selected);
            GradientDrawable background = new GradientDrawable();
            background.setColor(selected ? 0xff20364e : 0xe6101b2b);
            background.setCornerRadius(dp(10));
            background.setStroke(dp(1), selected ? 0xff6094c0 : 0xff263547);
            if (backdrop == null) view.setBackground(background);
            else applyGlass(view);
            LinearLayout row = (LinearLayout) view;
            ((ImageView) row.getChildAt(0)).setColorFilter(selected ? 0xff9bd0ff : 0xff8dabc6);
            ((TextView) ((LinearLayout) row.getChildAt(1)).getChildAt(0))
                    .setTextColor(selected ? 0xffedf7ff : 0xffbac9d8);
        }
    }

    void showPage(LinearLayout page, String screen) {
        if (content != null) positions.put(current, body.getScrollY());
        body.removeAllViews(); content = page; current = screen;
        body.addView(page, new ScrollView.LayoutParams(-1, -2));
        CharSequence title = page instanceof SettingsPageLayout
                ? ((SettingsPageLayout) page).pageTitle() : rootTitle;
        heading.setText(title == null ? rootTitle : title);
        boolean detail = !screen.isEmpty() && !"root".equals(screen);
        scope.setText(scoped && detail ? rootTitle : "");
        scope.setVisibility(scoped && detail ? VISIBLE : GONE);
        updateNavigation();
        applyGlass(page);
        density.apply(page, compact);
        post(() -> { if (content == page) body.scrollTo(0, positions.getOrDefault(screen, 0)); });
    }

    @Override protected void onMeasure(int widthSpec, int heightSpec) {
        float scale = getResources().getDisplayMetrics().density;
        int width = Math.round(MeasureSpec.getSize(widthSpec) / scale);
        int height = Math.round(MeasureSpec.getSize(heightSpec) / scale);
        compact = UiCompactPolicy.compact(width, height);
        boolean horizontal = width > height;
        configureNavigation(horizontal);
        boolean narrow = !horizontal || width < 640;
        int navigationWidth = narrow ? (width < 320 ? 88 : 104) : 184;
        LayoutParams nav = (LayoutParams) navigationScroll.getLayoutParams();
        if (nav.width != dp(navigationWidth)) { nav.width = dp(navigationWidth); navigationScroll.setLayoutParams(nav); }
        if (horizontal) arrangeNavigation(narrow);
        int headingVisibility = horizontal && !scoped && "root".equals(current) ? GONE : VISIBLE;
        if (heading.getVisibility() != headingVisibility) heading.setVisibility(headingVisibility);
        density.apply(content, compact);
        if (content instanceof SettingsPageLayout) ((SettingsPageLayout) content).arrange(compact);
        applyGlass(content);
        super.onMeasure(widthSpec, heightSpec);
    }

    void setBackdrop(DeviceInfoBackground backdrop) {
        this.backdrop = backdrop;
        applyGlass(content); applyGlass(directory);
        for (View row : navigationRows) applyGlass(row);
    }
    private void applyGlass(View view) {
        if (backdrop == null || view == null) return;
        Object tag = view.getTag();
        boolean card = view.getBackground() instanceof GradientDrawable
                || view instanceof SettingsFieldRow || view instanceof android.widget.Button
                || tag instanceof String && (((String) tag).startsWith("settings:")
                || "ui:section".equals(tag) && view.getBackground() != null);
        if (card && !glassCards.containsKey(view)) {
            view.setBackground(backdrop.glass(view, 14)); glassCards.put(view, Boolean.TRUE);
        }
        if (view instanceof ViewGroup && !(view instanceof android.widget.Spinner)) {
            ViewGroup group = (ViewGroup) view;
            for (int index = 0; index < group.getChildCount(); index++) applyGlass(group.getChildAt(index));
        }
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}

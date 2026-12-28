package app.lsx4.android;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.TextView;
import java.util.WeakHashMap;

final class UiSkin {
    static final String THEME_KEY = "launcher_home_theme_v1";
    static final String EFFECTS_KEY = "theme_visual_effects_v1";
    private static final String EXTRA_THEME = "app.lsx4.ui.skin";
    private static final Typeface[] FONTS = new Typeface[SkinSpec.values().length * 4];
    private UiSkin() {}

    static int index(Context context) {
        if (context instanceof DeviceInfoActivity || context instanceof OverlayEditorActivity) {
            Intent intent = ((Activity) context).getIntent();
            if (intent.hasExtra(EXTRA_THEME)) return SkinSpec.availableTheme(intent.getIntExtra(EXTRA_THEME, 0));
        }
        return SkinSpec.availableTheme(context.getSharedPreferences("lsx4_library_layout", 0).getInt(THEME_KEY, 0));
    }

    static void inherit(Activity activity, Intent intent) { intent.putExtra(EXTRA_THEME, index(activity)); }
    static SkinSpec current(Context context) { return SkinSpec.forTheme(index(context)); }
    static boolean effects(Context context) {
        return android.animation.ValueAnimator.areAnimatorsEnabled()
                && context.getSharedPreferences("lsx4_library_layout", 0).getBoolean(EFFECTS_KEY, true);
    }

    static Typeface font(SkinSpec skin, int style) {
        final int safeStyle;
        switch (style & 3) {
            case 1: safeStyle = Typeface.BOLD; break;
            case 2: safeStyle = Typeface.ITALIC; break;
            case 3: safeStyle = Typeface.BOLD_ITALIC; break;
            default: safeStyle = Typeface.NORMAL; break;
        }
        int key = skin.ordinal() * 4 + safeStyle;
        if (FONTS[key] == null) FONTS[key] = Typeface.create(skin.font, safeStyle);
        return FONTS[key];
    }

    static Binding bind(Activity activity) {
        if (activity instanceof GameActivity || activity instanceof OverlayEditorActivity) return null;
        View root = activity.findViewById(android.R.id.content);
        return root == null ? null : new Binding(activity, root);
    }

    static final class Binding implements ViewTreeObserver.OnGlobalLayoutListener {
        private final Activity activity;
        private final View root;
        private final SkinRenderer renderer;
        private final WeakHashMap<View, Integer> applied = new WeakHashMap<>();
        private final WeakHashMap<View, BaseStyle> originals = new WeakHashMap<>();
        private int override = -1;
        private boolean closed;

        Binding(Activity activity, View root) {
            this.activity = activity; this.root = root;
            renderer = new SkinRenderer(root.getResources().getDisplayMetrics().density);
            root.getViewTreeObserver().addOnGlobalLayoutListener(this);
            refresh();
        }

        void preview(int theme) { override = SkinSpec.availableTheme(theme); refresh(); }

        void refresh() {
            if (closed) return;
            int selected = override >= 0 ? override : index(activity);
            SkinSpec skin = SkinSpec.forTheme(selected);
            visit(root, selected, skin);
        }

        private void visit(View view, int selected, SkinSpec skin) {
            if (view instanceof ThemePickerView) return;
            if (!Integer.valueOf(selected).equals(applied.get(view))) {
                applied.put(view, selected);
                BaseStyle original = originals.get(view);
                if (original == null) { original = new BaseStyle(view); originals.put(view, original); }
                else original.restore(view);
                if (skin != SkinSpec.ORIGINAL) {
                if (view instanceof TextView) {
                    TextView text = (TextView) view;
                    int style = text.getTypeface() == null ? 0 : text.getTypeface().getStyle();
                    text.setTypeface(font(skin, style));
                    text.setTextColor(skin.textColor(text.getCurrentTextColor()));
                    text.setHintTextColor(skin.muted());
                    text.setShadowLayer(0, 0, 0, 0);
                    if (text instanceof EditText) text.setBackgroundTintList(android.content.res.ColorStateList.valueOf(skin.accent));
                }
                if (view.getBackground() instanceof ColorDrawable) {
                    int color = ((ColorDrawable) view.getBackground()).getColor();
                    int r = color >> 16 & 255, g = color >> 8 & 255, b = color & 255;
                    if ((color >>> 24) > 200 && Math.max(r, Math.max(g, b)) - Math.min(r, Math.min(g, b)) < 70)
                        view.setBackgroundColor(skin.surface);
                }
                if (view.isClickable() && view instanceof TextView && !(view instanceof EditText)
                        && !(view instanceof CompoundButton)) {
                    int left = view.getPaddingLeft(), top = view.getPaddingTop();
                    int right = view.getPaddingRight(), bottom = view.getPaddingBottom();
                    view.setBackground(renderer.drawable(skin, false));
                    view.setPadding(left, top, right, bottom);
                    view.setMinimumHeight(Math.round(48 * view.getResources().getDisplayMetrics().density));
                    ((TextView) view).setTextColor(skin.foreground);
                }
                }
            }
            if (view instanceof ViewGroup) {
                ViewGroup group = (ViewGroup) view;
                for (int i = 0; i < group.getChildCount(); i++) visit(group.getChildAt(i), selected, skin);
            }
        }

        @Override public void onGlobalLayout() { refresh(); }
        void close() {
            closed = true;
            if (root.getViewTreeObserver().isAlive()) root.getViewTreeObserver().removeOnGlobalLayoutListener(this);
            applied.clear();
            originals.clear();
        }
    }

    private static final class BaseStyle {
        final android.graphics.drawable.Drawable background;
        final android.content.res.ColorStateList text, hint, tint;
        final Typeface font;
        final int height, left, top, right, bottom;
        final float shadowRadius, shadowDx, shadowDy;
        final int shadowColor;
        BaseStyle(View view) {
            background = view.getBackground(); tint = view.getBackgroundTintList();
            height = view.getMinimumHeight(); left = view.getPaddingLeft(); top = view.getPaddingTop();
            right = view.getPaddingRight(); bottom = view.getPaddingBottom();
            TextView label = view instanceof TextView ? (TextView) view : null;
            text = label == null ? null : label.getTextColors(); hint = label == null ? null : label.getHintTextColors();
            font = label == null ? null : label.getTypeface();
            shadowRadius = label == null ? 0 : label.getShadowRadius(); shadowDx = label == null ? 0 : label.getShadowDx();
            shadowDy = label == null ? 0 : label.getShadowDy(); shadowColor = label == null ? 0 : label.getShadowColor();
        }
        void restore(View view) {
            view.setBackground(background); view.setBackgroundTintList(tint);
            view.setMinimumHeight(height); view.setPadding(left, top, right, bottom);
            if (view instanceof TextView) {
                TextView label = (TextView) view;
                label.setTypeface(font); label.setTextColor(text);
                if (hint != null) label.setHintTextColor(hint);
                label.setShadowLayer(shadowRadius, shadowDx, shadowDy, shadowColor);
            }
        }
    }
}

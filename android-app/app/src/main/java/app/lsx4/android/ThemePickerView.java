package app.lsx4.android;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

final class ThemePickerView extends LinearLayout {
    interface Listener {
        void onPreview(int index);
        void onApply(int index);
    }
    private final Listener listener;
    private final ScrollView scroll;
    private final LinearLayout grid;
    private final ThemeCard[] cards;
    private final TextView current, apply;
    private final LinearLayout footer;
    private final Switch effects;
    private final SkinRenderer renderer;
    private int selected, applied, columns = 1, cardHeight = 184;
    private boolean active;

    ThemePickerView(Context context, int selected, int applied, Listener listener) {
        super(context);
        this.selected = SkinSpec.availableTheme(selected); this.applied = SkinSpec.availableTheme(applied);
        this.listener = listener;
        renderer = new SkinRenderer(getResources().getDisplayMetrics().density);
        setOrientation(VERTICAL); setPadding(dp(2), dp(4), dp(2), dp(4));
        scroll = new ScrollView(context); scroll.setClipToPadding(false);
        grid = new LinearLayout(context); grid.setOrientation(VERTICAL);
        grid.setPadding(dp(4), dp(4), dp(4), dp(4));
        scroll.addView(grid, new ScrollView.LayoutParams(-1, -2));
        addView(scroll, new LayoutParams(-1, 0, 1));
        cards = new ThemeCard[GoldFeatures.visibleThemeCount(PlayStationHomeView.THEMES.length)];
        for (int i = 0; i < cards.length; i++) cards[i] = new ThemeCard(context, i);
        footer = new LinearLayout(context); footer.setOrientation(VERTICAL);
        current = new TextView(context); current.setTextSize(14); current.setGravity(Gravity.CENTER);
        current.setPadding(dp(4), dp(4), dp(4), dp(4)); current.setMaxLines(2);
        footer.addView(current, new LayoutParams(-1, -2));
        LinearLayout controls = new LinearLayout(context); controls.setGravity(Gravity.CENTER_VERTICAL);
        effects = new Switch(context); effects.setText(R.string.skin_effects); effects.setTextSize(12);
        effects.setMinHeight(dp(48)); effects.setPadding(dp(6), 0, dp(12), 0);
        effects.setChecked(context.getSharedPreferences("lsx4_library_layout", 0).getBoolean(UiSkin.EFFECTS_KEY, true));
        effects.setOnCheckedChangeListener((button, checked) -> {
            context.getSharedPreferences("lsx4_library_layout", 0).edit().putBoolean(UiSkin.EFFECTS_KEY, checked).apply();
            for (ThemeCard card : cards) card.preview.invalidate();
        });
        controls.addView(effects, new LayoutParams(0, -2, 1));
        apply = new TextView(context); apply.setText(R.string.menu_apply); apply.setTextSize(16);
        apply.setTypeface(null, Typeface.BOLD); apply.setGravity(Gravity.CENTER);
        apply.setFocusable(true); apply.setClickable(true); apply.setMinHeight(dp(48));
        apply.setPadding(dp(18), dp(8), dp(18), dp(8));
        apply.setOnClickListener(v -> listener.onApply(this.selected));
        controls.addView(apply, new LayoutParams(-2, -2)); footer.addView(controls, new LayoutParams(-1, -2));
        addView(footer, new LayoutParams(-1, -2));
        reflow(); refreshSelection();
        post(() -> { cards[this.selected].requestFocus(); revealSelection(); });
    }
    private int dp(float value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    void setAppliedTheme(int value) { applied = SkinSpec.availableTheme(value); refreshSelection(); }
    void setActive(boolean value) { active = value; for (ThemeCard card : cards) card.preview.invalidate(); }
    void selectTheme(int index) {
        if (index < 0 || index >= cards.length) return;
        boolean changed = selected != index; selected = index; refreshSelection();
        if (changed) listener.onPreview(index);
        post(this::revealSelection);
    }
    void revealSelection() {
        ThemeCard card = cards[selected];
        card.requestRectangleOnScreen(new Rect(0, 0, card.getWidth(), card.getHeight()), false);
    }
    boolean handleKey(int key) {
        if (apply.hasFocus() || effects.hasFocus()) {
            if (key == KeyEvent.KEYCODE_DPAD_UP) { cards[selected].requestFocus(); return true; }
            return false;
        }
        int dx = key == KeyEvent.KEYCODE_DPAD_LEFT ? -1 : key == KeyEvent.KEYCODE_DPAD_RIGHT ? 1 : 0;
        int dy = key == KeyEvent.KEYCODE_DPAD_UP ? -1 : key == KeyEvent.KEYCODE_DPAD_DOWN ? 1 : 0;
        if (dx == 0 && dy == 0) return false;
        int next = SkinLayoutPolicy.move(selected, dx, dy, columns, cards.length);
        if (dy > 0 && next == selected) apply.requestFocus();
        else { selectTheme(next); cards[next].requestFocus(); }
        return true;
    }
    private void refreshSelection() {
        SkinSpec skin = SkinSpec.forTheme(selected);
        int foreground = skin == SkinSpec.ORIGINAL ? 0xffedf3fc : skin.foreground;
        current.setText(getContext().getString(R.string.menu_theme_preview,
                getContext().getString(PlayStationHomeView.THEMES[selected].name)));
        current.setTextColor(foreground); effects.setTextColor(foreground); apply.setTextColor(foreground);
        footer.setBackgroundColor(skin.surface);
        apply.setBackground(renderer.drawable(skin, false));
        for (int i = 0; i < cards.length; i++) {
            ThemeCard card = cards[i]; card.setSelected(i == selected);
            card.setBackground(renderer.drawable(SkinSpec.forTheme(i), i == selected));
            String name = getContext().getString(PlayStationHomeView.THEMES[i].name);
            card.title.setText(name + (i == applied ? " ✓" : ""));
            card.setContentDescription(name + (i == applied ? " · " + getContext().getString(R.string.skin_applied) : ""));
            card.preview.invalidate();
        }
    }
    private void reflow() {
        for (ThemeCard card : cards) if (card.getParent() instanceof LinearLayout)
            ((LinearLayout) card.getParent()).removeView(card);
        grid.removeAllViews();
        for (int first = 0; first < cards.length; first += columns) {
            LinearLayout row = new LinearLayout(getContext()); row.setOrientation(HORIZONTAL);
            for (int column = 0; column < columns; column++) {
                int index = first + column;
                LayoutParams lp = new LayoutParams(0, dp(cardHeight), 1);
                lp.setMargins(dp(4), dp(4), dp(4), dp(4));
                row.addView(index < cards.length ? cards[index] : new View(getContext()), lp);
            }
            grid.addView(row, new LayoutParams(-1, -2));
        }
    }
    @Override protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
        super.onSizeChanged(width, height, oldWidth, oldHeight);
        float density = getResources().getDisplayMetrics().density;
        float scale = getResources().getConfiguration().fontScale;
        int nextColumns = SkinLayoutPolicy.columns(Math.round(width / density) - 16, scale);
        int nextHeight = SkinLayoutPolicy.cardHeight(Math.round(height / density), scale);
        if (columns != nextColumns || cardHeight != nextHeight) {
            columns = nextColumns; cardHeight = nextHeight;
            post(() -> { reflow(); cards[selected].requestFocus(); revealSelection(); });
        }
    }
    private final class ThemeCard extends LinearLayout {
        final TextView title;
        final Preview preview;
        ThemeCard(Context context, int index) {
            super(context); setOrientation(VERTICAL); setPadding(dp(8), dp(8), dp(8), dp(8));
            setFocusable(true); setClickable(true);
            preview = new Preview(context, index); addView(preview, new LayoutParams(-1, 0, 1));
            title = new TextView(context); title.setTextSize(14); title.setMinLines(2); title.setMaxLines(3);
            title.setPadding(dp(2), dp(6), dp(2), 0);
            SkinSpec spec = SkinSpec.forTheme(index);
            title.setTypeface(UiSkin.font(spec, Typeface.BOLD)); title.setTextColor(spec.foreground);
            addView(title, new LayoutParams(-1, -2));
            setOnClickListener(v -> selectTheme(index));
            setOnFocusChangeListener((v, focused) -> { if (focused) selectTheme(index); });
        }
    }
    private final class Preview extends View {
        final PlayStationHomeView.Theme palette;
        final SkinSpec spec;
        final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        final RectF box = new RectF();
        final Rect visible = new Rect();
        Preview(Context context, int index) {
            super(context); palette = PlayStationHomeView.THEMES[index]; spec = SkinSpec.forTheme(index);
            setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        }
        @Override protected void onDraw(Canvas canvas) {
            int w = getWidth(), h = getHeight(); if (w <= 0 || h <= 0) return;
            float time = UiSkin.effects(getContext()) ? android.os.SystemClock.uptimeMillis() / 1000f : 0;
            renderer.background(canvas, w, h, spec, palette.background, time);
            box.set(dp(8), dp(12), w - dp(8), h - dp(9));
            renderer.panel(canvas, box, spec, true); renderer.cardHeader(canvas, box, spec);
            paint.setColor(spec.foreground); paint.setTypeface(UiSkin.font(spec, Typeface.BOLD)); paint.setTextSize(dp(12));
            if (w > dp(96) && h > dp(60)) canvas.drawText("LSX4", dp(18), dp(37), paint);
            paint.setColor(spec.accent);
            for (int i = 0; i < 3; i++) {
                float x = dp(18) + i * (w - dp(40)) / 3f;
                canvas.drawRect(x, h * .58f, x + Math.max(dp(8), (w - dp(70)) / 3f), h - dp(21), paint);
            }
            if (active && spec == SkinSpec.GARDEN && UiSkin.effects(getContext()) && getLocalVisibleRect(visible))
                postInvalidateDelayed(66);
        }
    }
}

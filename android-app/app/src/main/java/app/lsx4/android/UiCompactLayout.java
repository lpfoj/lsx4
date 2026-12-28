package app.lsx4.android;

import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.TextView;
import java.util.WeakHashMap;


final class UiCompactLayout {
    private final WeakHashMap<View, Metrics> originals = new WeakHashMap<>();
    static void watch(ViewGroup insetRoot) {
        UiCompactLayout layout = new UiCompactLayout();
        android.view.ViewTreeObserver.OnGlobalLayoutListener listener = () -> {
            float scale = insetRoot.getResources().getDisplayMetrics().density;
            boolean compact = UiCompactPolicy.compact(Math.round(insetRoot.getWidth() / scale),
                    Math.round(insetRoot.getHeight() / scale));

            for (int index = 0; index < insetRoot.getChildCount(); index++)
                layout.apply(insetRoot.getChildAt(index), compact);
        };
        insetRoot.getViewTreeObserver().addOnGlobalLayoutListener(listener);
        insetRoot.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener() {
            @Override public void onViewAttachedToWindow(View view) { }
            @Override public void onViewDetachedFromWindow(View view) {
                if (view.getViewTreeObserver().isAlive()) view.getViewTreeObserver().removeOnGlobalLayoutListener(listener);
            }
        });
    }
    void apply(View view, boolean compact) {
        Metrics base = originals.get(view);
        if (base == null) { base = new Metrics(view); originals.put(view, base); }
        int left = UiCompactPolicy.spacing(base.left, compact), top = UiCompactPolicy.spacing(base.top, compact);
        int right = UiCompactPolicy.spacing(base.right, compact), bottom = UiCompactPolicy.spacing(base.bottom, compact);
        if (view.getPaddingLeft() != left || view.getPaddingTop() != top
                || view.getPaddingRight() != right || view.getPaddingBottom() != bottom)
            view.setPadding(left, top, right, bottom);
        int minHeight = compact && view.isClickable() ? dp(view, 48) : base.minHeight;
        if (view.getMinimumHeight() != minHeight) view.setMinimumHeight(minHeight);
        if (view instanceof TextView) {
            TextView text = (TextView) view;
            float size = UiCompactPolicy.textSize(base.sp, compact);
            float pixels = android.util.TypedValue.applyDimension(android.util.TypedValue.COMPLEX_UNIT_SP,
                    size, view.getResources().getDisplayMetrics());
            if (Math.abs(text.getTextSize() - pixels) > .1f) text.setTextSize(size);
        }
        ViewGroup.LayoutParams params = view.getLayoutParams();
        if (params != null) {
            boolean changed = false;
            if (view instanceof ImageView) {
                int width = compact && base.width > 0 ? Math.min(base.width, dp(view, 40)) : base.width;
                int height = compact && base.height > 0 ? Math.min(base.height, dp(view, 40)) : base.height;
                if (params.width != width || params.height != height) {
                    params.width = width; params.height = height; changed = true;
                }
            }
            if (params instanceof ViewGroup.MarginLayoutParams) {
                ViewGroup.MarginLayoutParams margin = (ViewGroup.MarginLayoutParams) params;
                int ml = UiCompactPolicy.spacing(base.ml, compact), mt = UiCompactPolicy.spacing(base.mt, compact);
                int mr = UiCompactPolicy.spacing(base.mr, compact), mb = UiCompactPolicy.spacing(base.mb, compact);
                if (margin.leftMargin != ml || margin.topMargin != mt || margin.rightMargin != mr || margin.bottomMargin != mb) {
                    margin.setMargins(ml, mt, mr, mb); changed = true;
                }
            }
            if (changed) view.setLayoutParams(params);
        }
        if (view instanceof ViewGroup && !(view instanceof android.widget.Spinner)) {
            ViewGroup group = (ViewGroup) view;
            for (int index = 0; index < group.getChildCount(); index++) apply(group.getChildAt(index), compact);
        }
    }
    private static int dp(View view, int value) { return Math.round(value * view.getResources().getDisplayMetrics().density); }
    private static final class Metrics {
        final int left, top, right, bottom, minHeight, width, height, ml, mt, mr, mb;
        final float sp;
        Metrics(View view) {
            left = view.getPaddingLeft(); top = view.getPaddingTop(); right = view.getPaddingRight(); bottom = view.getPaddingBottom();
            minHeight = view.getMinimumHeight();
            sp = view instanceof TextView ? ((TextView) view).getTextSize() / view.getResources().getDisplayMetrics().scaledDensity : 0;
            ViewGroup.LayoutParams params = view.getLayoutParams();
            width = params == null ? -2 : params.width; height = params == null ? -2 : params.height;
            ViewGroup.MarginLayoutParams margin = params instanceof ViewGroup.MarginLayoutParams ? (ViewGroup.MarginLayoutParams) params : null;
            ml = margin == null ? 0 : margin.leftMargin; mt = margin == null ? 0 : margin.topMargin;
            mr = margin == null ? 0 : margin.rightMargin; mb = margin == null ? 0 : margin.bottomMargin;
        }
    }
}

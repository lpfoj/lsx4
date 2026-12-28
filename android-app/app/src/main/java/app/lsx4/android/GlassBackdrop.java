package app.lsx4.android;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.os.SystemClock;
import android.view.View;
import java.util.WeakHashMap;


final class GlassBackdrop {
    private static final float BLUR_DP = .85f;
    private static final float SETTINGS_BLUR_DP = 5.5f;
    interface Painter { void draw(Canvas canvas, int width, int height); }
    private final View source;
    private final Painter painter;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Path clip = new Path();
    private final RectF imageBounds = new RectF();
    private final android.graphics.Rect visibleBounds = new android.graphics.Rect();
    private final WeakHashMap<View, Boolean> observers = new WeakHashMap<>();
    private Object hardware;
    private Bitmap bitmap;
    private int[] pixels, scratch;
    private long preparedAt = -1000;
    private int width, height;
    private boolean enabled = true;
    private boolean settingsStyle;
    private SkinSpec skin = SkinSpec.ORIGINAL;
    private final SkinRenderer skinRenderer;
    GlassBackdrop(View source, Painter painter) {
        this.source = source; this.painter = painter;
        skinRenderer = new SkinRenderer(source.getResources().getDisplayMetrics().density);
    }
    void setSkin(SkinSpec value) { skin = value; release(); source.invalidate(); }
    void useSettingsStyle() {
        if (settingsStyle) return;
        settingsStyle = true; release(); source.invalidate();
    }
    void prepare(Canvas destination, int width, int height) {
        if (skin != SkinSpec.ORIGINAL) return;
        if (!enabled || width <= 0 || height <= 0) return;
        long now = SystemClock.uptimeMillis();
        boolean gpu = Build.VERSION.SDK_INT >= 31 && destination.isHardwareAccelerated();
        if (this.width == width && this.height == height && now - preparedAt < (gpu ? 16 : 66)
                && (gpu ? hardware != null : bitmap != null)) return;
        this.width = width; this.height = height; preparedAt = now;
        float blur = dp(settingsStyle ? SETTINGS_BLUR_DP : BLUR_DP);
        if (gpu) {
            if (hardware == null) hardware = new Api31();
            ((Api31) hardware).record(painter, width, height, blur);
        } else {
            float scale = Math.max(8f, Math.max(width, height) / 320f);
            int w = Math.max(1, Math.round(width / scale)), h = Math.max(1, Math.round(height / scale));
            if (bitmap == null || bitmap.getWidth() != w || bitmap.getHeight() != h) {
                bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
                pixels = new int[w * h]; scratch = new int[w * h];
            }
            Canvas canvas = new Canvas(bitmap); canvas.drawColor(0xff10151e);
            canvas.scale((float) w / width, (float) h / height);
            painter.draw(canvas, width, height);
            bitmap.getPixels(pixels, 0, w, 0, 0, w, h);
            GlassPixels.blur(pixels, scratch, w, h, Math.max(1, Math.min(16, Math.round(blur / scale))));
            bitmap.setPixels(pixels, 0, w, 0, 0, w, h);
        }
        for (View observer : observers.keySet())
            if (observer != null && observer.isShown() && observer.getLocalVisibleRect(visibleBounds)) observer.invalidate();
    }
    void draw(Canvas canvas, RectF bounds, float radius, boolean selected, int offsetX, int offsetY) {
        if (skin != SkinSpec.ORIGINAL) { skinRenderer.panel(canvas, bounds, skin, selected); return; }
        prepare(canvas, source.getWidth(), source.getHeight());
        clip.reset(); clip.addRoundRect(bounds, radius, radius, Path.Direction.CW);
        int checkpoint = canvas.save(); canvas.clipPath(clip);
        float lens = selected ? 1.035f : 1.02f;
        canvas.scale(lens, lens, bounds.centerX(), bounds.centerY());
        canvas.translate(-offsetX + dp(.5f), -offsetY - dp(.5f));
        if (enabled && Build.VERSION.SDK_INT >= 31 && canvas.isHardwareAccelerated() && hardware != null)
            ((Api31) hardware).draw(canvas);
        else if (enabled && bitmap != null) {
            imageBounds.set(0, 0, width, height); canvas.drawBitmap(bitmap, null, imageBounds, paint);
        }
        canvas.restoreToCount(checkpoint);
        paint.setColor(settingsStyle ? (selected ? 0x7a2c5072 : 0x680b1524)
                : (selected ? 0x224b709a : 0x10111c2e)); paint.setStyle(Paint.Style.FILL);
        canvas.drawRoundRect(bounds, radius, radius, paint);
        paint.setColor(settingsStyle ? (selected ? 0xb3d8ebff : 0x66d7e7fc)
                : (selected ? 0x80bedcff : 0x26d8e9ff)); paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(dp(selected ? 1.3f : settingsStyle ? .8f : .6f)); canvas.drawRoundRect(bounds, radius, radius, paint);
        paint.setStyle(Paint.Style.FILL); paint.setColor(0xffffffff);
    }
    Drawable surface(View target, float radius, boolean selected) {
        observers.put(target, Boolean.TRUE);
        return new Surface(target, radius, selected);
    }
    void release() {
        if (hardware != null && Build.VERSION.SDK_INT >= 31) ((Api31) hardware).release();
        hardware = null; bitmap = null; pixels = scratch = null; preparedAt = -1000;
    }
    void setEnabled(boolean value) { enabled = value; if (!value) release(); }
    private float dp(float value) { return value * source.getResources().getDisplayMetrics().density; }
    private final class Surface extends Drawable {
        private final View target;
        private final float radius;
        private final boolean selected;
        private final int[] targetPosition = new int[2], sourcePosition = new int[2];
        private final RectF bounds = new RectF();
        Surface(View target, float radius, boolean selected) { this.target = target; this.radius = radius; this.selected = selected; }
        @Override public void draw(Canvas canvas) {
            observers.put(target, Boolean.TRUE);
            target.getLocationInWindow(targetPosition); source.getLocationInWindow(sourcePosition);
            bounds.set(getBounds());
            GlassBackdrop.this.draw(canvas, bounds, dp(radius), selected || target.isSelected() || target.isPressed() || target.isFocused(),
                    targetPosition[0] - sourcePosition[0], targetPosition[1] - sourcePosition[1]);
        }
        @Override public void setAlpha(int alpha) { }
        @Override public void setColorFilter(ColorFilter filter) { }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    }
    @android.annotation.TargetApi(31)
    private static final class Api31 {
        private final android.graphics.RenderNode node = new android.graphics.RenderNode("LSX4 theme glass");
        private float lastRadius = -1;
        void record(Painter painter, int width, int height, float radius) {
            node.setPosition(0, 0, width, height);
            if (lastRadius != radius) {
                node.setRenderEffect(android.graphics.RenderEffect.createBlurEffect(radius, radius, android.graphics.Shader.TileMode.CLAMP));
                lastRadius = radius;
            }
            android.graphics.RecordingCanvas canvas = node.beginRecording(width, height);
            try { canvas.drawColor(0xff10151e); painter.draw(canvas, width, height); }
            finally { node.endRecording(); }
        }
        void draw(Canvas canvas) { canvas.drawRenderNode(node); }
        void release() { node.discardDisplayList(); }
    }
}

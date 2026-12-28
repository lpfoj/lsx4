package app.lsx4.android;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.Shader;
import android.os.SystemClock;
import android.view.View;
import java.util.Random;


final class DeviceInfoBackground extends View {
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final android.graphics.Path wave = new android.graphics.Path();
    private final float[][] icons = new float[12][6];
    private final ThemeParticleGlyph particleGlyph = new ThemeParticleGlyph();
    private final long epoch = SystemClock.uptimeMillis();
    private Shader base, vignette;
    private boolean active;
    private SkinSpec skin = SkinSpec.ORIGINAL;
    private final SkinRenderer skinRenderer;
    private PlayStationHomeView.Theme theme = PlayStationHomeView.THEMES[0];
    private final GlassBackdrop glass = new GlassBackdrop(this, (canvas, width, height) -> drawTheme(canvas));

    android.graphics.drawable.Drawable glass(View target, float radius) { return glass.surface(target, radius, false); }
    void useSettingsGlass() { glass.useSettingsStyle(); }

    DeviceInfoBackground(Context context) {
        super(context);
        skinRenderer = new SkinRenderer(getResources().getDisplayMetrics().density);
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        Random random = new Random(0x505332);
        for (float[] orb : icons) {
            orb[0] = random.nextFloat();
            orb[1] = random.nextFloat();
            orb[2] = random.nextFloat() * 40 + 20;
            orb[3] = random.nextFloat() * 0.3f + 0.1f;
            orb[4] = random.nextFloat() * 6.28f;
            orb[5] = random.nextFloat() * 0.15f + 0.05f;
        }
    }

    void setActive(boolean value) {
        active = value && android.animation.ValueAnimator.areAnimatorsEnabled();
        if (!value) glass.release();
        if (value) invalidate();
    }

    void setTheme(int index) {
        int selected = SkinSpec.availableTheme(index);
        theme = PlayStationHomeView.THEMES[selected];
        skin = SkinSpec.forTheme(selected);
        glass.setSkin(skin);
        onSizeChanged(getWidth(), getHeight(), 0, 0); invalidate();
    }

    @Override protected void onSizeChanged(int w, int h, int oldW, int oldH) {
        if (w <= 0 || h <= 0) return;
        base = new RadialGradient(w * 0.3f, h * 0.5f, Math.max(w, h) * 0.9f,
            new int[]{theme.gradientStart, theme.background, theme.gradientEnd}, null, Shader.TileMode.CLAMP);
        vignette = new RadialGradient(w * 0.5f, h * 0.5f, Math.max(w, h) * 0.8f,
            0x00000000, 0x99000000, Shader.TileMode.CLAMP);
    }

    @Override protected void onDraw(Canvas canvas) {
        glass.prepare(canvas, getWidth(), getHeight());
        drawTheme(canvas);
        if (active && isShown() && getWindowVisibility() == VISIBLE) {
            if (skin == SkinSpec.ORIGINAL) postInvalidateOnAnimation();
            else if (skin == SkinSpec.GARDEN && UiSkin.effects(getContext())) postInvalidateDelayed(66);
        }
    }

    private void drawTheme(Canvas canvas) {
        if (skin != SkinSpec.ORIGINAL) {
            float time = UiSkin.effects(getContext()) ? (SystemClock.uptimeMillis() - epoch) / 1000f : 0;
            skinRenderer.background(canvas, getWidth(), getHeight(), skin, theme.background, time);
            return;
        }
        if (base == null) return;
        paint.setShader(base);
        canvas.drawRect(0, 0, getWidth(), getHeight(), paint);
        paint.setShader(null);
        float time = (SystemClock.uptimeMillis() - epoch) / 1000f;
        float density = getResources().getDisplayMetrics().density;
        paint.setStyle(Paint.Style.STROKE);
        for (int band = 0; band < 3; band++) {
            wave.reset();
            for (int segment = 0; segment <= 32; segment++) {
                float x = getWidth() * (-.1f + segment * 1.2f / 32);
                float y = getHeight() * (.46f + band * .06f
                        + (float) Math.sin(x / getWidth() * 6.28f + time * (.3f + band * .025f)) * .09f);
                if (segment == 0) wave.moveTo(x, y); else wave.lineTo(x, y);
            }
            for (int layer = 3; layer >= 1; layer--) {
                paint.setColor((theme.primary & 0xffffff) | (8 + (3 - layer) * 5) << 24);
                paint.setStrokeWidth(getHeight() * (.012f + layer * .024f));
                canvas.drawPath(wave, paint);
            }
        }
        paint.setStyle(Paint.Style.FILL); paint.setColor(0xffffffff);
        for (int i = 0; i < icons.length; i++) {
            float[] orb = icons[i];
            float x = orb[0] * getWidth() + (float)Math.sin(time * orb[3] + orb[4]) * orb[5] * getWidth();
            float y = orb[1] * getHeight() + (float)Math.cos(time * orb[3] * 0.7f + orb[4]) * orb[5] * getHeight();
            float rotation = (float)Math.sin(time * 0.2f + orb[4]) * 12f;
            if (theme.particle != PlayStationHomeView.PARTICLE_CIRCLE) {
                float span = getHeight() + orb[2] * 2f;
                y = (orb[1] * span + time * (5 + i % 3) * density * ThemeParticleGlyph.fallSpeed(theme))
                        % span - orb[2];
                rotation = orb[4] * 57.3f + time * 20f;
            }
            particleGlyph.draw(canvas, theme.particle, x, y, orb[2] * 1.5f, rotation,
                    (ThemeParticleGlyph.color(theme, i) & 0xffffff) | 0x40000000);
        }
        paint.setShader(vignette);
        canvas.drawRect(0, 0, getWidth(), getHeight(), paint);
        paint.setShader(null);
    }

    @Override protected void onDetachedFromWindow() { glass.release(); super.onDetachedFromWindow(); }
}

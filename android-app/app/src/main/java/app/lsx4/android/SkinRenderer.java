package app.lsx4.android;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.graphics.ColorFilter;
import android.graphics.PixelFormat;

final class SkinRenderer {
    private final float density;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF inset = new RectF();

    SkinRenderer(float density) { this.density = density; }
    private float dp(float value) { return value * density; }

    void background(Canvas canvas, int width, int height, SkinSpec skin, int base, float time) {
        canvas.drawColor(base);
        paint.setShader(null);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(dp(1));
        paint.setColor(SkinSpec.blend(base, skin.accent, .17f));
        if (skin == SkinSpec.BLUEPRINT || skin == SkinSpec.ORBITAL) {
            float spacing = dp(skin == SkinSpec.BLUEPRINT ? 24 : 56);
            for (float x = 0; x < width; x += spacing) canvas.drawLine(x, 0, x, height, paint);
            for (float y = 0; y < height; y += spacing) canvas.drawLine(0, y, width, y, paint);
            if (skin == SkinSpec.ORBITAL) {
                float cx = width * .78f, cy = height * .36f;
                canvas.drawCircle(cx, cy, Math.min(width, height) * .24f, paint);
                canvas.drawCircle(cx, cy, Math.min(width, height) * .29f, paint);
            }
        } else if (skin == SkinSpec.TERMINAL || skin == SkinSpec.ANALOG) {
            for (float y = 0; y < height; y += dp(skin == SkinSpec.TERMINAL ? 5 : 3))
                canvas.drawLine(0, y, width, y, paint);
        } else if (skin == SkinSpec.ARCHIVE) {
            for (float y = dp(20); y < height; y += dp(28)) canvas.drawLine(0, y, width, y, paint);
            canvas.drawLine(dp(30), 0, dp(30), height, paint);
        } else if (skin == SkinSpec.POCKET || skin == SkinSpec.INK) {
            paint.setStyle(Paint.Style.FILL);
            float step = dp(skin == SkinSpec.POCKET ? 16 : 13);
            for (float x = 0; x < width; x += step)
                for (float y = 0; y < height; y += step)
                    canvas.drawRect(x, y, x + dp(1), y + dp(1), paint);
        } else if (skin == SkinSpec.TOKYO) {
            paint.setStyle(Paint.Style.FILL);
            for (int i = 0; i < 16; i++) {
                float x = width * i / 16f, building = height * (.15f + (i * 7 % 11) / 40f);
                canvas.drawRect(x, height - building, x + width / 20f, height, paint);
            }
            paint.setColor(0x3368e7e9);
            for (int i = 0; i < 8; i++) canvas.drawLine(width * i / 7f, height, width * .5f, height * .6f, paint);
        } else if (skin == SkinSpec.GARDEN) {
            paint.setStyle(Paint.Style.FILL);
            for (int i = 0; i < 6; i++) {
                float x = width * (i * 37 % 101) / 100f;
                float y = height * (i * 23 % 97) / 96f;
                int save = canvas.save();
                canvas.rotate(i * 47 + (float) Math.sin(time * .2) * 2, x, y);
                canvas.drawOval(x - dp(24), y - dp(70), x + dp(24), y + dp(70), paint);
                canvas.restoreToCount(save);
            }
        } else if (skin == SkinSpec.CLASSIC98) {
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(0x18000000);
            canvas.drawRect(dp(12), height - dp(110), width - dp(12), height - dp(105), paint);
        }
        paint.setStyle(Paint.Style.FILL);
    }

    void panel(Canvas canvas, RectF box, SkinSpec skin, boolean selected) {
        paint.setShader(null);
        paint.setStyle(Paint.Style.FILL);
        float radius = dp(skin.radiusDp);
        if (skin == SkinSpec.ARCHIVE || skin == SkinSpec.INK || skin == SkinSpec.TOKYO) {
            paint.setColor(skin == SkinSpec.TOKYO ? 0x995e256b : 0x44000000);
            canvas.drawRoundRect(box.left + dp(3), box.top + dp(3), box.right + dp(3), box.bottom + dp(3), radius, radius, paint);
        }
        paint.setColor(selected ? skin.raised : skin.surface);
        canvas.drawRoundRect(box, radius, radius, paint);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(dp(selected ? 2 : skin == SkinSpec.INK ? 2 : 1));
        paint.setColor(selected ? skin.accent : SkinSpec.blend(skin.surface, skin.foreground, .42f));
        canvas.drawRoundRect(box.left + dp(1), box.top + dp(1), box.right - dp(1), box.bottom - dp(1), radius, radius, paint);
        if (skin == SkinSpec.CLASSIC98) {
            paint.setStrokeWidth(dp(2)); paint.setColor(0xffffffff);
            canvas.drawLine(box.left + dp(1), box.bottom - dp(2), box.left + dp(1), box.top + dp(1), paint);
            canvas.drawLine(box.left, box.top + dp(1), box.right - dp(2), box.top + dp(1), paint);
            paint.setColor(0xff555555);
            canvas.drawLine(box.right - dp(1), box.top + dp(1), box.right - dp(1), box.bottom - dp(1), paint);
            canvas.drawLine(box.left + dp(1), box.bottom - dp(1), box.right, box.bottom - dp(1), paint);
        } else if (skin == SkinSpec.ORBITAL || skin == SkinSpec.BLUEPRINT) {
            float length = Math.min(dp(12), box.width() * .1f);
            paint.setColor(skin.accent); paint.setStrokeWidth(dp(2));
            canvas.drawLine(box.left, box.top, box.left + length, box.top, paint);
            canvas.drawLine(box.left, box.top, box.left, box.top + length, paint);
            canvas.drawLine(box.right - length, box.bottom, box.right, box.bottom, paint);
        } else if (skin == SkinSpec.ARCHIVE || skin == SkinSpec.ANALOG) {
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(skin.muted());
            canvas.drawCircle(box.left + dp(6), box.top + dp(6), dp(1.5f), paint);
            canvas.drawCircle(box.right - dp(6), box.top + dp(6), dp(1.5f), paint);
        } else if (skin == SkinSpec.POCKET) {
            inset.set(box); inset.inset(dp(4), dp(4));
            paint.setStrokeWidth(dp(1)); canvas.drawRect(inset, paint);
        }
        paint.setStyle(Paint.Style.FILL);
    }

    void cardHeader(Canvas canvas, RectF box, SkinSpec skin) {
        if (skin != SkinSpec.CLASSIC98 && skin != SkinSpec.ANALOG && skin != SkinSpec.ARCHIVE) return;
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(skin.accent);
        canvas.drawRect(box.left + dp(4), box.top + dp(4), box.right - dp(4), box.top + dp(16), paint);
        paint.setColor(skin.light() ? 0xfff7f7f7 : skin.surface);
        for (int i = 0; i < 3; i++) {
            float x = box.right - dp(9 + i * 8);
            canvas.drawRect(x - dp(3), box.top + dp(7), x + dp(2), box.top + dp(12), paint);
        }
    }

    Drawable drawable(SkinSpec skin, boolean selected) {
        return new Drawable() {
            private final RectF bounds = new RectF();
            @Override public void draw(Canvas canvas) {
                bounds.set(getBounds()); panel(canvas, bounds, skin, selected || isStateSelected(getState()));
            }
            @Override public boolean isStateful() { return true; }
            @Override protected boolean onStateChange(int[] state) { invalidateSelf(); return true; }
            @Override public void setAlpha(int alpha) {}
            @Override public void setColorFilter(ColorFilter filter) {}
            @Override public int getOpacity() { return PixelFormat.OPAQUE; }
        };
    }

    private static boolean isStateSelected(int[] state) {
        for (int value : state) if (value == android.R.attr.state_pressed || value == android.R.attr.state_focused
                || value == android.R.attr.state_selected) return true;
        return false;
    }
}

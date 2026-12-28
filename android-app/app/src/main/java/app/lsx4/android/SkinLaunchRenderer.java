package app.lsx4.android;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Typeface;

final class SkinLaunchRenderer {
    private final android.text.TextPaint paint = new android.text.TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final RectF window = new RectF(), inset = new RectF();
    private final SkinRenderer surfaces;
    private final float density;

    SkinLaunchRenderer(float density) { this.density = density; surfaces = new SkinRenderer(density); }

    void draw(Canvas canvas, int width, int height, int theme, float seconds, boolean reduced, String caption, String gameTitle) {
        SkinSpec skin = SkinSpec.forTheme(theme);
        float time = reduced ? 0 : seconds;
        surfaces.background(canvas, width, height, skin, PlayStationHomeView.THEMES[SkinSpec.clampTheme(theme)].background, time);
        float cx = width * .5f, cy = height * .48f;
        float unit = Math.min(width * .29f, height * .24f);
        float w = Math.min(width * .84f, 480 * density), h = Math.min(height * .65f, 235 * density);
        window.set(cx - w * .5f, cy - h * .5f, cx + w * .5f, cy + h * .5f);
        paint.setAntiAlias(true); paint.setShader(null); paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setTypeface(UiSkin.font(skin, Typeface.NORMAL));
        switch (skin) {
            case CLASSIC98:
                surfaces.panel(canvas, window, skin, false);
                paint.setColor(skin.accent); paint.setStyle(Paint.Style.FILL);
                canvas.drawRect(window.left + 4*density, window.top + 4*density, window.right - 4*density, window.top + 26*density, paint);
                title(canvas, gameTitle, window.centerX(), window.top + 20*density, 14*density,
                        0xffffffff, window.width() - 24*density);
                hourglass(canvas, cx, cy - 10*density, 3*density, time, false, skin);
                track(canvas, skin, time, reduced, window.bottom - 34*density);
                break;
            case TERMINAL:
                surfaces.panel(canvas, window, skin, false);
                title(canvas, "> " + gameTitle, cx, cy - 25*density, 28*density,
                        skin.foreground, window.width() - 32*density);
                paint.setStyle(Paint.Style.FILL); paint.setColor(skin.accent);
                if (reduced || (int) (time * 2) % 2 == 0)
                    canvas.drawRect(cx - 5*density, cy + 4*density, cx + 5*density, cy + 8*density, paint);
                track(canvas, skin, time, reduced, window.bottom - 34*density);
                break;
            case ORBITAL:
                orbit(canvas, cx, cy - 12*density, unit * .65f, time, skin);
                title(canvas, gameTitle, cx, Math.max(32*density, cy - unit * 1.5f),
                        22*density, skin.foreground, w - 24*density);
                break;
            case BLUEPRINT:
                construction(canvas, cx, cy - 15*density, unit * .65f, time, skin);
                title(canvas, gameTitle, cx, Math.max(32*density, cy - unit * 1.5f),
                        22*density, skin.foreground, w - 24*density);
                break;
            case POCKET:
                surfaces.panel(canvas, window, skin, false);
                inset.set(window); inset.inset(12*density, 12*density);
                paint.setStyle(Paint.Style.STROKE); paint.setColor(skin.foreground); paint.setStrokeWidth(2*density);
                canvas.drawRect(inset, paint);
                hourglass(canvas, cx, cy - 12*density, 4*density, time, true, skin);
                title(canvas, gameTitle, cx, window.top + 38*density, 20*density,
                        skin.foreground, window.width() - 36*density);
                break;
            case ARCHIVE:
                for (int i = 2; i >= 0; i--) {
                    int save = canvas.save(); canvas.rotate((i - 1) * 3 + (float) Math.sin(time * 1.1) * i, cx, cy);
                    inset.set(window); inset.offset(i * 4*density, -i * 5*density);
                    surfaces.panel(canvas, inset, skin, i == 0);
                    paint.setColor(skin.accent); paint.setStyle(Paint.Style.FILL);
                    canvas.drawRect(inset.left + 10*density, inset.top - 7*density,
                            inset.left + (55 + i * 25)*density, inset.top + 3*density, paint);
                    canvas.restoreToCount(save);
                }
                title(canvas, gameTitle, cx, cy - 10*density, 34*density,
                        skin.foreground, window.width() - 36*density);
                break;
            case TOKYO:
                neon(canvas, width, height, cx, cy - 12*density, unit * .7f, time, skin);
                title(canvas, gameTitle, cx, Math.max(32*density, cy - unit * 1.5f),
                        25*density, skin.foreground, w - 24*density);
                break;
            case INK:
                paint.setColor(skin.foreground); paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(2*density);
                for (int i = 0; i < 18; i++) {
                    int save = canvas.save(); canvas.rotate(i * 20 + time * 6, cx, cy);
                    canvas.drawLine(cx + unit * .9f, cy, cx + unit * (1.2f + i % 3 * .16f), cy, paint);
                    canvas.restoreToCount(save);
                }
                surfaces.panel(canvas, window, skin, true);
                title(canvas, gameTitle, cx, cy - 10*density, 40*density,
                        skin.foreground, window.width() - 40*density);
                break;
            case GARDEN:
                flower(canvas, cx, cy - 10*density, unit * .6f, time, skin);
                title(canvas, gameTitle, cx, Math.max(32*density, cy - unit * 1.5f),
                        22*density, skin.foreground, w - 24*density);
                break;
            case ANALOG:
                surfaces.panel(canvas, window, skin, false);
                meters(canvas, cx, cy - 10*density, Math.min(w * .34f, 100*density), time, skin);
                title(canvas, gameTitle, cx, window.top + 30*density, 20*density,
                        skin.foreground, window.width() - 30*density);
                break;
            default: break;
        }
        float baseline = (skin == SkinSpec.CLASSIC98 || skin == SkinSpec.TERMINAL) ? window.bottom - 48*density
                : (skin == SkinSpec.ARCHIVE || skin == SkinSpec.INK || skin == SkinSpec.POCKET || skin == SkinSpec.ANALOG)
                ? window.bottom - 24*density : cy + unit * .82f + 24*density;
        text(canvas, caption, cx, Math.min(height - 20*density, baseline),
                Math.min(16*density, width / Math.max(16, caption.length() * .65f)), skin.foreground);
    }
    private void text(Canvas canvas, String value, float x, float y, float size, int color) {
        paint.setStyle(Paint.Style.FILL); paint.setColor(color); paint.setTextSize(size); paint.setTextAlign(Paint.Align.CENTER);
        canvas.drawText(value, x, y, paint); paint.setTextAlign(Paint.Align.LEFT);
    }
    private void title(Canvas canvas, String value, float x, float y, float size, int color, float maxWidth) {
        paint.setTextSize(size);
        while (paint.measureText(value) > maxWidth && size > 14*density) {
            size -= density; paint.setTextSize(size);
        }
        String fitted = android.text.TextUtils.ellipsize(value, paint, Math.max(1, maxWidth),
                android.text.TextUtils.TruncateAt.END).toString();
        text(canvas, fitted, x, y, size, color);
    }
    private void track(Canvas canvas, SkinSpec skin, float time, boolean reduced, float y) {
        float width = window.width() - 32*density, left = window.left + 16*density;
        paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(density); paint.setColor(skin.muted());
        canvas.drawRect(left, y, left + width, y + 14*density, paint);
        paint.setStyle(Paint.Style.FILL); paint.setColor(skin.accent);
        int phase = reduced ? 0 : (int) (time * 5) % 10;
        for (int i = 0; i < 3; i++) {
            float x = left + ((phase + i) % 10) * width / 10 + 2*density;
            canvas.drawRect(x, y + 3*density, x + width / 10 - 4*density, y + 11*density, paint);
        }
    }
    private void hourglass(Canvas canvas, float cx, float cy, float pixel, float time, boolean mono, SkinSpec skin) {
        String[] rows = {"11111111", "01122110", "00122100", "00011000", "00011000", "00122100", "01222210", "11111111"};
        paint.setStyle(Paint.Style.FILL); paint.setAntiAlias(false);
        int phase = (int) (time * 2) % 2;
        for (int y = 0; y < 8; y++) for (int x = 0; x < 8; x++) {
            char cell = rows[phase == 0 ? y : 7-y].charAt(x); if (cell == '0') continue;
            paint.setColor(cell == '1' ? skin.foreground : mono
                    ? SkinSpec.blend(skin.surface, skin.foreground, .6f) : 0xffc5851d);
            canvas.drawRect(cx + (x - 4)*pixel, cy + (y - 4)*pixel,
                    cx + (x - 3)*pixel, cy + (y - 3)*pixel, paint);
        }
        paint.setAntiAlias(true);
    }
    private void orbit(Canvas canvas, float cx, float cy, float size, float time, SkinSpec skin) {
        paint.setStyle(Paint.Style.STROKE); paint.setColor(skin.accent); paint.setStrokeWidth(2*density);
        for (int i = 0; i < 3; i++) {
            float radius = size * (1 + i * .22f); inset.set(cx - radius, cy - radius, cx + radius, cy + radius);
            canvas.drawArc(inset, time * (i % 2 == 0 ? 32 : -24) + i * 80, 220, false, paint);
        }
    }
    private void construction(Canvas canvas, float cx, float cy, float size, float time, SkinSpec skin) {
        paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(1.5f*density); paint.setColor(skin.foreground);
        float shift = (float) Math.sin(time * .7) * size * .15f;
        path.reset(); path.moveTo(cx - size, cy - size * .4f); path.lineTo(cx, cy - size * .8f + shift);
        path.lineTo(cx + size, cy - size * .4f); path.lineTo(cx, cy + shift); path.close();
        path.moveTo(cx - size, cy - size * .4f); path.lineTo(cx - size, cy + size * .6f);
        path.lineTo(cx, cy + size); path.lineTo(cx + size, cy + size * .6f); path.lineTo(cx + size, cy - size * .4f);
        path.moveTo(cx, cy + shift); path.lineTo(cx, cy + size); canvas.drawPath(path, paint);
        paint.setColor(skin.accent); paint.setStrokeWidth(density);
        canvas.drawLine(cx - size * 1.2f, cy + size * 1.25f, cx + size * 1.2f, cy + size * 1.25f, paint);
        for (int i = -1; i <= 1; i += 2) canvas.drawLine(cx + i * size, cy + size * 1.1f,
                cx + i * size, cy + size * 1.4f, paint);
    }
    private void neon(Canvas canvas, int width, int height, float cx, float cy, float size, float time, SkinSpec skin) {
        paint.setStyle(Paint.Style.STROKE); paint.setColor(0xfff48bd7); paint.setStrokeWidth(2*density);
        for (int i = 0; i < 3; i++) {
            int save = canvas.save(); canvas.rotate(i * 12 + (float) Math.sin(time) * 3, cx, cy);
            float r = size * (1 + i * .18f); path.reset(); path.moveTo(cx, cy - r);
            path.lineTo(cx + r, cy); path.lineTo(cx, cy + r); path.lineTo(cx - r, cy); path.close();
            canvas.drawPath(path, paint); canvas.restoreToCount(save); paint.setColor(skin.accent);
        }
        for (int i = 0; i < 7; i++) {
            float x = (time * 70*density + i * width / 7) % width;
            canvas.drawLine(x, height * .18f, Math.min(width, x + 30*density), height * .18f, paint);
        }
    }
    private void flower(Canvas canvas, float cx, float cy, float size, float time, SkinSpec skin) {
        paint.setColor(skin.accent); paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(2*density);
        float breath = 1 + (float) Math.sin(time * 1.2) * .06f;
        for (int i = 0; i < 6; i++) {
            int save = canvas.save(); canvas.rotate(i * 60 + time * 3, cx, cy);
            canvas.drawOval(cx - size * .3f, cy - size * breath, cx + size * .3f, cy - size * .05f, paint);
            canvas.restoreToCount(save);
        }
        paint.setStyle(Paint.Style.FILL); canvas.drawCircle(cx, cy, size * .12f, paint);
    }
    private void meters(Canvas canvas, float cx, float cy, float size, float time, SkinSpec skin) {
        paint.setStyle(Paint.Style.FILL);
        for (int i = 0; i < 12; i++) {
            int level = 3 + (int) (3 + 3 * Math.sin(time * 2 + i * .55));
            for (int j = 0; j < 9; j++) {
                paint.setColor(j < level ? skin.accent : SkinSpec.blend(skin.surface, skin.accent, .15f));
                float x = cx - size + i * size * 2 / 12, y = cy + 25*density - j * 7*density;
                canvas.drawRect(x, y, x + size * 2 / 12 - 3*density, y + 4*density, paint);
            }
        }
    }
}

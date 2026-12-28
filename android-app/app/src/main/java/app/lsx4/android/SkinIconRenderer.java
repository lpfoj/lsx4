package app.lsx4.android;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Typeface;

final class SkinIconRenderer {
    private static final String[][] CLASSIC_PIXELS = {
            {"01111110", "12777721", "12222221", "17717771", "17317371", "17717771", "17777771", "01111110"},
            {"00111100", "01233210", "12377321", "12377321", "01233210", "00111140", "00000441", "00000011"},
            {"22222010", "20000051", "22220051", "20000051", "22200051", "20000555", "22000050", "00000000"},
            {"01110000", "14441110", "14444441", "17777441", "14444541", "14445551", "14444541", "01111110"},
            {"00100100", "61111666", "00100100", "66661116", "00100100", "61116666", "00100100", "00000000"}
    };
    private static final String[][] POCKET_PIXELS = {
            {"11111111", "10000001", "10110101", "10110101", "10000001", "10110101", "10000001", "11111111"},
            {"00111000", "01000100", "10000010", "10000010", "10000010", "01000100", "00111010", "00000001"},
            {"11111000", "00000010", "11110010", "00000010", "11100010", "00000111", "11000010", "00000000"},
            {"00011000", "00011000", "00011000", "11111111", "11111111", "00011000", "00011000", "00011000"},
            {"00100100", "00100100", "11100111", "01111110", "00111100", "01111110", "11100111", "00100100"}
    };
    private static final String[] COMMANDS = {"ls", "/?", "az", "+", "cfg"};
    private static final int[] CLASSIC_COLORS = {0, 0xff18212b, 0xff1646a0, 0xff80d6ff,
            0xffffd448, 0xff126b37, 0xff696969, 0xfff9ffff};
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final RectF box = new RectF();
    private final float density;

    SkinIconRenderer(float density) { this.density = density; }

    void button(Canvas canvas, RectF bounds, SkinSpec skin, boolean focused, boolean pressed) {
        int save = canvas.save();
        canvas.clipRect(bounds);
        float d = density;
        paint.setAntiAlias(true); paint.setStyle(Paint.Style.FILL);
        paint.setColor(focused || pressed ? skin.raised : skin.surface);
        if (skin == SkinSpec.CLASSIC98 || skin == SkinSpec.INK || skin == SkinSpec.POCKET
                || skin == SkinSpec.ANALOG) {
            canvas.drawRect(bounds, paint);
            paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(d);
            paint.setColor(skin == SkinSpec.CLASSIC98 ? (pressed ? 0xff555555 : 0xffffffff)
                    : focused ? skin.accent : skin.muted());
            canvas.drawLine(bounds.left + d, bounds.bottom - d, bounds.left + d, bounds.top + d, paint);
            canvas.drawLine(bounds.left + d, bounds.top + d, bounds.right - d, bounds.top + d, paint);
            paint.setColor(skin == SkinSpec.CLASSIC98 ? (pressed ? 0xffffffff : 0xff555555) : skin.accent);
            canvas.drawLine(bounds.right - d, bounds.top + d, bounds.right - d, bounds.bottom - d, paint);
            canvas.drawLine(bounds.left + d, bounds.bottom - d, bounds.right - d, bounds.bottom - d, paint);
            if (skin == SkinSpec.ANALOG) {
                paint.setStyle(Paint.Style.FILL); paint.setColor(focused ? skin.accent : skin.muted());
                canvas.drawRect(bounds.left + 5*d, bounds.top + 4*d, bounds.left + 10*d, bounds.top + 6*d, paint);
            }
        } else if (skin == SkinSpec.ORBITAL) {
            path.reset(); path.moveTo(bounds.left + 7*d, bounds.top);
            path.lineTo(bounds.right, bounds.top); path.lineTo(bounds.right, bounds.bottom - 7*d);
            path.lineTo(bounds.right - 7*d, bounds.bottom); path.lineTo(bounds.left, bounds.bottom);
            path.lineTo(bounds.left, bounds.top + 7*d); path.close(); canvas.drawPath(path, paint);
            paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(d); paint.setColor(skin.accent);
            canvas.drawPath(path, paint);
        } else if (skin == SkinSpec.ARCHIVE) {
            box.set(bounds.left + 2*d, bounds.top + 4*d, bounds.right - 2*d, bounds.bottom);
            canvas.drawRoundRect(box, 2*d, 2*d, paint);
            paint.setColor(skin.raised); canvas.drawRect(bounds.left + 5*d, bounds.top,
                    bounds.centerX(), bounds.top + 5*d, paint);
            paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(d); paint.setColor(skin.muted());
            canvas.drawRoundRect(box, 2*d, 2*d, paint);
        } else if (skin == SkinSpec.GARDEN) {
            box.set(bounds); box.inset(2*d, d);
            canvas.drawRoundRect(box, 15*d, 15*d, paint);
            paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(d);
            paint.setColor(focused ? skin.accent : SkinSpec.blend(skin.surface, skin.accent, .35f));
            canvas.drawRoundRect(box, 15*d, 15*d, paint);
        } else {
            if (focused || pressed) canvas.drawRect(bounds, paint);
            paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(d);
            paint.setColor(focused ? skin.accent : skin.muted());
            if (skin == SkinSpec.BLUEPRINT) {
                canvas.drawLine(bounds.left + 3*d, bounds.top + 7*d, bounds.left + 3*d, bounds.top, paint);
                canvas.drawLine(bounds.left + 3*d, bounds.top, bounds.left + 10*d, bounds.top, paint);
                canvas.drawLine(bounds.right - 3*d, bounds.bottom - 7*d, bounds.right - 3*d, bounds.bottom, paint);
            } else if (skin == SkinSpec.TERMINAL) {
                canvas.drawLine(bounds.left + 3*d, bounds.top + 3*d, bounds.left + 3*d, bounds.bottom - 3*d, paint);
                canvas.drawLine(bounds.left + 3*d, bounds.bottom - 3*d, bounds.left + 8*d, bounds.bottom - 3*d, paint);
                canvas.drawLine(bounds.right - 3*d, bounds.top + 3*d, bounds.right - 8*d, bounds.top + 3*d, paint);
            } else {
                paint.setColor(0xfff48bd7);
                canvas.drawLine(bounds.left + 4*d, bounds.bottom - 2*d, bounds.right - 4*d, bounds.bottom - 2*d, paint);
                if (focused) {
                    paint.setColor(skin.accent);
                    canvas.drawLine(bounds.left + 4*d, bounds.top + d, bounds.right - 4*d, bounds.top + d, paint);
                }
            }
        }
        canvas.restoreToCount(save);
    }

    void draw(Canvas canvas, SkinSpec skin, int function, float cx, float cy, float size) {
        if (function < 0 || function >= 5 || skin == SkinSpec.ORIGINAL || size <= 0) return;
        int save = canvas.save();
        canvas.translate(cx - size * .5f, cy - size * .5f); canvas.scale(size / 32f, size / 32f);
        paint.setAntiAlias(true); paint.setColor(skin.foreground); paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(2); paint.setStrokeJoin(Paint.Join.ROUND); paint.setStrokeCap(Paint.Cap.ROUND);
        switch (skin) {
            case CLASSIC98: pixels(canvas, CLASSIC_PIXELS[function], true, skin.foreground); break;
            case POCKET: pixels(canvas, POCKET_PIXELS[function], false, skin.foreground); break;
            case TERMINAL:
                paint.setStyle(Paint.Style.FILL); paint.setTypeface(UiSkin.font(skin, Typeface.BOLD));
                paint.setTextSize(function == 4 ? 14 : 19); paint.setTextAlign(Paint.Align.CENTER);
                canvas.drawText(COMMANDS[function], 16, 22, paint);
                paint.setTextAlign(Paint.Align.LEFT);
                canvas.drawRect(3, 26, 8, 28, paint);
                break;
            case ORBITAL: orbital(canvas, function, skin); break;
            case BLUEPRINT:
                paint.setColor(SkinSpec.blend(skin.surface, skin.accent, .55f)); paint.setStrokeWidth(.8f);
                canvas.drawCircle(16, 16, 14, paint);
                canvas.drawLine(0, 16, 5, 16, paint); canvas.drawLine(27, 16, 32, 16, paint);
                canvas.drawLine(16, 0, 16, 5, paint); canvas.drawLine(16, 27, 16, 32, paint);
                paint.setColor(skin.foreground); paint.setStrokeWidth(1.4f); outline(canvas, function, false);
                break;
            case ARCHIVE: archive(canvas, function); break;
            case TOKYO:
                canvas.translate(1.2f, .7f); paint.setColor(0xfff48bd7); paint.setStrokeWidth(3);
                outline(canvas, function, false); canvas.translate(-2.4f, -.7f);
                paint.setColor(skin.accent); paint.setStrokeWidth(1.5f); outline(canvas, function, false);
                break;
            case INK:
                paint.setStrokeWidth(3.2f); paint.setStrokeJoin(Paint.Join.MITER);
                outline(canvas, function, false);
                paint.setStrokeWidth(1); canvas.drawLine(2, 4, 5, 6, paint);
                canvas.drawLine(27, 26, 30, 29, paint);
                break;
            case GARDEN: garden(canvas, function); break;
            case ANALOG: analog(canvas, function, skin); break;
            default: break;
        }
        canvas.restoreToCount(save);
    }

    private void pixels(Canvas canvas, String[] rows, boolean colored, int foreground) {
        paint.setAntiAlias(false); paint.setStyle(Paint.Style.FILL);
        for (int y = 0; y < rows.length; y++) for (int x = 0; x < rows[y].length(); x++) {
            int pixel = rows[y].charAt(x) - '0'; if (pixel == 0) continue;
            paint.setColor(colored ? CLASSIC_COLORS[pixel] : foreground);
            canvas.drawRect(x * 4, y * 4, x * 4 + 4, y * 4 + 4, paint);
        }
        paint.setAntiAlias(true);
    }

    private void outline(Canvas canvas, int function, boolean rounded) {
        switch (function) {
            case 0:
                if (rounded) canvas.drawRoundRect(4, 5, 28, 27, 4, 4, paint);
                else canvas.drawRect(4, 5, 28, 27, paint);
                canvas.drawLine(4, 11, 28, 11, paint); canvas.drawLine(12, 11, 12, 27, paint);
                canvas.drawLine(12, 19, 28, 19, paint); break;
            case 1:
                canvas.drawCircle(13, 13, 8, paint); canvas.drawLine(19, 19, 28, 28, paint); break;
            case 2:
                canvas.drawLine(4, 7, 19, 7, paint); canvas.drawLine(4, 14, 15, 14, paint);
                canvas.drawLine(4, 21, 11, 21, paint); canvas.drawLine(25, 5, 25, 27, paint);
                canvas.drawLine(21, 23, 25, 27, paint); canvas.drawLine(25, 27, 29, 23, paint); break;
            case 3:
                canvas.drawLine(16, 5, 16, 27, paint); canvas.drawLine(5, 16, 27, 16, paint); break;
            case 4:
                for (int i = 0; i < 3; i++) {
                    int x = 7 + i * 9, y = i == 1 ? 22 : 10;
                    canvas.drawLine(x, 4, x, y - 4, paint); canvas.drawLine(x, y + 4, x, 28, paint);
                    canvas.drawCircle(x, y, 3, paint);
                }
                break;
            default: break;
        }
    }

    private void orbital(Canvas canvas, int function, SkinSpec skin) {
        paint.setColor(skin.accent); paint.setStrokeWidth(1.5f);
        if (function == 4) {
            canvas.drawCircle(16, 16, 8, paint); canvas.drawCircle(16, 16, 3, paint);
            for (int i = 0; i < 8; i++) {
                int save = canvas.save(); canvas.rotate(i * 45, 16, 16);
                canvas.drawLine(16, 3, 16, 6, paint); canvas.restoreToCount(save);
            }
        } else {
            outline(canvas, function, false);
            paint.setStyle(Paint.Style.FILL); paint.setColor(skin.foreground);
            canvas.drawRect(1, 28, 4, 31, paint); canvas.drawRect(6, 28, 9, 31, paint);
        }
    }

    private void archive(Canvas canvas, int function) {
        paint.setStrokeWidth(1.8f); paint.setStrokeCap(Paint.Cap.SQUARE);
        if (function == 0) {
            for (int i = 0; i < 3; i++) {
                int y = 3 + i * 9; canvas.drawRect(4, y, 28, y + 8, paint);
                canvas.drawLine(13, y + 3, 19, y + 3, paint);
            }
        } else if (function == 3) {
            path.reset(); path.moveTo(3, 10); path.lineTo(3, 5); path.lineTo(13, 5);
            path.lineTo(17, 9); path.lineTo(29, 9); path.lineTo(29, 27);
            path.lineTo(3, 27); path.close(); canvas.drawPath(path, paint);
            canvas.drawLine(19, 13, 19, 23, paint); canvas.drawLine(14, 18, 24, 18, paint);
        } else if (function == 4) {
            path.reset(); path.moveTo(8, 3); path.lineTo(4, 10); path.lineTo(9, 15);
            path.lineTo(23, 29); path.lineTo(29, 23); path.lineTo(15, 9);
            path.lineTo(10, 10); path.close(); canvas.drawPath(path, paint);
        } else outline(canvas, function, true);
    }

    private void leaf(Canvas canvas, float x, float y, float rotation) {
        int save = canvas.save(); canvas.rotate(rotation, x, y);
        path.reset(); path.moveTo(x - 4, y + 4); path.cubicTo(x - 7, y - 5, x + 3, y - 9, x + 6, y - 6);
        path.cubicTo(x + 9, y + 2, x, y + 7, x - 4, y + 4); canvas.drawPath(path, paint);
        canvas.drawLine(x - 4, y + 4, x + 3, y - 3, paint); canvas.restoreToCount(save);
    }

    private void garden(Canvas canvas, int function) {
        paint.setStrokeWidth(1.8f);
        if (function == 3) {
            canvas.drawLine(16, 9, 16, 28, paint); canvas.drawLine(6, 18, 26, 18, paint);
            leaf(canvas, 20, 8, 15);
        } else if (function == 4) {
            for (int i = 0; i < 6; i++) {
                int save = canvas.save(); canvas.rotate(i * 60, 16, 16);
                canvas.drawOval(12, 2, 20, 13, paint); canvas.restoreToCount(save);
            }
            canvas.drawCircle(16, 16, 4, paint);
        } else if (function == 2) {
            for (int i = 0; i < 3; i++) {
                int y = 7 + i * 9; canvas.drawLine(4, y, 25 - i * 6, y, paint);
                canvas.drawCircle(25 - i * 6, y, 2, paint);
            }
        } else {
            outline(canvas, function, true);
            if (function == 0) leaf(canvas, 24, 7, 25);
        }
    }

    private void analog(Canvas canvas, int function, SkinSpec skin) {
        paint.setColor(skin.accent);
        if (function == 0) {
            canvas.drawRoundRect(3, 4, 29, 28, 2, 2, paint);
            for (int i = 0; i < 4; i++) canvas.drawLine(8 + i * 5, 23, 8 + i * 5, 9 + i * 3, paint);
        } else if (function == 4) {
            for (int i = 0; i < 3; i++) {
                int x = 7 + i * 9, y = i == 1 ? 22 : 10;
                canvas.drawLine(x, 4, x, 28, paint); paint.setStyle(Paint.Style.FILL);
                canvas.drawRoundRect(x - 3, y - 3, x + 3, y + 3, 1, 1, paint); paint.setStyle(Paint.Style.STROKE);
            }
        } else if (function == 3) {
            canvas.drawCircle(16, 16, 12, paint); canvas.drawCircle(16, 16, 9, paint);
            canvas.drawLine(16, 11, 16, 21, paint); canvas.drawLine(11, 16, 21, 16, paint);
        } else {
            outline(canvas, function, true);
            if (function == 1) {
                paint.setColor(skin.foreground); paint.setStrokeWidth(1);
                canvas.drawLine(13, 6, 13, 10, paint); canvas.drawLine(6, 13, 10, 13, paint);
            }
        }
    }
}

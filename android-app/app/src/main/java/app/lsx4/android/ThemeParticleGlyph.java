package app.lsx4.android;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;


final class ThemeParticleGlyph {
    private final AndroidMenuGlyph androidGlyph = new AndroidMenuGlyph();
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path petal = new Path();
    private final Path leaf = new Path();

    ThemeParticleGlyph() {
        petal.moveTo(0, -1);
        petal.quadTo(.8f, -.3f, 0, .5f);
        petal.quadTo(-.8f, -.3f, 0, -1);
        petal.close();

        leaf.moveTo(0, -1);
        leaf.lineTo(.25f, -.6f);
        leaf.lineTo(.7f, -.5f);
        leaf.lineTo(.4f, -.2f);
        leaf.lineTo(.8f, .1f);
        leaf.lineTo(.3f, .4f);
        leaf.lineTo(.1f, .7f);
        leaf.lineTo(0, .9f);
        leaf.lineTo(-.1f, .7f);
        leaf.lineTo(-.3f, .4f);
        leaf.lineTo(-.8f, .1f);
        leaf.lineTo(-.4f, -.2f);
        leaf.lineTo(-.7f, -.5f);
        leaf.lineTo(-.25f, -.6f);
        leaf.close();
    }

    static float fallSpeed(PlayStationHomeView.Theme theme) {
        if (theme.particle == PlayStationHomeView.PARTICLE_PETAL) return .7f;
        if (theme.particle == PlayStationHomeView.PARTICLE_LEAF) return .5f;
        return 1f;
    }

    static int color(PlayStationHomeView.Theme theme, int index) {
        if (theme.particle == PlayStationHomeView.PARTICLE_CIRCLE) return theme.primary;
        switch (index % 3) {
            case 1: return theme.glow;
            case 2: return theme.particle == PlayStationHomeView.PARTICLE_PETAL
                    ? 0xffffaec9 : 0xffb22222;
            default: return theme.primary;
        }
    }

    void draw(Canvas canvas, int type, float x, float y, float size, float rotation, int color) {
        if (type == PlayStationHomeView.PARTICLE_CIRCLE) {
            androidGlyph.draw(canvas, x, y, size, rotation, color);
            return;
        }
        int save = canvas.save();
        canvas.translate(x, y);
        canvas.rotate(rotation);
        canvas.scale(size * .5f, size * .5f);
        paint.setColor(color);
        canvas.drawPath(type == PlayStationHomeView.PARTICLE_PETAL ? petal : leaf, paint);
        canvas.restoreToCount(save);
    }
}

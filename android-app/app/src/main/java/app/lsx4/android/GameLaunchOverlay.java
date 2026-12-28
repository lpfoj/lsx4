package app.lsx4.android;

import android.animation.ValueAnimator;
import android.app.Activity;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Shader;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import java.util.Random;


final class GameLaunchOverlay extends View {
    static final String EXTRA_THEME = "app.lsx4.ui.theme";
    static final String EXTRA_MUSIC = "app.lsx4.ui.music";
    static final String EXTRA_EFFECTS = "app.lsx4.ui.effects";
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path wave = new Path();
    private final float[] pose = new float[5];
    private final ThemeParticleGlyph glyph = new ThemeParticleGlyph();
    private final PlayStationHomeView.Theme theme;
    private final LaunchTransitionState state;
    private final LaunchParticleField field;
    private final MenuSoundEngine sounds;
    private final SharedPreferences timings;
    private final String timingKey;
    private final long started = SystemClock.uptimeMillis();
    private final boolean reduced;
    private final int themeIndex;
    private final SkinLaunchRenderer skinRenderer;
    private final String gameTitle;
    private Shader gradient;
    private boolean active, failed, released, completing;
    static void inherit(Activity source, android.content.Intent target) {
        SharedPreferences menu = source.getSharedPreferences("lsx4_library_layout", 0);
        boolean remote = source instanceof GameActivity || source instanceof OverlayEditorActivity
                || source instanceof DeviceInfoActivity;
        int theme = menu.getInt("launcher_home_theme_v1", 0);
        boolean music = menu.getBoolean(MenuSoundEngine.KEY_MUSIC, true);
        boolean effects = menu.getBoolean(UiSkin.EFFECTS_KEY, true);
        if (remote) {
            theme = source.getIntent().getIntExtra(EXTRA_THEME, theme);
            music = source.getIntent().getBooleanExtra(EXTRA_MUSIC, music);
            effects = source.getIntent().getBooleanExtra(EXTRA_EFFECTS, effects);
        }
        target.putExtra(EXTRA_THEME, theme); target.putExtra(EXTRA_MUSIC, music);
        target.putExtra(EXTRA_EFFECTS, effects);
    }
    GameLaunchOverlay(Activity activity, String titleId) {
        super(activity);
        SharedPreferences menu = activity.getSharedPreferences("lsx4_library_layout", 0);
        int selected = activity.getIntent().getIntExtra(EXTRA_THEME, menu.getInt("launcher_home_theme_v1", 0));
        themeIndex = SkinSpec.availableTheme(selected);
        gameTitle = LaunchTitle.clean(activity.getIntent().getStringExtra(GameProfileSettings.EXTRA_GAME_TITLE),
                activity.getString(R.string.game_profile_unnamed_title));
        theme = PlayStationHomeView.THEMES[themeIndex];
        skinRenderer = new SkinLaunchRenderer(getResources().getDisplayMetrics().density);
        Random random = new Random();
        int prior = menu.getInt("launch_particle_style_v1", -1);
        int style = prior < 0 ? random.nextInt(3) : (prior + 1 + random.nextInt(2)) % 3;
        menu.edit().putInt("launch_particle_style_v1", style).apply();
        field = new LaunchParticleField(random.nextLong(), style);
        timings = activity.getSharedPreferences("lsx4_launch_timings", 0);
        timingKey = titleId != null && titleId.matches("[A-Z0-9]{9}") ? titleId : "default";
        state = new LaunchTransitionState(started, timings.getLong(timingKey, 8000));
        reduced = !ValueAnimator.areAnimatorsEnabled()
                || !activity.getIntent().getBooleanExtra(EXTRA_EFFECTS, menu.getBoolean(UiSkin.EFFECTS_KEY, true));
        boolean music = activity.getIntent().getBooleanExtra(EXTRA_MUSIC, menu.getBoolean(MenuSoundEngine.KEY_MUSIC, true));
        sounds = new MenuSoundEngine(activity, menu, true, music, themeIndex);
        setContentDescription(gameTitle + ". " + activity.getString(R.string.game_launch_animation));
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        setClickable(false); setFocusable(false); setElevation(dp(40));
    }
    void setActive(boolean value) {
        active = value;
        sounds.setAmbientActive(value && !failed && !released);
        if (value && !released) invalidate();
    }
    void firstFrame() {
        if (failed || released) return;
        long now = SystemClock.uptimeMillis();
        if (!state.firstFrame(now, !reduced)) return;
        long measured = state.loadingMillis(now), prior = timings.getLong(timingKey, 0);
        timings.edit().putLong(timingKey, prior <= 0 ? measured : Math.round(prior * .35 + measured * .65)).apply();
        invalidate();
    }
    void fail() { failed = true; sounds.setAmbientActive(false); invalidate(); }
    boolean finished() { return released; }
    void release() { if (released) return; released = true; active = false; sounds.release(); }
    @Override protected void onDetachedFromWindow() { release(); super.onDetachedFromWindow(); }
    @Override protected void onSizeChanged(int w, int h, int oldW, int oldH) {
        if (w > 0 && h > 0) gradient = new LinearGradient(0, 0, w, h,
                new int[]{theme.gradientStart, theme.background, theme.gradientEnd}, null, Shader.TileMode.CLAMP);
    }
    @Override protected void onDraw(Canvas canvas) {
        if (released || gradient == null) return;
        long now = SystemClock.uptimeMillis();
        if (state.complete(now)) {
            if (!completing) { completing = true; post(() -> {
                release(); if (getParent() instanceof ViewGroup) ((ViewGroup) getParent()).removeView(this);
            }); }
            return;
        }
        float width = getWidth(), height = getHeight(), time = reduced ? 0 : (now - started) / 1000f;
        float blend = (float) state.blend(now), eased = 1 - (float) Math.pow(1 - blend, 5);
        float approach = 1 + (float) state.progress(now) * 1.6f;
        boolean themed = SkinSpec.forTheme(themeIndex) != SkinSpec.ORIGINAL;
        float scale = reduced ? 1 : themed ? 1 + eased * .12f : approach + (5 - approach) * eased;
        int save = canvas.save(); canvas.scale(scale, scale, width / 2, height / 2);
        if (themed) {
            skinRenderer.draw(canvas, getWidth(), getHeight(), themeIndex, time, reduced,
                    getContext().getString(R.string.game_launch_animation), gameTitle);
        } else {
            paint.setColor(0xffffffff); paint.setShader(gradient);
            canvas.drawRect(0, 0, width, height, paint); paint.setShader(null);
            paint.setStyle(Paint.Style.STROKE); paint.setStrokeCap(Paint.Cap.ROUND);
            for (int band = 0; band < 3; band++) {
                wave.reset();
                for (int segment = 0; segment <= 48; segment++) {
                    float x = -width * .1f + segment * width * 1.2f / 48;
                    float y = height * (.46f + band * .065f)
                            + (float) Math.sin(x / width * 6.28f + time * (.3f + band * .025f)) * height * .09f;
                    if (segment == 0) wave.moveTo(x, y); else wave.lineTo(x, y);
                }
                for (int layer = 3; layer >= 1; layer--) {
                    paint.setColor((theme.primary & 0xffffff) | (10 + (3 - layer) * 6) << 24);
                    paint.setStrokeWidth(height * (.018f + layer * .026f)); canvas.drawPath(wave, paint);
                }
            }
            paint.setStyle(Paint.Style.FILL);
            for (int index = 0; index < LaunchParticleField.COUNT; index++) {
                field.pose(index, time, reduced, pose);
                int color = (ThemeParticleGlyph.color(theme, index) & 0xffffff) | Math.round(pose[3] * 255) << 24;
                glyph.draw(canvas, theme.particle, width * pose[0], height * pose[1], dp(pose[4]), pose[2], color);
            }
        }
        canvas.restoreToCount(save);
        paint.setColor(Math.round(eased * 255) << 24); canvas.drawRect(0, 0, width, height, paint);
        sounds.setAmbientLevel(1 - blend);
        if (state.ready()) setAlpha((float) state.opacity(now));
        if (active && !failed && isShown() && getWindowVisibility() == VISIBLE && (!reduced || state.ready()))
            postInvalidateDelayed(state.ready() ? 16 : 33);
    }
    private float dp(float value) { return value * getResources().getDisplayMetrics().density; }
}

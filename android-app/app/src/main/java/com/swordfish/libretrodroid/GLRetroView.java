package com.swordfish.libretrodroid;

import android.app.Activity;
import android.opengl.GLSurfaceView;
import android.util.AtomicFile;
import android.util.Log;
import java.io.File;
import java.io.FileOutputStream;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;


public final class GLRetroView extends GLSurfaceView implements GLSurfaceView.Renderer {
    private final Activity activity;
    private final String core, game, system, saves;
    private final Variable[] variables;
    private final Runnable failed;
    private final File sram;
    private boolean created, loaded, aborted, released, surfacePaused;
    private volatile boolean foreground;
    private long frames, windowStart;
    private final java.util.function.Consumer<String> statistics;
    private volatile float aspect = 4f / 3f;

    public GLRetroView(Activity activity, String core, String game, File system, File saves,
            Variable[] variables, Runnable failed, java.util.function.Consumer<String> statistics) {
        super(activity); this.activity = activity; this.core = core; this.game = game;
        this.system = system.getAbsolutePath(); this.saves = saves.getAbsolutePath();
        this.variables = variables; this.failed = failed; this.statistics = statistics;
        sram = new File(saves, "memory.srm");
        setEGLContextClientVersion(3); setPreserveEGLContextOnPause(true); setRenderer(this); setKeepScreenOn(true);
    }

    @Override public void onSurfaceCreated(GL10 gl, EGLConfig config) {
        safely(() -> {
            if (!created) {
                LibretroDroid.create(3, core, system, saves, variables, new GLRetroShader(), 60f,
                        true, false, false, activity.getResources().getConfiguration().getLocales().get(0).getLanguage());
                created = true;
                LibretroDroid.setRumbleEnabled(false);
                LibretroDroid.loadGameFromPath(game);
                loaded = true;
                if (sram.isFile() && sram.length() > 0 && sram.length() <= 16 * 1024 * 1024)
                    LibretroDroid.unserializeSRAM(java.nio.file.Files.readAllBytes(sram.toPath()));
                LibretroDroid.setControllerType(0, core.contains("pcsx_rearmed") ? 517 : 1);
                Log.i("LSX4.Retro", "CORE_LOADED " + new File(core).getName() + " GLES=" + gl.glGetString(GL10.GL_VERSION));
            }
            LibretroDroid.onSurfaceCreated();
            refreshAspectRatio();
            if (foreground) LibretroDroid.resume();
        });
    }
    @Override public void onSurfaceChanged(GL10 gl, int width, int height) { safely(() -> LibretroDroid.onSurfaceChanged(width, height)); }
    @Override public void onDrawFrame(GL10 gl) {
        if (!loaded || !foreground || released || aborted) return;
        safely(() -> {
            LibretroDroid.step(this);
            long now = android.os.SystemClock.elapsedRealtime();
            if (windowStart == 0) windowStart = now;
            frames++;
            if (now - windowStart >= 2000) {
                float rate = frames * 1000f / (now - windowStart);
                String text = String.format(java.util.Locale.ROOT, "%.1f FPS", rate);
                Log.i("LSX4.Retro", "CORE_FRAMES " + text);
                activity.runOnUiThread(() -> statistics.accept(text)); frames = 0; windowStart = now;
            }
        });
    }
    public void refreshAspectRatio() {
        float value = LibretroDroid.getAspectRatio();
        if (value > .5f && value < 3f) { aspect = value; post(this::requestLayout); }
    }
    @Override protected void onMeasure(int widthSpec, int heightSpec) {
        int width = MeasureSpec.getSize(widthSpec), height = MeasureSpec.getSize(heightSpec);
        if (width > height * aspect) width = Math.round(height * aspect);
        else height = Math.round(width / aspect);
        setMeasuredDimension(width, height);
    }
    public void sendRumbleEvent(int port, float weak, float strong) {                }
    public void key(int action, int code) { queueEvent(() -> { if (loaded && !released) safely(() -> LibretroDroid.onKeyEvent(0, action, code)); }); }
    public void axis(int source, float x, float y) { queueEvent(() -> { if (loaded && !released) safely(() -> LibretroDroid.onMotionEvent(0, source, x, y)); }); }
    public void resumeGame() {
        if (released) return;
        surfacePaused = false;
        foreground = true; onResume();
        queueEvent(() -> { if (loaded && !released) safely(() -> LibretroDroid.resume()); });
    }
    public void pauseGame(boolean finish) {
        foreground = false;
        if (released || surfacePaused && !finish) return;
        if (surfacePaused) { onResume(); surfacePaused = false; }
        CountDownLatch stopped = new CountDownLatch(1);
        queueEvent(() -> {
            try {
                if (created && !released) {
                    LibretroDroid.pause();
                    try { if (loaded) save(); }
                    finally { if (finish) { LibretroDroid.destroy(); released = true; loaded = false; } }
                }
            } catch (Exception | LinkageError error) {
                Log.e("LSX4.Retro", "Core shutdown", error);
            } finally { stopped.countDown(); }
        });
        try { if (!stopped.await(1800, TimeUnit.MILLISECONDS)) Log.w("LSX4.Retro", "GL pause pending"); }
        catch (InterruptedException interrupted) { Thread.currentThread().interrupt(); }
        onPause();
        surfacePaused = true;
    }
    private void save() throws Exception {
        byte[] bytes = LibretroDroid.serializeSRAM();
        if (bytes == null || bytes.length == 0) return;
        AtomicFile atomic = new AtomicFile(sram); FileOutputStream output = null;
        try { output = atomic.startWrite(); output.write(bytes); atomic.finishWrite(output); }
        catch (Exception error) { atomic.failWrite(output); throw error; }
    }
    private interface Work { void run() throws Exception; }
    private void safely(Work work) {
        if (aborted) return;
        try { work.run(); }
        catch (Exception | LinkageError error) {
            aborted = true; Log.e("LSX4.Retro", "Core failure", error);
            activity.runOnUiThread(failed);
        }
    }
}

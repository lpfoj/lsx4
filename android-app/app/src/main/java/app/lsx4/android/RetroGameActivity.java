package app.lsx4.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.hardware.input.InputManager;
import android.os.Bundle;
import android.view.Gravity;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.WindowManager;
import android.widget.CheckBox;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.SeekBar;
import android.widget.TextView;
import com.swordfish.libretrodroid.GLRetroView;
import com.swordfish.libretrodroid.Variable;
import java.io.File;
import java.io.InputStream;
import java.io.FileOutputStream;


public final class RetroGameActivity extends Activity implements InputManager.InputDeviceListener {
    private GLRetroView game;
    private MainActivity.DualShockOverlayView overlay;
    private SharedPreferences preferences;
    private InputManager input;
    private String platform;
    private boolean paused, closed, menuOpen;
    private AlertDialog menu;
    private final float[] axes = new float[4];

    @Override protected void attachBaseContext(android.content.Context base) {
        super.attachBaseContext(AppLocale.wrap(base));
    }
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        platform = getIntent().getStringExtra("retro_platform");
        if (!RetroPlatform.allowed(getPackageName(), platform)) { finish(); return; }
        RetroLibrary.Entry entry = null;
        for (RetroLibrary.Entry candidate : RetroLibrary.entries(this))
            if (candidate.id.equals(getIntent().getStringExtra("retro_id")) && platform.equals(candidate.platform)) entry = candidate;
        if (entry == null) { finish(); return; }
        preferences = SettingsActivity.prefs(this);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setRequestedOrientation(UiOrientation.gameRequested(this));
        getWindow().getDecorView().setSystemUiVisibility(5894);
        setVolumeControlStream(android.media.AudioManager.STREAM_MUSIC);
        File system = new File(getFilesDir(), "retro-system"), saves = new File(getFilesDir(), "retro-saves/" + entry.id);
        if ((!system.isDirectory() && !system.mkdirs()) || (!saves.isDirectory() && !saves.mkdirs())) { error(); return; }
        FrameLayout root = new FrameLayout(this); root.setBackgroundColor(0xff000000); setContentView(root);
        TextView progress = new TextView(this); progress.setText(R.string.retro_loading); progress.setTextColor(0xffffffff);
        progress.setGravity(Gravity.CENTER); root.addView(progress, new FrameLayout.LayoutParams(-1, -1));
        RetroLibrary.Entry selected = entry;
        new Thread(() -> {
            try {
                if ("psp".equals(platform) && getSharedPreferences("lsx4_retro", 0).getInt("psp_assets_version", -1) != BuildConfig.VERSION_CODE) {
                    copyAssets("retro/PPSSPP", new File(system, "PPSSPP"));
                    getSharedPreferences("lsx4_retro", 0).edit().putInt("psp_assets_version", BuildConfig.VERSION_CODE).apply();
                }
                runOnUiThread(() -> {
                    if (closed || isFinishing() || isDestroyed()) return;
                    try {
                        game = new GLRetroView(this, new File(getApplicationInfo().nativeLibraryDir, RetroPlatform.core(platform)).getAbsolutePath(),
                                selected.game.getAbsolutePath(), system, saves, "psp".equals(platform)
                                ? new Variable[]{new Variable("ppsspp_cpu_core", "jit"), new Variable("ppsspp_internal_resolution", "480x272")}
                                : new Variable[]{new Variable("pcsx_rearmed_drc", "enabled")}, this::error,
                                text -> progress.setText(RetroPlatform.badge(platform) + "  " + text));
                        root.removeAllViews(); root.addView(game, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));
                        FrameLayout.LayoutParams fps = new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.CENTER_HORIZONTAL);
                        fps.topMargin = dp(8); progress.setText(RetroPlatform.badge(platform)); progress.setTextSize(9);
                        progress.setBackgroundColor(0x66000000); progress.setPadding(dp(6), dp(2), dp(6), dp(2)); root.addView(progress, fps);
                        installSharedOverlay(root);
                        input = (InputManager) getSystemService(INPUT_SERVICE);
                        if (input != null) input.registerInputDeviceListener(this, new android.os.Handler(android.os.Looper.getMainLooper()));
                        refreshOverlay();
                        if (!paused) game.resumeGame();
                    } catch (Exception | LinkageError failure) { android.util.Log.e("LSX4.Retro", "Host load", failure); error(); }
                });
            } catch (Exception failure) { android.util.Log.e("LSX4.Retro", "Core assets", failure); runOnUiThread(this::error); }
        }, "lsx4-retro-assets").start();
    }

    private void installSharedOverlay(FrameLayout root) {
        overlay = new MainActivity.DualShockOverlayView(this, preferences, new MainActivity.DualShockOverlayView.InputSink() {
            public void button(int mask, boolean pressed) {
                if (mask == 0x10000 && pressed) { showMenu(); return; }
                int code = RetroPadInput.key(platform, mask);
                if (code >= 0) game.key(pressed ? KeyEvent.ACTION_DOWN : KeyEvent.ACTION_UP, code);
            }
            public void axis(int axis, int value, boolean verbose) {
                if (!RetroPadInput.hasAxis(platform, axis)) return;
                axes[axis] = RetroPadInput.axis(value);
                int pair = axis / 2;
                game.axis(pair + 1, axes[pair * 2], axes[pair * 2 + 1]);
            }
            public void touchpad(boolean pressed, float x, float y) {                                        }
        });
        root.addView(overlay, new FrameLayout.LayoutParams(-1, -1));
        MainActivity.GameMenuHandleView handle = new MainActivity.GameMenuHandleView(this);
        handle.setContentDescription(getString(R.string.game_menu_open));
        handle.setOpenRequest(this::showMenu);
        root.addView(handle, new FrameLayout.LayoutParams(dp(30), dp(100), Gravity.END | Gravity.CENTER_VERTICAL));
    }

    private void refreshOverlay() {
        if (overlay == null) return;
        overlay.reloadLayout();
        OverlayLayoutStore.State[] states = OverlayLayoutStore.readAll(preferences);
        for (OverlayLayoutStore.State state : states) {

            if (state.element == OverlayLayoutStore.TOUCHPAD || state.element == OverlayLayoutStore.PS)
                state.visible = false;
            if ("psp".equals(platform) && (state.element == OverlayLayoutStore.RIGHT_STICK
                    || state.element == OverlayLayoutStore.L2 || state.element == OverlayLayoutStore.R2))
                state.visible = false;
            if (state.element == OverlayLayoutStore.SHARE
                    && !preferences.contains(OverlayLayoutStore.visibleKey(OverlayLayoutStore.SHARE))) state.visible = true;
        }
        overlay.previewLayout(states);
        overlay.setAlpha((Math.max(20, Math.min(100, preferences.getInt(SettingsActivity.K_OVERLAY_OPACITY, 74))) / 100f) * (112f / 255f));
        boolean physical = false;
        for (int id : InputDevice.getDeviceIds()) {
            InputDevice device = InputDevice.getDevice(id);
            if (device != null && !device.isVirtual() && (device.supportsSource(InputDevice.SOURCE_GAMEPAD)
                    || device.supportsSource(InputDevice.SOURCE_JOYSTICK))) physical = true;
        }
        overlay.setVisibility(preferences.getBoolean(SettingsActivity.K_OVERLAY, true) && !physical ? android.view.View.VISIBLE : android.view.View.GONE);
    }

    private void showMenu() {
        if (game == null || menuOpen || closed || isFinishing()) return;
        menuOpen = true; overlay.resetAllInputs(); game.pauseGame(false);
        LinearLayout body = new LinearLayout(this); body.setOrientation(LinearLayout.VERTICAL); body.setPadding(dp(20), dp(8), dp(20), dp(8));
        CheckBox controls = new CheckBox(this); controls.setText(R.string.game_menu_overlay);
        controls.setChecked(preferences.getBoolean(SettingsActivity.K_OVERLAY, true));
        controls.setOnCheckedChangeListener((view, checked) -> { preferences.edit().putBoolean(SettingsActivity.K_OVERLAY, checked).apply(); refreshOverlay(); });
        body.addView(controls);
        TextView label = new TextView(this); label.setText(R.string.game_menu_opacity); body.addView(label);
        SeekBar opacity = new SeekBar(this); opacity.setMin(20); opacity.setMax(100);
        opacity.setProgress(Math.max(20, Math.min(100, preferences.getInt(SettingsActivity.K_OVERLAY_OPACITY, 74))));
        opacity.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onProgressChanged(SeekBar bar, int value, boolean user) {
                if (user) { preferences.edit().putInt(SettingsActivity.K_OVERLAY_OPACITY, value).apply(); refreshOverlay(); }
            }
            public void onStartTrackingTouch(SeekBar bar) {}
            public void onStopTrackingTouch(SeekBar bar) {}
        });
        body.addView(opacity);
        menu = new AlertDialog.Builder(this).setTitle(R.string.game_menu_title).setView(body)
                .setPositiveButton(R.string.game_menu_close, (dialog, which) -> {})
                .setNeutralButton(R.string.controls_customize_overlay, (dialog, which) -> startActivity(new Intent(this, RetroOverlayEditorActivity.class)))
                .setNegativeButton(R.string.game_menu_exit, (dialog, which) -> finish()).create();
        menu.setOnDismissListener(dialog -> { menuOpen = false; if (!closed && !paused && !isFinishing() && game != null) game.resumeGame(); });
        menu.show();
    }

    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        if (game != null && event.getKeyCode() == KeyEvent.KEYCODE_BUTTON_MODE) {
            if (event.getAction() == KeyEvent.ACTION_DOWN) showMenu(); return true;
        }
        if (game != null && !menuOpen && event.getKeyCode() != KeyEvent.KEYCODE_BACK
                && event.getKeyCode() != KeyEvent.KEYCODE_VOLUME_UP && event.getKeyCode() != KeyEvent.KEYCODE_VOLUME_DOWN) {
            game.key(event.getAction(), RetroPadInput.hardwareKey(event.getKeyCode())); return true;
        }
        return super.dispatchKeyEvent(event);
    }
    @Override public boolean onGenericMotionEvent(MotionEvent event) {
        if (game != null && !menuOpen && (event.getSource() & InputDevice.SOURCE_JOYSTICK) != 0) {
            game.axis(1, centered(event, MotionEvent.AXIS_X), centered(event, MotionEvent.AXIS_Y));
            if ("ps1".equals(platform)) {
                game.axis(2, centered(event, MotionEvent.AXIS_Z), centered(event, MotionEvent.AXIS_RZ));
                game.key(event.getAxisValue(MotionEvent.AXIS_LTRIGGER) > .5f ? 0 : 1, KeyEvent.KEYCODE_BUTTON_L2);
                game.key(event.getAxisValue(MotionEvent.AXIS_RTRIGGER) > .5f ? 0 : 1, KeyEvent.KEYCODE_BUTTON_R2);
            }
            game.axis(0, event.getAxisValue(MotionEvent.AXIS_HAT_X), event.getAxisValue(MotionEvent.AXIS_HAT_Y)); return true;
        }
        return super.onGenericMotionEvent(event);
    }
    private float centered(MotionEvent event, int axis) {
        InputDevice device = event.getDevice();
        InputDevice.MotionRange range = device == null ? null : device.getMotionRange(axis, event.getSource());
        float value = event.getAxisValue(axis);
        return Math.abs(value) <= (range == null ? .12f : Math.max(.08f, range.getFlat())) ? 0 : value;
    }
    @Override public void onBackPressed() { if (menu != null && menu.isShowing()) menu.dismiss(); else showMenu(); }
    @Override public void onInputDeviceAdded(int id) { refreshOverlay(); }
    @Override public void onInputDeviceRemoved(int id) { refreshOverlay(); }
    @Override public void onInputDeviceChanged(int id) { refreshOverlay(); }
    @Override protected void onResume() {
        super.onResume(); paused = false; refreshOverlay();
        if (game != null && !menuOpen) game.resumeGame();
    }
    @Override protected void onPause() {
        paused = true;
        if (overlay != null) overlay.resetAllInputs();
        if (game != null) game.pauseGame(isFinishing());
        super.onPause();
    }
    @Override protected void onDestroy() {
        closed = true;
        if (menu != null) menu.dismiss();
        if (input != null) input.unregisterInputDeviceListener(this);
        if (game != null) game.pauseGame(true);
        super.onDestroy();
    }
    private void error() {
        if (!isFinishing() && !isDestroyed()) new AlertDialog.Builder(this).setMessage(R.string.retro_launch_failed)
                .setPositiveButton(R.string.gold_welcome_close, (dialog, which) -> finish()).setOnCancelListener(dialog -> finish()).show();
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
    private void copyAssets(String from, File to) throws Exception {
        String[] names = getAssets().list(from);
        if (names != null && names.length > 0) {
            if (!to.isDirectory() && !to.mkdirs()) throw new java.io.IOException("Asset directory");
            for (String name : names) copyAssets(from + "/" + name, new File(to, name));
        } else {
            File temporary = new File(to.getParentFile(), to.getName() + ".lsx4-new");
            try {
                try (InputStream input = getAssets().open(from); FileOutputStream output = new FileOutputStream(temporary)) {
                    byte[] bytes = new byte[16384]; for (int n; (n = input.read(bytes)) != -1;) output.write(bytes, 0, n);
                    output.getFD().sync();
                }
                java.nio.file.Files.move(temporary.toPath(), to.toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING);
            } finally { temporary.delete(); }
        }
    }
}

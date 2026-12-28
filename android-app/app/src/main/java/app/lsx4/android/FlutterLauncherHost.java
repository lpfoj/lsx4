package app.lsx4.android;

import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.view.View;

import org.json.JSONArray;

import java.io.File;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import io.flutter.embedding.android.FlutterView;
import io.flutter.embedding.engine.FlutterEngine;
import io.flutter.embedding.engine.dart.DartExecutor;
import io.flutter.plugin.common.EventChannel;
import io.flutter.plugin.common.MethodCall;
import io.flutter.plugin.common.MethodChannel;
import io.flutter.plugin.platform.PlatformPlugin;






final class FlutterLauncherHost implements MethodChannel.MethodCallHandler, EventChannel.StreamHandler {
    static final String KEY_ENABLED = "flutter_launcher_v1";
    private static final String LAYOUT_PREFS = "lsx4_library_layout";
    private static final int MAX_ARTWORK_BYTES = 8 << 20;

    private static final Map<String, String> PREFERENCE_KEYS = Map.of(
            "ui.layout", "launcher_home_style_v1",
            "ui.theme", "launcher_home_theme_v1",
            "ui.sort", "game_sort_mode_v1",
            "ui.reverse", "game_sort_reversed_v1",
            "ui.manualOrder", "game_order_v1",
            "ui.music", "home_menu_music_v1",
            "ui.effects", "home_menu_sound_effects_v1",
            "ui.autoRotate", "ui_auto_rotate_v1",
            "ui.visualEffects", UiSkin.EFFECTS_KEY);

    private final MainActivity activity;
    private final LauncherUi launcher;
    private final FlutterEngine engine;
    private final FlutterView view;
    private final PlatformPlugin platform;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService io = Executors.newSingleThreadExecutor(r -> new Thread(r, "lsx4-flutter-host"));
    private EventChannel.EventSink events;

    static boolean enabled(Context context) {
        return context.getSharedPreferences(LAYOUT_PREFS, Context.MODE_PRIVATE).getBoolean(KEY_ENABLED,
                BuildConfig.LSX4_FLUTTER_LAUNCHER_DEFAULT);
    }

    static void setEnabled(Context context, boolean enabled) {
        context.getSharedPreferences(LAYOUT_PREFS, Context.MODE_PRIVATE).edit().putBoolean(KEY_ENABLED, enabled).apply();
    }

    FlutterLauncherHost(MainActivity activity, LauncherUi launcher) {
        this.activity = activity;
        this.launcher = launcher;
        engine = new FlutterEngine(activity);
        new MethodChannel(engine.getDartExecutor().getBinaryMessenger(), "app.lsx4/host").setMethodCallHandler(this);
        new EventChannel(engine.getDartExecutor().getBinaryMessenger(), "app.lsx4/host/events").setStreamHandler(this);
        engine.getDartExecutor().executeDartEntrypoint(DartExecutor.DartEntrypoint.createDefault());
        view = new FlutterView(activity);
        view.attachToFlutterEngine(engine);


        platform = new PlatformPlugin(activity, engine.getPlatformChannel(), () -> {
            activity.leaveLauncher();
            return true;
        });
        launcher.setLibraryListener(() -> emit(Map.of("type", "libraryChanged")));
        launcher.setOverlayListener(active -> emit(Map.of("type", "overlay", "active", active)));
        launcher.setStatusListener((kind, message, busy) ->
                emit(Map.of("type", "status", "kind", kind, "message", message, "busy", busy)));
    }

    View view() {
        return view;
    }

    void onResume() {
        engine.getLifecycleChannel().appIsResumed();
    }

    void onPause() {
        engine.getLifecycleChannel().appIsInactive();
    }

    void onStop() {
        engine.getLifecycleChannel().appIsPaused();
    }


    void onBackPressed() {
        engine.getNavigationChannel().popRoute();
    }

    void destroy() {
        launcher.setLibraryListener(null);
        launcher.setOverlayListener(null);
        launcher.setStatusListener(null);
        io.shutdownNow();
        platform.destroy();
        view.detachFromFlutterEngine();
        engine.destroy();
    }

    @Override
    public void onListen(Object arguments, EventChannel.EventSink sink) {
        events = sink;
    }

    @Override
    public void onCancel(Object arguments) {
        events = null;
    }

    private void emit(Map<String, Object> event) {
        main.post(() -> {
            if (events != null) events.success(event);
        });
    }

    @Override
    public void onMethodCall(MethodCall call, MethodChannel.Result result) {
        switch (call.method) {
            case "info": result.success(info()); break;
            case "games": result.success(launcher.flutterGames()); break;
            case "launch": launcher.launchTitle(call.argument("id")); result.success(null); break;
            case "reportContext": {

                Map<String, Object> context = new HashMap<>();
                context.put("device", Build.MANUFACTURER + " " + Build.MODEL);
                context.put("osVersion", Build.VERSION.RELEASE);
                context.put("sharing", true);
                result.success(context);
                break;
            }
            case "setGameStatus":
                launcher.flutterSetStatus(call.argument("id"), call.argument("status"));
                result.success(null);
                break;
            case "markGame":
                launcher.flutterMark(call.argument("id"), Boolean.TRUE.equals(call.argument("playable")));
                result.success(null);
                break;
            case "artwork": artwork(call.argument("id"), Boolean.TRUE.equals(call.argument("hero")), result); break;
            case "preferences": result.success(preferences(call.arguments())); break;
            case "setPreference": setPreference(call.argument("key"), call.argument("value")); result.success(null); break;
            case "secureSession": result.success(SecureSessionStore.read(activity)); break;
            case "setSecureSession": SecureSessionStore.write(activity, (Map<?, ?>) call.arguments); result.success(null); break;
            case "openNative":
                if (launcher.openRoute(call.argument("route"))) result.success(null);
                else result.error("unsupported", "route", call.argument("route"));
                break;
            case "openUrl":
                if (openUrl(call.argument("url"))) result.success(null);
                else result.error("unsupported", "url", null);
                break;
            case "settings": result.success(settings(call.argument("scope"), call.argument("keys"))); break;
            case "setSettings": setSettings(call.argument("scope"), call.argument("values")); result.success(null); break;
            case "patchState": result.success(patchState(call.argument("game"))); break;
            case "setPatchState":
                setPatchState(call.argument("game"), call.argument("checked"), Boolean.TRUE.equals(call.argument("reset")), result);
                break;
            default: result.notImplemented();
        }
    }


    private boolean openUrl(String url) {
        Uri uri = url == null ? null : Uri.parse(url);
        if (uri == null || !"https".equals(uri.getScheme()) || uri.getHost() == null || uri.getUserInfo() != null) return false;
        try {
            activity.startActivity(new Intent(Intent.ACTION_VIEW, uri));
            return true;
        } catch (ActivityNotFoundException e) {
            return false;
        }
    }

    private Map<String, Object> info() {
        List<String> capabilities = new ArrayList<>(Arrays.asList("vulkanDrivers", "import.folder", "import.pkg",
                "autoRotate", "settings.gameAudio", "settings.moreOther", "game.nativeSettings",
                "themes.visualEffects"));
        if (GoldFeatures.available()) {

            capabilities.addAll(Arrays.asList("import.ps1", "import.psp", "import.bios"));
        }
        if (BuildConfig.LSX4_FIREBASE_ENABLED) {
            capabilities.add("crashReporting");
            capabilities.add("settings.sharing");
        }
        Map<String, Object> info = new HashMap<>();
        info.put("appVersion", BuildConfig.VERSION_NAME);
        info.put("locale", AppLocale.selectedTag(activity).equals("zh-CN") ? "zh" : AppLocale.selectedTag(activity));
        info.put("capabilities", capabilities);
        return info;
    }

    private void artwork(String titleId, boolean hero, MethodChannel.Result result) {
        File file = launcher.flutterArtwork(titleId, hero);
        if (file == null) {
            result.success(null);
            return;
        }
        io.execute(() -> {
            byte[] bytes = null;
            try {
                if (file.length() <= MAX_ARTWORK_BYTES) bytes = Files.readAllBytes(file.toPath());
            } catch (Exception ignored) {
                bytes = null;
            }
            byte[] loaded = bytes;
            main.post(() -> result.success(loaded));
        });
    }

    private SharedPreferences layoutPreferences() {
        return activity.getSharedPreferences(LAYOUT_PREFS, Context.MODE_PRIVATE);
    }





    private static final Map<String, String> MAP_PREFERENCE_FILES = Map.of(
            "community.receipts", "lsx4_public_report_receipts",
            "community.reportGames", "lsx4_public_report_games");


    private static final String CRASH_REPORTS = "diagnostics.crashReports";

    private SharedPreferences mapPreferences(String key) {
        return activity.getApplicationContext().getSharedPreferences(MAP_PREFERENCE_FILES.get(key), Context.MODE_PRIVATE);
    }

    private Map<String, Object> preferences(Object keys) {
        SharedPreferences prefs = layoutPreferences();
        Map<String, Object> values = new HashMap<>();
        if (!(keys instanceof List)) return values;
        for (Object raw : (List<?>) keys) {
            String key = String.valueOf(raw);
            if (key.equals("ui.language")) {
                String tag = AppLocale.selectedTag(activity);
                values.put(key, tag.equals("zh-CN") ? "zh" : tag);
                continue;
            }
            if (MAP_PREFERENCE_FILES.containsKey(key)) {
                values.put(key, new HashMap<>(mapPreferences(key).getAll()));
                continue;
            }
            if (key.equals(CRASH_REPORTS)) {
                values.put(key, Telemetry.enabled(activity, Telemetry.DIAGNOSTICS));
                continue;
            }
            String stored = PREFERENCE_KEYS.getOrDefault(key, key);
            if (!prefs.contains(stored)) continue;
            Object value = prefs.getAll().get(stored);
            values.put(key, key.equals("ui.manualOrder") ? commaList(String.valueOf(value)) : value);
        }
        return values;
    }

    private void setPreference(String key, Object value) {
        if (key == null) return;
        if (key.equals("ui.language")) {
            String tag = "zh".equals(value) ? "zh-CN" : String.valueOf(value);
            int position = Arrays.asList(AppLocale.TAGS).indexOf(tag);
            if (position >= 0 && position != AppLocale.selectedPosition(activity)) AppLocale.select(activity, position);
            return;
        }
        if (key.equals(CRASH_REPORTS)) {
            Telemetry.choose(activity, Boolean.TRUE.equals(value), false);
            return;
        }
        if (MAP_PREFERENCE_FILES.containsKey(key)) {
            SharedPreferences.Editor editor = mapPreferences(key).edit().clear();
            if (value instanceof Map) {
                for (Map.Entry<?, ?> entry : ((Map<?, ?>) value).entrySet()) {
                    editor.putString(String.valueOf(entry.getKey()), String.valueOf(entry.getValue()));
                }
            }
            editor.apply();
            return;
        }
        String stored = PREFERENCE_KEYS.getOrDefault(key, key);
        SharedPreferences.Editor editor = layoutPreferences().edit();
        if (value == null) editor.remove(stored);
        else if (key.equals("ui.manualOrder")) editor.putString(stored, jsonList(String.valueOf(value)));
        else if (value instanceof Boolean) editor.putBoolean(stored, (Boolean) value);
        else if (value instanceof Number) editor.putInt(stored, ((Number) value).intValue());
        else editor.putString(stored, String.valueOf(value));
        editor.apply();
        if (key.equals("ui.autoRotate")) UiOrientation.apply(activity);
        if (key.equals("ui.theme")) launcher.flutterThemeChanged();
        if (key.equals("ui.music") || key.equals("ui.effects")) {
            launcher.flutterMenuAudio(key.equals("ui.effects") ? (Boolean) value : null,
                    key.equals("ui.music") ? (Boolean) value : null);
        }
    }


    private static String settingsPrefix(String scope) {
        return scope != null && scope.startsWith("game:") ? GameProfileSettings.scopedKey(scope.substring(5), "") : "";
    }


    private static boolean storable(String scope, String key) {
        return key != null && (settingsPrefix(scope).isEmpty() || GameProfileSettings.isIndividualKey(key));
    }


    private Map<String, Object> settings(String scope, List<?> keys) {
        Map<String, ?> stored = SettingsActivity.prefs(activity).getAll();
        String prefix = settingsPrefix(scope);
        Map<String, Object> values = new HashMap<>();
        if (keys == null) return values;
        for (Object raw : keys) {
            String key = String.valueOf(raw);
            Object value = storable(scope, key) ? stored.get(prefix + key) : null;
            if (value != null) values.put(key, value);
        }
        return values;
    }

    private void setSettings(String scope, Map<?, ?> values) {
        if (values == null) return;
        SharedPreferences.Editor editor = activity.getSharedPreferences(SettingsActivity.PREFS, Context.MODE_PRIVATE).edit();
        String prefix = settingsPrefix(scope);
        for (Map.Entry<?, ?> entry : values.entrySet()) {
            String key = String.valueOf(entry.getKey());
            if (!storable(scope, key)) continue;
            Object value = entry.getValue();
            if (value == null) editor.remove(prefix + key);
            else if (value instanceof Boolean) editor.putBoolean(prefix + key, (Boolean) value);
            else if (value instanceof Integer || value instanceof Long) editor.putInt(prefix + key, ((Number) value).intValue());
            else if (value instanceof Number) editor.putFloat(prefix + key, ((Number) value).floatValue());
            else editor.putString(prefix + key, String.valueOf(value));
        }
        editor.apply();
    }

    private GamePatchCatalog.Game patchGame(String gameId) {
        if (gameId == null) return null;
        for (GamePatchCatalog.Game game : GamePatchCatalog.load(activity)) {
            for (String titleId : game.titleIds) {
                if (titleId.equalsIgnoreCase(gameId)) return game;
            }
        }
        return null;
    }


    private Map<String, Object> patchState(String gameId) {
        Map<String, Object> state = new HashMap<>();
        state.put("enabled", true);
        state.put("canDisable", false);
        state.put("source", "android");
        Map<String, Object> checked = new HashMap<>();
        GamePatchCatalog.Game game = patchGame(gameId);
        if (game != null) {
            SharedPreferences prefs = activity.getSharedPreferences(SettingsActivity.PREFS, Context.MODE_PRIVATE);
            for (GamePatchCatalog.Patch patch : game.patches) checked.put(patch.id, patch.isChecked(prefs));
        }
        state.put("checked", checked);
        return state;
    }

    private void setPatchState(String gameId, Map<?, ?> checked, boolean reset, MethodChannel.Result result) {
        GamePatchCatalog.Game game = patchGame(gameId);
        if (game == null) {
            result.success(null);
            return;
        }
        SharedPreferences.Editor editor = activity.getSharedPreferences(SettingsActivity.PREFS, Context.MODE_PRIVATE).edit();
        for (GamePatchCatalog.Patch patch : game.patches) {
            if (reset) editor.remove(patch.preferenceKey);
            Object value = checked == null ? null : checked.get(patch.id);
            if (value instanceof Boolean) editor.putBoolean(patch.preferenceKey, patch.inverted != (Boolean) value);
        }
        editor.commit();

        io.execute(() -> {
            MainActivity.materializeBundledGamePatches(activity);
            main.post(() -> result.success(null));
        });
    }


    private static String commaList(String json) {
        try {
            JSONArray array = new JSONArray(json);
            StringBuilder joined = new StringBuilder();
            for (int i = 0; i < array.length(); i++) {
                if (i > 0) joined.append(',');
                joined.append(array.getString(i));
            }
            return joined.toString();
        } catch (Exception malformed) {
            return "";
        }
    }

    private static String jsonList(String comma) {
        JSONArray array = new JSONArray();
        for (String id : comma.split(",")) {
            if (!id.isEmpty()) array.put(id);
        }
        return array.toString();
    }
}

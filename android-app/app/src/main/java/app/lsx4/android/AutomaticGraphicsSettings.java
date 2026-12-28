package app.lsx4.android;

import android.app.ActivityManager;
import android.content.Context;
import android.content.SharedPreferences;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;


final class AutomaticGraphicsSettings implements SharedPreferences {
    static final String KEY = GameProfileSettings.K_AUTO_GRAPHICS;
    private final SharedPreferences base;
    private final Map<String, Object> automatic;

    private AutomaticGraphicsSettings(SharedPreferences base, Map<String, Object> automatic) {
        this.base = base;
        this.automatic = automatic;
    }

    static void initializeFreshInstall(SharedPreferences preferences) {

        if (preferences.getAll().isEmpty()) preferences.edit().putBoolean(KEY, true).commit();
    }

    static AutomaticGraphicsPolicy.Tier deviceTier(Context context) {
        ActivityManager manager = (ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
        ActivityManager.MemoryInfo memory = new ActivityManager.MemoryInfo();
        if (manager != null) manager.getMemoryInfo(memory);
        return AutomaticGraphicsPolicy.tier(VulkanDriverManager.systemGpuName(context),
                memory.totalMem, manager != null && manager.isLowRamDevice());
    }

    static SharedPreferences wrap(Context context, SharedPreferences preferences,
                                  String titleId, boolean ps5) {
        if (!preferences.getBoolean(KEY, false) || !isQualityDriverEligible(preferences)) return preferences;
        Map<String, Object> values = new LinkedHashMap<>();
        SharedPreferences physical = context.getSharedPreferences(SettingsActivity.PREFS, Context.MODE_PRIVATE);

        if (hasTitleOverride(physical, titleId, ps5, SettingsActivity.K_RES_MODE)
                || hasTitleOverride(physical, titleId, ps5, SettingsActivity.K_UPSCALED_OUTPUT_RES_MODE)) return preferences;
        putUnlessTitleOverride(values, physical, titleId, ps5, SettingsActivity.K_RES_MODE,
                SettingsActivity.RES_544P);
        putUnlessTitleOverride(values, physical, titleId, ps5, SettingsActivity.K_UPSCALED_OUTPUT_RES_MODE,
                SettingsActivity.RES_720P);
        return new AutomaticGraphicsSettings(preferences, Collections.unmodifiableMap(values));
    }

    static boolean isQualityDriverEligible(SharedPreferences preferences) {


        Map<String, ?> values = preferences.getAll();
        Object id = values.get(VulkanDriverManager.PREF_DRIVER_SELECTION_ID);
        if (id != null) return VulkanDriverManager.SELECTION_SYSTEM.equals(id)
                || VulkanDriverManager.SELECTION_AUTO.equals(id);
        Object oldSelection = values.get(VulkanDriverManager.PREF_DRIVER_SELECTION);
        if (oldSelection != null) return oldSelection instanceof Number
                && ((Number) oldSelection).intValue() == VulkanDriverManager.DRIVER_QUALCOMM;
        Object oldTurnip = values.get(VulkanDriverManager.LEGACY_PREF_TURNIP);
        return oldTurnip == null || Boolean.FALSE.equals(oldTurnip);
    }

    private static void putUnlessTitleOverride(Map<String, Object> values, SharedPreferences physical,
                                               String titleId, boolean ps5, String key, Object value) {
        if (hasTitleOverride(physical, titleId, ps5, key)) return;
        values.put(key, value);
    }

    private static boolean hasTitleOverride(SharedPreferences physical, String titleId, boolean ps5, String key) {
        return physical.contains(GameProfileSettings.scopedKey(titleId, key))
                || GameProfileSettings.titleDefault(titleId, key) != null
                || (ps5 && physical.contains(Ps5PlatformSettings.PREFIX + key));
    }

    @Override public Map<String, ?> getAll() {
        Map<String, Object> values = new LinkedHashMap<>(base.getAll());
        values.putAll(automatic);
        return Collections.unmodifiableMap(values);
    }
    @Override public int getInt(String key, int fallback) {
        Object value = automatic.get(key);
        return value instanceof Integer ? (Integer) value : base.getInt(key, fallback);
    }
    @Override public boolean contains(String key) { return automatic.containsKey(key) || base.contains(key); }
    @Override public String getString(String key, String fallback) { return base.getString(key, fallback); }
    @Override public Set<String> getStringSet(String key, Set<String> fallback) { return base.getStringSet(key, fallback); }
    @Override public long getLong(String key, long fallback) { return base.getLong(key, fallback); }
    @Override public float getFloat(String key, float fallback) { return base.getFloat(key, fallback); }
    @Override public boolean getBoolean(String key, boolean fallback) { return base.getBoolean(key, fallback); }
    @Override public Editor edit() { return base.edit(); }
    @Override public void registerOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener listener) {
        base.registerOnSharedPreferenceChangeListener(listener);
    }
    @Override public void unregisterOnSharedPreferenceChangeListener(OnSharedPreferenceChangeListener listener) {
        base.unregisterOnSharedPreferenceChangeListener(listener);
    }
}

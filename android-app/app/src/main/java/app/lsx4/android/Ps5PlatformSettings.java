package app.lsx4.android;

import android.content.SharedPreferences;

import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;


final class Ps5PlatformSettings implements SharedPreferences {
    static final String EXTRA_PLATFORM = "settings_platform";
    static final String PREFIX = "platform.ps5.";
    private final SharedPreferences base;
    private final Map<OnSharedPreferenceChangeListener, OnSharedPreferenceChangeListener>
            listeners = new HashMap<>();

    private Ps5PlatformSettings(SharedPreferences base) {
        this.base = base;
    }

    static boolean isPs5Title(String titleId) {
        return CpuTuningSettings.normalizeTitleId(titleId).matches("PPSA[0-9]{5}");
    }

    static SharedPreferences wrap(SharedPreferences base) {
        return base instanceof Ps5PlatformSettings ? base : new Ps5PlatformSettings(base);
    }

    static boolean isPlatformKey(String key) {
        return key != null && (GameProfileSettings.isIndividualKey(key)
                || key.startsWith(CpuTuningSettings.GLOBAL_PREFIX)
                || key.startsWith(CpuTuningSettings.ALL_GAMES_PREFIX));
    }

    static void reset(SharedPreferences base) {
        Editor editor = base.edit();
        for (String key : base.getAll().keySet()) {
            if (key.startsWith(PREFIX)) {
                editor.remove(key);
            }
        }
        editor.apply();
    }

    private String writeKey(String key) {
        return isPlatformKey(key) ? PREFIX + key : key;
    }

    private String readKey(String key) {
        return isPlatformKey(key) && base.contains(PREFIX + key) ? PREFIX + key : key;
    }

    @Override public Map<String, ?> getAll() {
        Map<String, Object> values = new LinkedHashMap<>();
        for (Map.Entry<String, ?> entry : base.getAll().entrySet()) {
            if (!entry.getKey().startsWith(PREFIX)) {
                values.put(entry.getKey(), entry.getValue());
            }
        }
        values.put(SettingsActivity.K_GUEST_CPU_BACKEND, GuestCpuBackend.FEX_EXPERIMENTAL);
        for (Map.Entry<String, ?> entry : base.getAll().entrySet()) {
            if (entry.getKey().startsWith(PREFIX)) {
                String key = entry.getKey().substring(PREFIX.length());
                if (isPlatformKey(key)) {
                    values.put(key, entry.getValue());
                }
            }
        }
        return Collections.unmodifiableMap(values);
    }

    @Override public String getString(String key, String fallback) {
        return base.getString(readKey(key), fallback);
    }
    @Override public Set<String> getStringSet(String key, Set<String> fallback) {
        Set<String> value = base.getStringSet(readKey(key), fallback);
        return value == null ? null : Collections.unmodifiableSet(new LinkedHashSet<>(value));
    }
    @Override public int getInt(String key, int fallback) {
        if (SettingsActivity.K_GUEST_CPU_BACKEND.equals(key)) {
            return base.getInt(PREFIX + key, GuestCpuBackend.FEX_EXPERIMENTAL);
        }
        return base.getInt(readKey(key), fallback);
    }
    @Override public long getLong(String key, long fallback) {
        return base.getLong(readKey(key), fallback);
    }
    @Override public float getFloat(String key, float fallback) {
        return base.getFloat(readKey(key), fallback);
    }
    @Override public boolean getBoolean(String key, boolean fallback) {
        return base.getBoolean(readKey(key), fallback);
    }
    @Override public boolean contains(String key) {
        return SettingsActivity.K_GUEST_CPU_BACKEND.equals(key) || base.contains(readKey(key));
    }
    @Override public Editor edit() { return new PlatformEditor(); }

    @Override public synchronized void registerOnSharedPreferenceChangeListener(
            OnSharedPreferenceChangeListener listener) {
        if (listener == null || listeners.containsKey(listener)) {
            return;
        }
        OnSharedPreferenceChangeListener bridge = (preferences, key) -> {
            if (key.startsWith(PREFIX)) {
                listener.onSharedPreferenceChanged(this, key.substring(PREFIX.length()));
            } else if (!isPlatformKey(key) || !base.contains(PREFIX + key)) {
                if (!SettingsActivity.K_GUEST_CPU_BACKEND.equals(key)) {
                    listener.onSharedPreferenceChanged(this, key);
                }
            }
        };
        listeners.put(listener, bridge);
        base.registerOnSharedPreferenceChangeListener(bridge);
    }

    @Override public synchronized void unregisterOnSharedPreferenceChangeListener(
            OnSharedPreferenceChangeListener listener) {
        OnSharedPreferenceChangeListener bridge = listeners.remove(listener);
        if (bridge != null) {
            base.unregisterOnSharedPreferenceChangeListener(bridge);
        }
    }

    private final class PlatformEditor implements Editor {
        private final Editor editor = base.edit();
        @Override public Editor putString(String key, String value) {
            editor.putString(writeKey(key), value); return this;
        }
        @Override public Editor putStringSet(String key, Set<String> value) {
            editor.putStringSet(writeKey(key), value == null ? null
                    : new LinkedHashSet<>(value)); return this;
        }
        @Override public Editor putInt(String key, int value) {
            editor.putInt(writeKey(key), value); return this;
        }
        @Override public Editor putLong(String key, long value) {
            editor.putLong(writeKey(key), value); return this;
        }
        @Override public Editor putFloat(String key, float value) {
            editor.putFloat(writeKey(key), value); return this;
        }
        @Override public Editor putBoolean(String key, boolean value) {
            editor.putBoolean(writeKey(key), value); return this;
        }
        @Override public Editor remove(String key) {
            editor.remove(writeKey(key)); return this;
        }
        @Override public Editor clear() {
            for (String key : base.getAll().keySet()) {
                if (key.startsWith(PREFIX)) { editor.remove(key); }
            }
            return this;
        }
        @Override public boolean commit() { return editor.commit(); }
        @Override public void apply() { editor.apply(); }
    }
}

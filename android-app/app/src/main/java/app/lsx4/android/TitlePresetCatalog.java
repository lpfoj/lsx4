package app.lsx4.android;

import android.content.Context;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;












final class TitlePresetCatalog {

    static final Map<String, List<String>> NATIVE_OPTIMIZATIONS = nativeOptimizations();


    static final Map<String, List<String>> NATIVE_TITLE_PATHS = nativeTitlePaths();


    static final List<String> EFFECT_PRESET_PREFERENCES = Collections.unmodifiableList(
            Arrays.asList(
                    SettingsActivity.K_DISABLE_DYNAMIC_SHADOWS,
                    SettingsActivity.K_DISABLE_SSAO,
                    SettingsActivity.K_DISABLE_MOTION_BLUR,
                    SettingsActivity.K_DISABLE_DEPTH_OF_FIELD,
                    SettingsActivity.K_DISABLE_ANTI_ALIASING,
                    SettingsActivity.K_DISABLE_CHROMATIC_ABERRATION));

    private static final String[] CPU_PRESET_NAMES = {
            "Compatibility", "Balanced", "Performance", "Extreme"
    };

    private TitlePresetCatalog() {
    }

    private static Map<String, List<String>> nativeOptimizations() {
        Map<String, List<String>> presets = new HashMap<>();
        presets.put("CUSA00556", Collections.unmodifiableList(Arrays.asList(
                "run-enable-natural-boundary-submit-ab",
                "run-enable-resource-pool-refreshed-tick-ab",
                "run-enable-program-clean-scratch-recycle-ab",
                "run-enable-exact-noncanonical-shader-identity",
                "run-enable-fex-architectural-tsc",
                "run-diagnostic-bounded-upload",
                "run-diagnostic-exact-dirty-upload",
                "run-enable-deferred-query-dump-ab",
                "run-enable-gpu-gds-dma-ab",
                "run-enable-vo-busy-label-no-wait-ab",
                "run-enable-retirement-spin-wait-ab",
                "run-enable-retirement-demand-poll-ab",
                "run-enable-mapped-retired-readback-ab",
                "run-enable-small-dma-copy-no-drain-ab")));
        return Collections.unmodifiableMap(presets);
    }

    private static Map<String, List<String>> nativeTitlePaths() {
        Map<String, List<String>> paths = new HashMap<>();
        paths.put("CUSA03173", Collections.unmodifiableList(Arrays.asList(
                "ExecutorBloodborneEmptyPhysicalDrsCleanupFastNoop")));
        return Collections.unmodifiableMap(paths);
    }


    static List<String> describe(Context context, String titleId) {
        String normalized = CpuTuningSettings.normalizeTitleId(titleId);
        List<String> lines = new ArrayList<>();
        if (normalized.isEmpty()) {
            return lines;
        }

        for (GamePatchCatalog.Game game : GamePatchCatalog.load(context)) {
            if (!game.titleIds.contains(normalized)) {
                continue;
            }
            for (GamePatchCatalog.Patch patch : game.patches) {
                boolean effect = EFFECT_PRESET_PREFERENCES.contains(patch.preferenceKey);
                if (!patch.defaultEnabled && !effect) {
                    continue;
                }
                String label = patch.titleResource != 0
                        ? context.getString(patch.titleResource)
                        : (!patch.label.isEmpty() ? patch.label : patch.id);

                lines.add(!game.presetPreferenceKey.isEmpty()
                        ? item(context, label, onOff(context,
                                patch.isChecked(SettingsActivity.prefs(context))))
                        : effect && patch.inverted
                        ? item(context, label, onOff(context, false))
                        : context.getString(R.string.game_preset_patch, label));
            }
        }

        Map<String, Object> defaults = GameProfileSettings.titleDefaultsFor(normalized);
        Object driver = defaults.get(SettingsActivity.K_VULKAN_DRIVER_SELECTION);
        if (driver instanceof String) {
            String value = VulkanDriverManager.SELECTION_SYSTEM.equals(driver)
                    ? context.getString(R.string.optimization_vulkan_driver_qualcomm)
                    : (String) driver;
            lines.add(item(context, context.getString(R.string.optimization_vulkan_driver_axis),
                    value));
        }
        addBoolean(context, lines, defaults, SettingsActivity.K_ARM_GPU_FAST_PATH,
                R.string.optimization_arm_gpu_fast_path);
        addBoolean(context, lines, defaults, SettingsActivity.K_DISABLE_VK_ROBUSTNESS,
                R.string.optimization_disable_vk_robustness);
        addBoolean(context, lines, defaults, SettingsActivity.K_PERSISTENT_JIT_CACHE,
                R.string.cache_enable);

        int basePreset = CpuTuningSettings.gameDbBasePreset(normalized);
        if (basePreset != CpuTuningSettings.PRESET_BALANCED
                && basePreset >= 0 && basePreset < CPU_PRESET_NAMES.length) {
            lines.add(context.getString(R.string.game_preset_cpu, item(context,
                    context.getString(R.string.game_preset_cpu_base),
                    choiceLabel(context, CPU_PRESET_NAMES[basePreset]))));
        }
        for (Map.Entry<String, Integer> entry
                : CpuTuningSettings.gameDbOverrides(normalized).entrySet()) {
            CpuTuningSettings.Field field = cpuField(entry.getKey());
            if (field == null) {
                continue;
            }
            lines.add(context.getString(R.string.game_preset_cpu,
                    item(context, cpuFieldTitle(context, field),
                            cpuValue(context, field, entry.getValue()))));
        }

        int nativeCount = sizeOf(NATIVE_OPTIMIZATIONS.get(normalized))
                + sizeOf(NATIVE_TITLE_PATHS.get(normalized));
        if (nativeCount != 0) {
            lines.add(context.getString(R.string.game_preset_native, nativeCount));
        }
        return lines;
    }

    private static int sizeOf(List<String> list) {
        return list == null ? 0 : list.size();
    }

    private static void addBoolean(Context context, List<String> lines,
                                   Map<String, Object> defaults, String key, int label) {
        Object value = defaults.get(key);
        if (value instanceof Boolean) {
            lines.add(item(context, context.getString(label), onOff(context, (Boolean) value)));
        }
    }

    private static String item(Context context, String label, String value) {
        return context.getString(R.string.game_preset_item, label, value);
    }

    private static String onOff(Context context, boolean enabled) {
        return context.getString(enabled ? R.string.game_preset_value_on
                : R.string.game_preset_value_off);
    }

    private static CpuTuningSettings.Field cpuField(String key) {
        for (CpuTuningSettings.Field field : CpuTuningSettings.FIELDS) {
            if (field.key.equals(key)) {
                return field;
            }
        }
        return null;
    }

    private static String cpuFieldTitle(Context context, CpuTuningSettings.Field field) {
        String localized = optionalString(context, "cpu_field_" + field.key);
        return localized != null ? localized : field.title;
    }

    private static String cpuValue(Context context, CpuTuningSettings.Field field, int value) {
        if (field.type == CpuTuningSettings.TYPE_BOOLEAN) {
            return onOff(context, value != 0);
        }
        if (field.type == CpuTuningSettings.TYPE_CHOICE && field.choices != null
                && value >= 0 && value < field.choices.length) {
            return choiceLabel(context, field.choices[value]);
        }
        return String.valueOf(value);
    }

    private static String choiceLabel(Context context, String choice) {
        String localized = optionalString(context, "cpu_choice_" + resourceToken(choice));
        return localized != null ? localized : choice;
    }

    static String resourceToken(String text) {
        StringBuilder token = new StringBuilder();
        boolean separator = false;
        for (char ch : text.toLowerCase(Locale.ROOT).toCharArray()) {
            if ((ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9')) {
                token.append(ch);
                separator = false;
            } else if (!separator && token.length() > 0) {
                token.append('_');
                separator = true;
            }
        }
        int end = token.length();
        while (end > 0 && token.charAt(end - 1) == '_') {
            --end;
        }
        return token.substring(0, end);
    }

    private static String optionalString(Context context, String name) {
        int id = context.getResources().getIdentifier(name, "string", context.getPackageName());
        return id == 0 ? null : context.getString(id);
    }
}

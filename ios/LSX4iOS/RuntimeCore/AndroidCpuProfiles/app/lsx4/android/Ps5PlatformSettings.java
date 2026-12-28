package app.lsx4.android;
/** Same title test as the Android class; the exporter needs nothing else from it. */
final class Ps5PlatformSettings {
    static boolean isPs5Title(String titleId) {
        return CpuTuningSettings.normalizeTitleId(titleId).matches("PPSA[0-9]{5}");
    }
}

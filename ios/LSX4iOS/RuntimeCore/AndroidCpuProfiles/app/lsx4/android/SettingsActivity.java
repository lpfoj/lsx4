package app.lsx4.android;
import android.content.Context;
import android.content.SharedPreferences;
final class SettingsActivity {
    static SharedPreferences preferences;
    static SharedPreferences prefs(Context context) { return preferences; }
    // CPU keys are scoped by CpuTuningSettings itself; the per-game and PS5 wrappers do not touch them.
    static SharedPreferences prefsForGame(Context context, String titleId, boolean ps5) { return preferences; }
}

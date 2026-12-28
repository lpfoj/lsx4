from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
MAIN = (
    ROOT
    / "android-app/app/src/main/java/app/lsx4/android/MainActivity.java"
).read_text(encoding="utf-8")


class AndroidGameHandoffContract(unittest.TestCase):
    def test_single_top_automation_retires_launcher_after_handoff(self):
        on_new_intent = MAIN.split("protected void onNewIntent", 1)[1].split(
            "private boolean isLauncherHomeIntent", 1
        )[0]
        self.assertIn(
            'retireProcessAfterTaskHandoff(this, "launcher-automation-resume")',
            on_new_intent,
        )

    def test_launcher_finish_cannot_remove_the_new_game_task(self):
        body = MAIN.split("static void retireProcessAfterTaskHandoff", 1)[1].split(
            "private static int resolveRenderResolutionMode", 1
        )[0]
        self.assertIn("activity.finish();", body)
        self.assertNotIn("finishAndRemoveTask", body.replace("finishAndRemoveTask()", ""))
        self.assertIn("android.os.Process.killProcess", body)

    def test_apk_update_wins_over_an_older_staged_runtime(self):
        body = MAIN.split("private File selectRuntimeFileForLaunch()", 1)[1].split(
            "private void applyManagedOptimizations", 1
        )[0]
        self.assertIn("getPackageInfo(getPackageName(), 0).lastUpdateTime", body)
        self.assertIn("staged.lastModified() < packageUpdateTime", body)
        stale_branch = body.split(
            "staged.lastModified() < packageUpdateTime", 1
        )[1].split("return staged;", 1)[0]
        self.assertIn("return packaged;", stale_branch)

    def test_settings_snapshot_is_title_aware_and_preserves_sparse_keys(self):
        route = MAIN.split("void routeIntentToGameActivity", 1)[1].split(
            "static int crossProcessTaskFlags", 1
        )[0]
        self.assertLess(
            route.index("String titleId"),
            route.index("captureCrossProcessSettings(titleId)"),
        )
        capture = MAIN.split("private Bundle captureCrossProcessSettings", 1)[1].split(
            "private void applyCrossProcessSettingsSnapshot", 1
        )[0]
        self.assertIn("SettingsActivity.prefsForGame(this, titleId)", capture)
        self.assertIn("SharedPreferences preferences = SettingsActivity.prefs(this)", capture)
        self.assertIn("crossProcessSettingKeys(titleId)", capture)
        scoped = MAIN.split("private Set<String> crossProcessSettingKeys(String titleId)", 1)[1].split(
            "private static String settingsSnapshotFingerprint", 1
        )[0]
        self.assertIn("GameProfileSettings.scopedKey(normalized, key)", scoped)


if __name__ == "__main__":
    unittest.main()

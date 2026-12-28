from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
MAIN_ACTIVITY = ROOT / "android-app/app/src/main/java/app/lsx4/android/MainActivity.java"


class AndroidGraphicsProfileRollbackContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = MAIN_ACTIVITY.read_text(encoding="utf-8")

    def test_game_start_restores_measured_early_fex_profile(self) -> None:
        self.assertIn(
            "applyExtremePerformanceProfile(appSettings, renderResolutionMode)",
            self.source,
        )

    def test_measured_profile_disables_every_heavy_effect(self) -> None:
        match = re.search(
            r"private void applyExtremePerformanceProfile\(.*?\n    \}",
            self.source,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(match)
        body = match.group(0)
        keys = (
            "K_DISABLE_DYNAMIC_SHADOWS",
            "K_DISABLE_SSAO",
            "K_DISABLE_MOTION_BLUR",
            "K_DISABLE_DEPTH_OF_FIELD",
            "K_DISABLE_ANTI_ALIASING",
            "K_DISABLE_CHROMATIC_ABERRATION",
        )
        catalog = (MAIN_ACTIVITY.parent / "TitlePresetCatalog.java").read_text(encoding="utf-8")
        preset = catalog[catalog.index("EFFECT_PRESET_PREFERENCES ="):]
        preset = preset[:preset.index(");")]
        for key in keys:
            self.assertIn(f"SettingsActivity.{key}", preset)

        self.assertIn("for (String key : TitlePresetCatalog.EFFECT_PRESET_PREFERENCES)", body)
        self.assertIn("if (!appSettings.contains(key))", body)
        self.assertIn("editor.putBoolean(key, true);", body)

    def test_debug_override_is_reverted_on_the_next_launch(self) -> None:
        profile = re.search(
            r"private void applyExtremePerformanceProfile\(.*?\n    \}",
            self.source,
            flags=re.DOTALL,
        ).group(0)
        self.assertIn("restoreDebugGraphicsProfileOverride(appSettings);", profile)
        override = re.search(
            r"private void applyDebugGraphicsProfileOverride\(.*?\n    \}",
            self.source,
            flags=re.DOTALL,
        ).group(0)
        self.assertIn("editor.putString(K_DEBUG_GRAPHICS_PROFILE_RESTORE", override)
        restore = re.search(
            r"private void restoreDebugGraphicsProfileOverride\(.*?\n    \}",
            self.source,
            flags=re.DOTALL,
        ).group(0)
        self.assertIn("editor.remove(K_DEBUG_GRAPHICS_PROFILE_RESTORE);", restore)
        self.assertIn("isGraphicsPatchPreference(", restore)

    def test_profile_is_persisted_before_debug_override_and_marker_materialization(self) -> None:
        self.assertIn("editor.commit()", self.source)
        baseline = self.source.index("applyExtremePerformanceProfile(appSettings")
        override = self.source.index("applyDebugGraphicsProfileOverride(getIntent()")
        materialize = self.source.index("materializeGraphicsEffectSettings(")
        self.assertLess(baseline, override)
        self.assertLess(override, materialize)

    def test_profiling_override_is_debug_only_explicit_and_persisted(self) -> None:
        match = re.search(
            r"private void applyDebugGraphicsProfileOverride\(.*?\n    \}",
            self.source,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(match)
        body = match.group(0)
        self.assertIn("!BuildConfig.DEBUG", body)
        self.assertIn("EXTRA_PROFILE_GRAPHICS_OVERRIDE", body)
        self.assertIn("intent.hasExtra", body)
        self.assertIn("editor.commit()", body)
        self.assertIn("Debug graphics profile override applied", body)

    def test_profiling_override_covers_every_effect(self) -> None:
        extras = (
            "profile_disable_dynamic_shadows",
            "profile_disable_ssao",
            "profile_disable_motion_blur",
            "profile_disable_depth_of_field",
            "profile_disable_anti_aliasing",
            "profile_disable_chromatic_aberration",
        )
        for extra in extras:
            self.assertIn(extra, self.source)


if __name__ == "__main__":
    unittest.main()

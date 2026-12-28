"""Guard the recovered UI independently of native gameplay acceptance."""
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "android-app/app/src/main/java/app/lsx4/android"
RES = ROOT / "android-app/app/src/main/res"


class UiRecoveryContract(unittest.TestCase):
    def test_ps5_settings_is_second_global_category_not_managed_or_game_profile(self):
        settings = (JAVA / "SettingsActivity.java").read_text(encoding="utf-8")
        root = settings.split("private void buildRoot(", 1)[1].split("private void buildGameRoot(", 1)[0]

        routes = re.findall(r'"([a-z_0-9]+)"', root)
        self.assertEqual(["general", "ps5_preset"], routes[:2])
        self.assertEqual(1, routes.count("ps5_preset"))
        self.assertLess(routes.index("ps5_preset"), routes.index("sharing"))
        managed = settings.split("private void buildManagedOptimizations(", 1)[1].split("private void buildOther(", 1)[0]
        self.assertNotIn('"ps5_preset"', managed)
        game = settings.split("private void buildGameRoot(", 1)[1].split("private void buildPs5Preset(", 1)[0]
        self.assertNotIn('"ps5_preset"', game)
        for folder in RES.glob("values*"):
            tree = ET.parse(folder / "strings.xml").getroot()
            label = tree.find("string[@name='category_managed_optimizations']").text
            self.assertTrue(label)
        english = ET.parse(RES / "values/strings.xml").getroot()
        self.assertEqual("Managed optimizations", english.find("string[@name='category_managed_optimizations']").text)
        self.assertEqual("PS5 Settings", english.find("string[@name='ps5_preset_title']").text)

    def test_vulkan_driver_controls_move_to_graphics_without_new_preferences(self):
        settings = (JAVA / "SettingsActivity.java").read_text(encoding="utf-8")
        graphics = settings.split("private void buildGraphics(", 1)[1].split("private void ", 1)[0]
        self.assertIn("buildVulkanDriverSettings(root)", graphics)
        managed = settings.split("private void buildManagedOptimizations(", 1)[1].split("private void buildOther(", 1)[0]
        self.assertNotIn("vulkanDriverSpinner", managed)
        driver = settings.split("private void buildVulkanDriverSettings(", 1)[1].split("private void buildManagedOptimizations(", 1)[0]
        self.assertIn("SharedPreferences driverPreferences = prefs(this)", driver)
        self.assertIn("selectVulkanDriver(requested, vulkanDriverSpinner)", driver)
        self.assertIn("pickTurnipDriverArchive()", driver)

    def test_import_does_not_request_all_files_access(self):
        main = (JAVA / "MainActivity.java").read_text(encoding="utf-8")
        shared = (JAVA / "SharedGameStorage.java").read_text(encoding="utf-8")
        manifest = (ROOT / "android-app/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertNotIn("requestAccessIfNeeded", main + shared)
        self.assertNotIn("ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION", shared)
        self.assertNotIn("MANAGE_EXTERNAL_STORAGE", manifest)
        launcher = (JAVA / "LauncherUi.java").read_text(encoding="utf-8")
        for route in ("ACTION_OPEN_DOCUMENT", "ACTION_OPEN_DOCUMENT_TREE", "openInputStream"):
            self.assertIn(route, launcher)

    def test_menu_headers_reserve_cutout_space_when_system_bars_are_hidden(self):
        chrome = (JAVA / "UiChrome.java").read_text(encoding="utf-8")
        self.assertIn("getInsetsIgnoringVisibility", chrome)
        self.assertIn("WindowInsets.Type.displayCutout()", chrome)
        self.assertIn("top + insetTop", chrome)
        for name in ("MenuSectionActivity", "DeviceInfoActivity"):
            source = (JAVA / (name + ".java")).read_text(encoding="utf-8")
            self.assertIn("UiChrome.preparePortraitWindow(this)", source)
            self.assertIn("UiChrome.applyInsets(root", source)

    def test_theme_apply_label_does_not_offer_open(self):
        strings = ET.parse(RES / "values/menu_section_strings.xml").getroot()
        self.assertEqual("Apply", strings.find("string[@name='menu_apply']").text)

    def test_themes_and_settings_are_separate_destinations(self):
        launcher = (JAVA / "LauncherUi.java").read_text(encoding="utf-8")
        settings = launcher.split("private void openMenuSettings()", 1)[1].split("private void launchFromHome", 1)[0]
        self.assertIn("SettingsActivity.class", settings)
        self.assertNotIn("MenuSectionActivity.class", settings)
        self.assertIn('"menu:themes"', launcher)
        self.assertIn('"menu:cache"', launcher)
        self.assertIn("new GlassMenu", launcher)
        themes = (JAVA / "MenuSectionActivity.java").read_text(encoding="utf-8")
        self.assertIn("new ThemePickerView", themes)
        self.assertIn('"themes".equals(section)', themes)
        self.assertIn('putInt("launcher_home_theme_v1", index)', themes)

    def test_language_follows_app_selection_in_secondary_screens(self):
        for name in ("MainActivity", "SettingsActivity", "MenuSectionActivity",
                     "DeviceInfoActivity", "OverlayEditorActivity"):
            source = (JAVA / (name + ".java")).read_text(encoding="utf-8")
            self.assertIn("attachBaseContext", source, name)
            self.assertIn("AppLocale.wrap(base)", source, name)
        launcher = (JAVA / "LauncherUi.java").read_text(encoding="utf-8")
        for key in ("import_archive_extracting", "import_archive_success",
                    "import_pkg_extracting", "import_pkg_extracting_size"):
            self.assertIn("R.string." + key, launcher)
        self.assertNotRegex(launcher, r'postStatus\("[А-Яа-я]')
        for path in (RES / "values").glob("*.xml"):
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"[А-Яа-я]", path)

    def test_recovered_strings_match_all_six_locales(self):
        reference = None
        for folder in sorted(RES.glob("values*")):
            values = {}
            for path in folder.glob("*.xml"):
                for node in ET.parse(path).getroot().findall("string"):
                    self.assertNotIn(node.get("name"), values)
                    values[node.get("name")] = node.text or ""
            keys = ("menu_themes_card", "menu_render_cache", "menu_theme_preview",
                    "import_archive_extracting", "import_archive_success",
                    "import_pkg_extracting", "import_pkg_extracting_size")
            signature = {key: sorted(re.findall(r"%\d\$[sd]", values[key])) for key in keys}
            if reference is None:
                reference = signature
            self.assertEqual(reference, signature, folder)

    def test_ps5_preset_and_current_game_patches_survive_ui_recovery(self):
        source = (JAVA / "MainActivity.java").read_text(encoding="utf-8")
        self.assertIn("GodOfWarIIIRemastered.xml", source)
        self.assertIn("ps5Runtime", source)
        self.assertTrue((JAVA / "Ps5PlatformSettings.java").is_file())
        catalog = (ROOT / "android-app/app/src/main/assets/game_patches.json").read_text(encoding="utf-8")
        for removed in ("tlou_0100_720p", "tlou_0100_bloom"):
            self.assertNotIn(removed, catalog)


if __name__ == "__main__":
    unittest.main()

"""PlayStation-style launcher home: offline source contracts, not UI acceptance."""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "android-app/app/src/main/java/app/lsx4/android"
RES = ROOT / "android-app/app/src/main/res"


class AndroidHomeMenuContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher = (JAVA / "LauncherUi.java").read_text(encoding="utf-8")
        cls.view = (JAVA / "PlayStationHomeView.java").read_text(encoding="utf-8")
        cls.sounds = (JAVA / "MenuSoundEngine.java").read_text(encoding="utf-8")
        cls.device = (JAVA / "DeviceInfoSnapshot.java").read_text(encoding="utf-8")

    def test_every_home_string_exists_in_every_locale_with_same_placeholders(self):
        used = set()
        for source in (self.launcher, self.view, self.device):
            used.update(re.findall(r"R\.string\.(home_\w+)", source))
        self.assertTrue(used)
        reference = None
        for path in sorted(RES.glob("values*/strings.xml")):
            strings = {node.attrib["name"]: node.text or ""
                       for node in ET.parse(path).getroot().findall("string")}
            self.assertTrue(used.issubset(strings), (path, used - set(strings)))
            placeholders = {name: sorted(re.findall(r"%\d\$[sd]", strings[name]))
                            for name in used}
            if reference is None:
                reference = placeholders
            self.assertEqual(reference, placeholders, path)

    def test_seven_persisted_library_views_preserve_original_ids(self):
        self.assertIn('KEY_HOME_STYLE = "launcher_home_style_v1"', self.launcher)
        for name in ("STYLE_LIST", "STYLE_HORIZONTAL", "STYLE_VERTICAL", "STYLE_LIBRARY_HORIZONTAL",
                     "STYLE_LIBRARY_VERTICAL", "STYLE_TILES_HORIZONTAL", "STYLE_TILES_VERTICAL"):
            self.assertIn(name, self.launcher)
        self.assertIn("putInt(KEY_HOME_STYLE, homeStyle)", self.launcher)
        self.assertIn("homeView.setLayoutMode(homeStyle)", self.launcher)
        self.assertIn("STYLE_HORIZONTAL = 1", self.launcher)
        self.assertIn("STYLE_VERTICAL = 2", self.launcher)
        self.assertIn("private void drawHorizontal(", self.view)
        self.assertIn("private void drawVertical(", self.view)
        self.assertIn("private void drawLibrary(", self.view)
        self.assertIn("private void drawTiles(", self.view)

    def test_device_card_first_then_ps4_then_ps5(self):
        items = self.launcher.split("private List<PlayStationHomeView.Item> homeItems(", 1)[1]
        items = items.split("\n    }\n", 1)[0]
        self.assertLess(items.index('"device"'), items.index("PLATFORM_PS4, PLATFORM_PS5"))

    def test_home_launch_reuses_the_guarded_launcher_path(self):
        launch = self.launcher.split("private void launchFromHome(", 1)[1].split("\n    }\n", 1)[0]
        self.assertIn("game.launchable", launch)
        self.assertIn("IMPORT_ACTIVE.get()", launch)
        self.assertIn("launch(game);", launch)

    def test_menu_audio_matches_executor_launcher(self):
        raw = RES / "raw"
        executor = ROOT.parent / "Executor/app/src/main/res/raw"
        self.assertIn("R.raw.menu_select", self.sounds)
        self.assertIn("R.raw.menu_ambient", self.sounds)
        self.assertIn("setLooping(true)", self.sounds)
        if executor.is_dir():
            for mine, theirs in (("menu_select.wav", "select.wav"),
                                 ("menu_ambient.wav", "xmb_ambient.wav")):
                self.assertEqual((raw / mine).read_bytes(), (executor / theirs).read_bytes())
        self.assertIn("KEY_EFFECTS", self.sounds)
        self.assertIn("KEY_MUSIC", self.sounds)

    def test_playstation_home_replaces_the_title_bar_with_a_function_area(self):
        style = self.launcher.split("private void applyHomeStyle(", 1)[1].split("\n    }\n", 1)[0]
        self.assertIn("appBarView.setVisibility(home ? View.GONE : View.VISIBLE)", style)
        for function in ("FUNCTION_VIEW", "FUNCTION_SEARCH", "FUNCTION_SORT", "FUNCTION_ADD",
                         "FUNCTION_SETTINGS"):
            self.assertIn("PlayStationHomeView." + function, self.launcher)
        self.assertIn("private void drawDock(", self.view)
        self.assertIn("private void drawTopFunctionArea(", self.view)
        self.assertIn("getRootWindowInsets()", self.view)

    def test_horizontal_home_is_landscape_and_hides_system_bars(self):
        orientation = self.launcher.split("int requestedOrientation() {", 1)[1].split("\n    }\n", 1)[0]
        self.assertIn("UiOrientation.requested(activity)", orientation)
        policy = (JAVA / "UiOrientation.java").read_text(encoding="utf-8")
        self.assertIn("SCREEN_ORIENTATION_SENSOR_LANDSCAPE", policy)
        self.assertIn("SCREEN_ORIENTATION_SENSOR_PORTRAIT", policy)
        self.assertIn("SCREEN_ORIENTATION_FULL_SENSOR", policy)
        mode = self.launcher.split("void applyWindowMode() {", 1)[1].split("\n    }\n", 1)[0]
        self.assertIn("homeView.setImmersive(home)", mode)
        self.assertIn("controller.show(android.view.WindowInsets.Type.systemBars())", mode)
        self.assertIn("controller.hide(WindowInsets.Type.systemBars())", self.view)
        self.assertIn("public void onWindowFocusChanged(", self.view)
        activity = (JAVA / "MainActivity.java").read_text(encoding="utf-8")
        window = activity.split("private void configurePortraitLauncherWindow() {", 1)[1]
        window = window.split("\n    }\n", 1)[0]
        self.assertIn("launcherUi.requestedOrientation()", window)
        self.assertIn("launcherUi.applyWindowMode();", window)

    def test_executor_card_geometry_without_art_preview(self):
        for constant in ("UiListDensity.horizontalCardWidth(compactHome())", "UiListDensity.horizontalCardHeight(compactHome())",
                         "* 1.1f", "* 1.28f", "compactHome() ? 24 : 130", "compactHome() ? 70 : 100"):
            self.assertIn(constant, self.view)
        self.assertNotIn("drawArtPreview", self.view)

    def test_executor_themes_are_selectable_and_persisted(self):
        self.assertIn('KEY_HOME_THEME = "launcher_home_theme_v1"', self.launcher)
        themes = (JAVA / "MenuSectionActivity.java").read_text(encoding="utf-8")
        self.assertIn('putInt("launcher_home_theme_v1", index)', themes)
        self.assertIn('"menu:themes"', self.launcher)
        self.assertIn("homeView.setTheme(homeTheme)", self.launcher)
        for name in ("playstation", "classic", "sakura", "autumn"):
            self.assertIn("R.string.home_theme_" + name, self.view)

        for colour in ("0xff0a0a14", "0xff1f0815", "0xff1a0f0a", "0xff6abba0", "0xffff91a4",
                       "0xffff8c00"):
            self.assertIn(colour, self.view)
        for shape in ("PARTICLE_CIRCLE", "PARTICLE_PETAL", "PARTICLE_LEAF"):
            self.assertIn(shape, self.view)

    def test_home_resources_are_released_with_the_launcher(self):
        destroy = self.launcher.split("public void destroy() {", 1)[1].split("\n    }\n", 1)[0]
        self.assertIn("homeView.release();", destroy)
        self.assertIn("menuSounds.release();", destroy)

    def test_device_activation_opens_details_before_game_guards(self):
        activate = self.view.split("private void activate(Item item)", 1)[1].split("\n    }", 1)[0]
        self.assertIn("if (!item.utility && !item.launchable)", activate)
        launch = self.launcher.split("private void launchFromHome(", 1)[1].split("\n    }", 1)[0]
        self.assertLess(launch.index("DeviceInfoActivity.class"), launch.index("item.tag instanceof GameEntry"))
        self.assertIn("DeviceInfoActivity.EXTRA_THEME, homeTheme", launch)

    def test_game_background_is_untinted_with_icon_fallback(self):
        background = self.view.split("if (hasGameBackground()) {", 1)[1].split("return;", 1)[0]
        self.assertIn("drawCover(canvas, artCurrent, w, h, zoom, panX, artFade)", background)
        for forbidden in ("theme.", "drawRibbons", "drawParticles", "* 0.7f"):
            self.assertNotIn(forbidden, background)
        self.assertIn("if (!hasGameBackground()) {", self.view)
        self.assertIn("item.art != null && item.art.isFile() ? item.art : item.icon", self.view)

    def test_device_screen_has_all_executor_categories_and_scrolling(self):
        screen = (JAVA / "DeviceInfoActivity.java").read_text(encoding="utf-8")
        for category in ("system", "gpu", "vulkan", "temperatures", "cpu", "memory"):
            self.assertIn("R.string.system_info_category_" + category, screen)
        for mechanism in ("LinearLayout.HORIZONTAL", "new ScrollView", "setTextIsSelectable(true)",
                          "View.GONE", "KEYCODE_BUTTON_B", "KEYCODE_BUTTON_L1", "onSaveInstanceState"):
            self.assertIn(mechanism, screen)
        self.assertIn("new LinearLayout.LayoutParams(dp(MenuSectionLayout.deviceRail(width)), -1)", screen)
        self.assertIn("new DeviceInfoBackground(this)", screen)
        self.assertNotIn("new Button", screen)
        bg = (JAVA / "DeviceInfoBackground.java").read_text(encoding="utf-8")
        for palette in ("theme.gradientStart", "theme.background", "theme.gradientEnd", "new float[12][6]"):
            self.assertIn(palette, bg)
        self.assertIn("background.setActive(false)", screen)

    def test_vertical_rows_own_their_actions_without_footer_or_duplicate_badges(self):
        vertical = self.view.split("private void drawVertical(", 1)[1].split("private void drawSelectionBand", 1)[0]
        self.assertNotIn("drawFooter", vertical)
        self.assertNotIn("home_hint_vertical", vertical)
        self.assertNotIn("drawPlayButton", vertical)
        self.assertIn("settingsRect.set", vertical)
        self.assertIn("settingsEnabled = true", vertical)
        self.assertIn("item.platform != null && layout == HORIZONTAL", self.view)
        tap = self.view.split("private void handleTap(", 1)[1].split("private void activateFunction", 1)[0]
        self.assertLess(tap.index("settingsRect.contains"), tap.index("hitIndex(x, y)"))
        self.assertIn("activate(items.get(index))", tap.split("if (layout != HORIZONTAL)", 1)[1])

    def test_no_brand_names_in_menu_names_for_any_locale(self):
        for path in sorted(RES.glob("values*/strings.xml")):
            for node in ET.parse(path).getroot().findall("string"):
                name = node.attrib["name"]
                if name.startswith(("home_layout_", "home_theme_", "home_style_")):
                    self.assertNotRegex(node.text or "", r"(?i)playstation|steam|xbox|gamehub", (path, name))

    def test_android_silhouettes_replace_particles_in_every_theme(self):
        particles = self.view.split("private void drawParticles(", 1)[1].split("\n    }", 1)[0]
        self.assertIn("particleGlyph.draw", particles)
        self.assertIn("ThemeParticleGlyph.color(theme, i)", particles)
        self.assertNotIn("drawCircle", particles)
        self.assertNotIn("theme.particle ==", particles)
        bg = (JAVA / "DeviceInfoBackground.java").read_text(encoding="utf-8")
        self.assertIn("particleGlyph.draw", bg)
        self.assertNotIn("drawCircle", bg)

    def test_portrait_list_moves_up_and_functions_are_only_in_bottom_dock(self):
        frame = self.view.split("protected void onDraw(", 1)[1].split("private void step(", 1)[0]
        self.assertIn("drawDock(canvas, w, h)", frame)
        self.assertNotIn("drawTopFunctionArea(", frame)
        self.assertIn("drawSystemStatus(canvas, getWidth(), dp(18))", frame)
        self.assertIn("return insetTop + dp(compactHome() ? 26 : 40)", self.view)
        self.assertIn("float focusY = contentTop() + dp(compact ? 28 : 64)", self.view)
        self.assertIn("canvas.clipRect(0, contentTop(), w, footerTop)", self.view)

    def test_new_views_have_distinct_renderers_clipped_hits_and_grid_navigation(self):
        for mode in ("LIBRARY_HORIZONTAL", "LIBRARY_VERTICAL", "TILES_HORIZONTAL", "TILES_VERTICAL"):
            self.assertIn(mode, self.view)
            self.assertIn("STYLE_" + mode, self.launcher)
        self.assertIn("tileNavigationStep(keyCode, target)", self.view)
        self.assertIn("hit.intersect(left, top, right, bottom)", self.view)
        self.assertIn("KEYCODE_BUTTON_START", self.view)
        self.assertIn("recordHit(bounds, i", self.view)

    def test_portrait_titles_have_neutral_outlines_without_art_tint(self):
        helper = self.view.split("private void drawReadableTitle(", 1)[1].split("\n    }", 1)[0]
        for contract in ("titleOutline.set(text)", "titleOutline.setColor(Color.BLACK)",
                         "titleOutline.setAlpha(Math.round(text.getAlpha() * 0.55f))", "Paint.Style.STROKE",
                         "dp(1.5f)", "canvas.drawText(value, x, baseline, text)"):
            self.assertIn(contract, helper)
        vertical = self.view.split("private void drawVertical(", 1)[1].split("private void drawSelectionBand", 1)[0]
        self.assertIn("drawReadableTitle(canvas, line, textLeft, titleY)", vertical)
        self.assertIn("0.94f : 0.86f", vertical)

    def test_settings_icon_has_dark_backplate_and_visible_outline(self):
        button = self.view.split("private void drawRoundButton(", 1)[1].split("\n    }", 1)[0]
        self.assertIn("fill.setColor(0xff0a1018)", button)
        self.assertIn("220 * alpha", button)
        self.assertIn("245 * alpha", button)
        self.assertIn("stroke.setStrokeWidth(dp(1.5f))", button)
        self.assertIn("drawReadableTitle(canvas, glyph", button)

    def test_portrait_thumbnails_contain_the_whole_image(self):
        tile = self.view.split("private void drawTile(", 1)[1].split("private float drawFooter", 1)[0]
        self.assertIn("drawContainedBitmap(canvas, icon, tile, radius, alpha)", tile)
        contain = self.view.split("private void drawContainedBitmap(", 1)[1].split("\n    }", 1)[0]
        self.assertIn("Math.min(bounds.width() / bitmap.getWidth(), bounds.height() / bitmap.getHeight())", contain)
        self.assertIn("canvas.clipPath(shape)", contain)
        self.assertNotIn("theme.", contain)

    def test_tiles_scroll_only_the_viewport_and_tap_selects_before_launching(self):
        for signature, marker in (("public boolean onScroll(", "tileGrid.scrollBy"),
                                  ("public boolean onFling(", "tileGrid.fling")):
            branch = self.view.split(signature, 1)[1].split("if (isTiles()) {", 1)[1].split("return true;", 1)[0]
            self.assertIn(marker, branch)
            self.assertNotIn("target =", branch)
            self.assertNotIn("select(", branch)
        tiles = self.view.split("private void drawTiles(", 1)[1].split("private void drawHeroText", 1)[0]
        self.assertIn("int focused = tileGrid.selected()", tiles)
        self.assertIn("float group = tileGrid.offset()", tiles)
        self.assertNotIn("position", tiles)
        tap = self.view.split("private void handleTap(", 1)[1].split("private void activateFunction", 1)[0]
        self.assertIn("if (index == tileGrid.selected())", tap)
        self.assertIn("tileGrid.select(index, false)", tap)
        self.assertIn("if (!isTiles()) target = clampIndex(Math.round(position))", self.view)

    def test_detail_strings_are_available_and_localization_placeholders_match(self):
        screen = (JAVA / "DeviceInfoActivity.java").read_text(encoding="utf-8")
        used = set(re.findall(r"R\.string\.(\w+)", screen))
        reference = None
        for directory in sorted(RES.glob("values*")):
            strings = {}
            for path in directory.glob("*.xml"):
                for node in ET.parse(path).getroot().findall("string"):
                    self.assertNotIn(node.attrib["name"], strings, (directory, node.attrib["name"]))
                    strings[node.attrib["name"]] = node.text or ""
            self.assertTrue(used.issubset(strings), (directory, used - strings.keys()))
            placeholders = {key: sorted(re.findall(r"%\d\$[sd]", strings[key])) for key in used}
            if reference is None:
                reference = placeholders
            self.assertEqual(reference, placeholders, directory)

    def test_details_are_on_demand_background_work_without_guest_runtime(self):
        screen = (JAVA / "DeviceInfoActivity.java").read_text(encoding="utf-8")
        self.assertIn("worker.execute(() ->", screen)
        self.assertIn("request != generation", screen)
        self.assertIn("worker.shutdownNow()", screen)
        self.assertNotIn("postDelayed", screen)
        self.assertNotIn("RuntimeBridge", screen)
        self.assertNotIn("ProcessBuilder", screen)
        self.assertNotIn("Runtime.getRuntime().exec", screen)
        manifest = ET.parse(ROOT / "android-app/app/src/main/AndroidManifest.xml").getroot()
        android = "{http://schemas.android.com/apk/res/android}"
        detail = next(a for a in manifest.find("application").findall("activity")
                      if a.get(android + "name").endswith("DeviceInfoActivity"))
        self.assertEqual(":deviceinfo", detail.get(android + "process"))
        self.assertEqual("false", detail.get(android + "exported"))

    def test_graphics_probe_is_separate_and_read_only(self):
        cpp = (ROOT / "android-app/app/src/main/cpp/device_info_probe.cpp").read_text(encoding="utf-8")
        self.assertIn("vkGetPhysicalDeviceFeatures(device", cpp)
        self.assertIn("vkDestroyInstance(value", cpp)
        self.assertIn("eglDestroyContext", cpp)
        self.assertIn("eglTerminate", cpp)
        self.assertIn("DeleteLocalRef(value)", cpp)
        for forbidden in ("vkCreateDevice(", "vkQueueSubmit(", "RuntimeBridge", "setenv(", "system("):
            self.assertNotIn(forbidden, cpp)


        executor = ROOT.parent / "Executor/app/src/main/cpp/winlator/vulkan.cpp"
        if executor.is_file():
            expected = set(re.findall(r"features\.(\w+)", executor.read_text(encoding="utf-8")))
            actual = set(re.findall(r"FEATURE\((\w+)\)", cpp)) - {"name"}
            self.assertTrue(expected.issubset(actual), expected - actual)


if __name__ == "__main__":
    unittest.main()

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'android-app/app/src/main/java/app/lsx4/android'
RES = ROOT / 'android-app/app/src/main/res'


class SkinCatalogContract(unittest.TestCase):
    def test_ten_skins_are_appended_without_reindexing_existing_choices(self):
        home = (JAVA / 'PlayStationHomeView.java').read_text(encoding='utf-8')
        names = re.findall(r'new Theme\(R.string.([a-z_0-9]+),', home)
        self.assertEqual(names[:4], ['home_theme_playstation', 'home_theme_classic',
                                    'home_theme_sakura', 'home_theme_autumn'])
        self.assertEqual(len(names), 14)
        self.assertEqual(len(set(names)), 14)
        for locale in ('values', 'values-ru'):
            keys = {entry.get('name') for entry in ET.parse(RES / locale / 'skin_strings.xml').getroot()}
            self.assertTrue(set(names[4:]).issubset(keys))

    def test_secondary_screens_respect_the_temporary_release_gate(self):
        for name in ('MenuSectionActivity', 'DeviceInfoBackground', 'DeviceInfoActivity', 'GameLaunchOverlay'):
            source = (JAVA / (name + '.java')).read_text(encoding='utf-8')
            self.assertIn('SkinSpec.availableTheme', source, name)
            self.assertNotRegex(source, r'Math\.min\(3,\s*(?:index|selected|preferences|getIntent|state)')

    def test_previews_are_not_automatically_purchases_or_applied_preferences(self):
        source = (JAVA / 'ThemePickerView.java').read_text(encoding='utf-8')
        preview = source.split('void selectTheme(int index)', 1)[1].split('void revealSelection()', 1)[0]
        self.assertIn('listener.onPreview(index)', preview)
        self.assertNotIn('onApply', preview)
        self.assertNotIn('.edit()', preview)
        self.assertIn('new ScrollView', source)
        self.assertIn('SkinLayoutPolicy.columns', source)
        self.assertIn('getConfiguration().fontScale', source)
        self.assertIn('setMinHeight(dp(48))', source)
        self.assertIn('footer.setBackgroundColor(skin.surface)', source)

    def test_skinning_preserves_game_surfaces_and_restores_original_widgets(self):
        source = (JAVA / 'UiSkin.java').read_text(encoding='utf-8')
        self.assertIn('activity instanceof GameActivity', source)
        self.assertIn('activity instanceof OverlayEditorActivity', source)
        self.assertIn('original.restore(view)', source)
        self.assertIn('removeOnGlobalLayoutListener', source)
        self.assertNotIn('setOnClickListener', source)
        self.assertNotIn('putBoolean', source)

    def test_surfaces_and_canvas_use_the_same_skin_renderer(self):
        for name in ('PlayStationHomeView', 'DeviceInfoBackground', 'GlassBackdrop', 'ThemePickerView'):
            source = (JAVA / (name + '.java')).read_text(encoding='utf-8')
            self.assertIn('SkinRenderer', source, name)
        renderer = (JAVA / 'SkinRenderer.java').read_text(encoding='utf-8')
        for name in ('CLASSIC98', 'TERMINAL', 'ORBITAL', 'BLUEPRINT', 'POCKET',
                     'ARCHIVE', 'TOKYO', 'INK', 'GARDEN', 'ANALOG'):
            self.assertIn('SkinSpec.' + name, renderer)

    def test_toolbar_uses_dedicated_glyphs_without_changing_original_icons_or_actions(self):
        home = (JAVA / 'PlayStationHomeView.java').read_text(encoding='utf-8')
        toolbar = home.split('private void drawFunctionIcon(', 1)[1].split('private float systemStatusBaseline()', 1)[0]
        self.assertIn('if (skin != SkinSpec.ORIGINAL)', toolbar)
        self.assertIn('skinIcons.button(canvas, functionRects[i]', toolbar)
        self.assertIn('skinIcons.draw(canvas, skin, i', toolbar)
        self.assertIn('Drawable icon = functionIcons[i]', toolbar)
        self.assertNotIn('onFunction(', toolbar)
        icons = (JAVA / 'SkinIconRenderer.java').read_text(encoding='utf-8')
        for name in ('CLASSIC98', 'TERMINAL', 'ORBITAL', 'BLUEPRINT', 'POCKET',
                     'ARCHIVE', 'TOKYO', 'INK', 'GARDEN', 'ANALOG'):
            self.assertIn('case ' + name + ':', icons)
        pixel_rows = re.findall(r'"([0-7]{8})"', icons)
        self.assertEqual(len(pixel_rows), 80)
        self.assertIn('paint.setAntiAlias(false)', icons)

    def test_music_variants_keep_original_resource_and_cancel_obsolete_work(self):
        sound = (JAVA / 'MenuSoundEngine.java').read_text(encoding='utf-8')
        for token in ('R.raw.menu_ambient', 'ThemeMusicCache.prepare', 'themeRequest == request',
                      'worker.shutdownNow()', 'setVolume(0, 0)', 'loadedTheme = selected'):
            self.assertIn(token, sound)
        self.assertNotIn('RuntimeBridge', sound)
        cache = (JAVA / 'ThemeMusicCache.java').read_text(encoding='utf-8')
        self.assertIn('File.createTempFile', cache)
        self.assertIn('temporary.renameTo(target)', cache)
        self.assertIn('current.getAsBoolean()', cache)
        self.assertIn('lastUpdateTime', cache)

    def test_loading_skin_preserves_first_frame_gate_and_reduced_motion(self):
        overlay = (JAVA / 'GameLaunchOverlay.java').read_text(encoding='utf-8')
        for token in ('new SkinLaunchRenderer', 'skinRenderer.draw(', 'EXTRA_EFFECTS',
                      'music, themeIndex', 'state.firstFrame(now, !reduced)', 'state.complete(now)'):
            self.assertIn(token, overlay)
        self.assertNotIn('RuntimeBridge', overlay)
        renderer = (JAVA / 'SkinLaunchRenderer.java').read_text(encoding='utf-8')
        for name in ('CLASSIC98', 'TERMINAL', 'ORBITAL', 'BLUEPRINT', 'POCKET',
                     'ARCHIVE', 'TOKYO', 'INK', 'GARDEN', 'ANALOG'):
            self.assertIn('case ' + name + ':', renderer)
        self.assertIn('reduced ? 0 : seconds', renderer)
        self.assertIn('window.bottom - 48*density', renderer)
        self.assertIn('window.bottom - 34*density', renderer)
        self.assertNotIn('"LSX4"', renderer)
        self.assertIn('GameProfileSettings.EXTRA_GAME_TITLE', overlay)
        self.assertIn('TruncateAt.END', renderer)
        self.assertNotIn('firstFrame(', renderer)


if __name__ == '__main__':
    unittest.main()

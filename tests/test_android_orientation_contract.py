from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'android-app/app/src/main/java/app/lsx4/android'


class AndroidOrientationContract(unittest.TestCase):
    def test_every_visible_screen_uses_shared_orientation(self):
        for name in ('SettingsActivity', 'MenuSectionActivity', 'DeviceInfoActivity'):
            source = (JAVA / (name + '.java')).read_text(encoding='utf-8')
            self.assertIn('UiOrientation.apply(this)', source)
            self.assertIn('extends UiActivity', source)
        main = (JAVA / 'MainActivity.java').read_text(encoding='utf-8')
        self.assertIn('UiOrientation.gameRequested(this)', main)
        self.assertIn('launcherUi.onConfigurationChanged()', main)
        self.assertIn('height > width && !UiOrientation.autoRotate(this)', main)
        editor = (JAVA / 'OverlayEditorActivity.java').read_text(encoding='utf-8')
        self.assertIn('UiOrientation.gameRequested(this)', editor)
        self.assertIn('HorizontalScrollView', editor)
        self.assertIn('UiChrome.applyInsets(root', editor)

    def test_manifest_does_not_override_menu_orientation(self):
        tree = ET.parse(ROOT / 'android-app/app/src/main/AndroidManifest.xml')
        ns = '{http://schemas.android.com/apk/res/android}'
        for node in tree.findall('./application/activity'):
            if node.get(ns + 'name').split('.')[-1] in (
                    'MainActivity', 'SettingsActivity', 'MenuSectionActivity', 'DeviceInfoActivity'):
                self.assertIsNone(node.get(ns + 'screenOrientation'))

    def test_rotation_reuses_settings_controls_and_scopes(self):
        source = (JAVA / 'SettingsActivity.java').read_text(encoding='utf-8')
        rotate = source.split('void onConfigurationChanged(', 1)[1].split('\n    }', 1)[0]
        self.assertNotIn('buildScreen', rotate)
        self.assertNotIn('recreate()', rotate)
        self.assertNotIn('.edit()', rotate)
        self.assertIn('new SettingsPaneLayout', source)
        route = source.split('private void openScreen(', 1)[1].split('\n    }', 1)[0]
        for key in ('Ps5PlatformSettings.EXTRA_PLATFORM', 'GameProfileSettings.EXTRA_GAME_TITLE_ID',
                    'GameProfileSettings.EXTRA_GAME_TITLE'):
            self.assertIn(key, route)
        pane = (JAVA / 'SettingsPaneLayout.java').read_text(encoding='utf-8')
        self.assertIn('density.apply(content, compact)', pane)
        self.assertIn('settingsPages.put(screen, root)', source)
        self.assertIn('settingsPane.showPage(buildPage(screen), screen)', source)
        self.assertIn('body.addView(page', pane)
        self.assertNotIn('buildPage(', pane)
        self.assertIn('UiChrome.applyInsets(this', pane)
        self.assertNotIn('setOnCheckedChangeListener', pane)
        self.assertNotIn('.edit()', pane)

    def test_auto_rotation_is_localized_and_cross_process_choice_is_carried(self):
        paths = list((ROOT / 'android-app/app/src/main/res').glob('values*/ui_orientation_strings.xml'))
        self.assertEqual(6, len(paths))
        for path in paths:
            self.assertIsNotNone(ET.parse(path).find("string[@name='ui_auto_rotate']"))
        source = (JAVA / 'UiActivity.java').read_text(encoding='utf-8')
        self.assertIn('getPackageName().equals(intent.getComponent().getPackageName())', source)
        self.assertIn('UiOrientation.inherit(this, intent)', source)
        source = (JAVA / 'LauncherUi.java').read_text(encoding='utf-8')
        self.assertIn('R.string.ui_auto_rotate', source)
        self.assertIn('UiOrientationPolicy.layoutForBounds(homeStyle', source)


if __name__ == '__main__':
    unittest.main()

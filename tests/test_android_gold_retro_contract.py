from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'android-app/app/src/main'
JAVA = APP / 'java/app/lsx4/android'


class GoldRetroContract(unittest.TestCase):
    def test_only_gold_import_and_launch(self):
        platform = (JAVA / 'RetroPlatform.java').read_text(encoding='utf8')
        self.assertIn('"com.jetcalls.lsx4.gold".equals(packageName)', platform)
        launcher = (JAVA / 'LauncherUi.java').read_text(encoding='utf8')
        self.assertIn('RetroLibrary.entries(activity)', launcher)
        self.assertIn('RetroPlatform.allowed(activity.getPackageName(), game.platform)', launcher)
        activity = (JAVA / 'RetroGameActivity.java').read_text(encoding='utf8')
        self.assertIn('RetroPlatform.allowed(getPackageName(), platform)', activity)
        self.assertNotIn('RuntimeBridge', activity)
        self.assertNotIn('GameActivity.class', activity)

    def test_native_payload_is_gold_only_and_verified(self):
        gradle = (ROOT / 'android-app/app/build.gradle').read_text(encoding='utf8')
        self.assertIn('if (goldDistribution) {\n                jniLibs.srcDir', gradle)
        self.assertIn('verify_gold_retro_payload.py', gradle)
        manifest = ET.parse(APP / 'AndroidManifest.xml').getroot()
        ns = '{http://schemas.android.com/apk/res/android}'
        retro = next(a for a in manifest.find('application').findall('activity')
                     if a.get(ns + 'name') == 'app.lsx4.android.RetroGameActivity')
        self.assertEqual(':retro', retro.get(ns + 'process'))
        self.assertEqual('false', retro.get(ns + 'exported'))

    def test_badges_and_order_include_both_platforms(self):
        launcher = (JAVA / 'LauncherUi.java').read_text(encoding='utf8')
        self.assertIn('new String[]{PLATFORM_PS4, PLATFORM_PS5, "ps1", "psp"}', launcher)
        self.assertIn('game.platform.toUpperCase(Locale.ROOT)', launcher)
        self.assertIn('isValidLibraryId(titleId)', launcher)

    def test_six_locales_and_no_dated_promise(self):
        keys = None
        for locale in ('values', 'values-ru', 'values-de', 'values-es', 'values-fr', 'values-zh-rCN'):
            source = APP / f'res/{locale}/retro_strings.xml'
            values = {e.get('name'): ''.join(e.itertext()) for e in ET.parse(source).getroot()}
            self.assertEqual(keys or set(values), set(values))
            keys = set(values)
            self.assertTrue(all(values.values()))
            self.assertNotIn('\u2014', ''.join(values.values()))
            promo = ET.parse(APP / f'res/{locale}/gold_promo_strings.xml').getroot()
            text = ''.join(next(e for e in promo if e.get('name') == 'gold_promo_platforms').itertext())
            self.assertNotIn('16', text)
            self.assertNotIn('2026', text)

    def test_announcements_text_only_and_read_acknowledgement(self):
        source = (JAVA / 'AnnouncementController.java').read_text(encoding='utf8')
        self.assertIn('setInstanceFollowRedirects(false)', source)
        self.assertIn('output.size() + length > AppAnnouncement.MAX_BYTES', source)
        self.assertIn('value.channel + ".read." + value.fingerprint', source)
        self.assertIn('if (!disposed)', source)
        self.assertNotIn('WebView', source)
        self.assertNotIn('ACTION_VIEW', source)
        self.assertIn('dialog.setOnDismissListener', source)
        self.assertIn('worker.shutdownNow()', source)
        self.assertNotIn('RuntimeBridge', source)

    def test_retro_uses_actual_ps4_overlay_and_editor(self):
        activity = (JAVA / 'RetroGameActivity.java').read_text(encoding='utf8')
        self.assertIn('new MainActivity.DualShockOverlayView', activity)
        self.assertIn('new MainActivity.GameMenuHandleView', activity)
        self.assertIn('OverlayLayoutStore.readAll(preferences)', activity)
        self.assertIn('RetroPadInput.key(platform, mask)', activity)
        self.assertIn('UiOrientation.gameRequested(this)', activity)
        self.assertNotIn('private Button button(', activity)
        self.assertIn('extends OverlayEditorActivity', (JAVA / 'RetroOverlayEditorActivity.java').read_text())

if __name__ == '__main__':
    unittest.main()

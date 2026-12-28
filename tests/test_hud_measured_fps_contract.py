from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class MeasuredFps(unittest.TestCase):
    def test_no_invented_capture_compensation(self):
        source = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/MainActivity.java').read_text()
        body = source.split('private static CharSequence formatFpsWithScreencastNote(String fps) {', 1)[1].split('\n    }', 1)[0]
        self.assertIn('return fps;', body)
        self.assertNotIn('new SpannableString', body)
        self.assertNotIn('+7-9 FPS', source)

    def test_debug_default_preserves_explicit_preference(self):
        source = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/MainActivity.java').read_text()
        self.assertEqual(source.count('getBoolean(SettingsActivity.K_PERF_HUD, BuildConfig.DEBUG)'), 2)
        settings = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/SettingsActivity.java').read_text()
        self.assertIn('preferenceCheck(R.string.debug_hud, K_PERF_HUD, BuildConfig.DEBUG)', settings)

if __name__ == '__main__':
    unittest.main()

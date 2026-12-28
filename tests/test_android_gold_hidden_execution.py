"""Execute the release gate; keep all theme IDs/code without exposing Gold."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'android-app/app/src/main/java/app/lsx4/android'


class GoldHidden(unittest.TestCase):
    def test_actual_gate_preserves_catalog_and_free_theme_ids(self):
        javac = shutil.which('javac') or 'C:/Program Files/Android/Android Studio/jbr/bin/javac.exe'
        java = str(Path(javac).with_name('java.exe' if os.name == 'nt' else 'java'))
        with tempfile.TemporaryDirectory(prefix='lsx4-gold-hidden-') as raw:
            work = Path(raw)
            unit = work / 'GoldHiddenCheck.java'
            config = work / 'BuildConfig.java'
            config.write_text('package app.lsx4.android; final class BuildConfig { '
                              'static final String APPLICATION_ID="com.jetcalls.lsx4"; }', encoding='utf-8')
            unit.write_text('''package app.lsx4.android;
public class GoldHiddenCheck {
 public static void main(String[] args) {
  if(GoldFeatures.available()) throw new AssertionError("Gold was exposed");
  if(GoldFeatures.visibleThemeCount(14)!=4) throw new AssertionError("extra cards visible");
  for(int i=0;i<4;i++) if(SkinSpec.availableTheme(i)!=i) throw new AssertionError("free ID moved");
  for(int i=4;i<14;i++) {
   if(SkinSpec.clampTheme(i)!=i || SkinSpec.forTheme(i)==SkinSpec.ORIGINAL)
    throw new AssertionError("saved catalog deleted or reindexed");
   if(SkinSpec.availableTheme(i)!=0) throw new AssertionError("hidden saved theme remains active");
  }
  for(int i:new int[]{-1,14,Integer.MIN_VALUE,Integer.MAX_VALUE})
   if(SkinSpec.availableTheme(i)!=0) throw new AssertionError("unsafe index");
  if(GoldFeatures.visibleThemeCount(2)!=2) throw new AssertionError("small catalog broken");
 }
}''', encoding='utf-8')
            command = [javac, '-encoding', 'UTF-8', '-d', str(work), str(JAVA/'GoldFeatures.java'),
                       str(JAVA/'SkinSpec.java'), str(config), str(unit)]
            result = subprocess.run(command, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            subprocess.run([java, '-cp', str(work), 'app.lsx4.android.GoldHiddenCheck'], check=True, timeout=15)

    def test_picker_and_all_runtime_sinks_use_availability_not_raw_catalog(self):
        picker = (JAVA/'ThemePickerView.java').read_text(encoding='utf-8')
        self.assertIn('new ThemeCard[GoldFeatures.visibleThemeCount(PlayStationHomeView.THEMES.length)]', picker)
        self.assertIn('index >= cards.length', picker)
        for name in ('LauncherUi', 'UiSkin', 'MenuSectionActivity', 'DeviceInfoBackground',
                     'DeviceInfoActivity', 'PlayStationHomeView', 'GameLaunchOverlay',
                     'MenuSoundEngine', 'MenuCardList'):
            source = (JAVA/(name+'.java')).read_text(encoding='utf-8')
            self.assertIn('SkinSpec.availableTheme', source, name)
            self.assertNotIn('SkinSpec.clampTheme', source, name)
        section = (JAVA/'MenuSectionActivity.java').read_text(encoding='utf-8')
        self.assertEqual(section.count('if (SkinSpec.availableTheme(index) != index) return;'), 2)

    def test_purchase_controls_are_hidden_and_disconnected(self):
        source = (JAVA/'SupporterPurchaseView.java').read_text(encoding='utf-8')
        self.assertIn('if (!GoldFeatures.purchasesAvailable()) setVisibility(GONE)', source)
        self.assertIn('available = GoldFeatures.purchasesAvailable() && enabled', source)
        self.assertIn('if (!GoldFeatures.purchasesAvailable()) return;', source)
        for path in JAVA.glob('*.java'):
            if path.name != 'SupporterPurchaseView.java':
                self.assertNotIn('new SupporterPurchaseView(', path.read_text(encoding='utf-8'), path.name)

    def test_fallback_does_not_rewrite_saved_preferences(self):
        source = (JAVA/'GoldFeatures.java').read_text(encoding='utf-8')
        self.assertNotIn('SharedPreferences', source)
        self.assertNotIn('putInt', source)
        self.assertNotIn('remove(', source)
        self.assertIn('values()[index - 3]', (JAVA/'SkinSpec.java').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

"""Run the real edition gate for paid, free and unrelated package identities."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'android-app/app/src/main/java/app/lsx4/android'


class GoldEdition(unittest.TestCase):
    def test_all_catalog_ids_unlocked_only_in_exact_paid_package(self):
        javac = shutil.which('javac') or 'C:/Program Files/Android/Android Studio/jbr/bin/javac.exe'
        java = str(Path(javac).with_name('java.exe' if os.name == 'nt' else 'java'))
        for package in ('com.jetcalls.lsx4.gold', 'com.jetcalls.lsx4', 'app.lsx4.android',
                        'com.jetcalls.lsx4.gold.test', 'com.jetcalls.lsx4.gold.fake'):
            with self.subTest(package=package), tempfile.TemporaryDirectory(prefix='lsx4-gold-edition-') as directory:
                work=Path(directory)
                config=work/'BuildConfig.java'
                config.write_text('package app.lsx4.android; final class BuildConfig {'
                                  f'static final String APPLICATION_ID="{package}"; }}', encoding='utf-8')
                oracle=work/'GoldCheck.java'
                oracle.write_text('''package app.lsx4.android;
public class GoldCheck {
 public static void main(String[] args) {
  boolean paid=Boolean.parseBoolean(args[0]);
  if(GoldFeatures.available()!=paid)throw new AssertionError("wrong edition");
  if(GoldFeatures.purchasesAvailable())throw new AssertionError("in-app purchase exposed");
  if(GoldFeatures.visibleThemeCount(14)!=(paid?14:4))throw new AssertionError("catalog count");
  for(int i=0;i<14;i++) {
   if(SkinSpec.clampTheme(i)!=i)throw new AssertionError("saved ID lost");
   if(SkinSpec.availableTheme(i)!=(paid||i<4?i:0))throw new AssertionError("theme locked");
   if(i>=4&&SkinSpec.forTheme(i)==SkinSpec.ORIGINAL)throw new AssertionError("theme missing");
  }
  for(int i:new int[]{-1,14,Integer.MIN_VALUE,Integer.MAX_VALUE})
   if(SkinSpec.availableTheme(i)!=0)throw new AssertionError("invalid index");
 }
}''', encoding='utf-8')
                result=subprocess.run([javac,'-encoding','UTF-8','-d',str(work),str(config),
                    str(JAVA/'GoldFeatures.java'),str(JAVA/'SkinSpec.java'),str(oracle)],
                    capture_output=True,text=True,timeout=30)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                subprocess.run([java,'-cp',str(work),'app.lsx4.android.GoldCheck',
                    str(package=='com.jetcalls.lsx4.gold').lower()],check=True,timeout=15)

    def test_paid_build_keeps_all_store_release_guards(self):
        gradle=(ROOT/'android-app/app/build.gradle').read_text(encoding='utf-8')
        self.assertIn('def goldDistribution = resolvedApplicationId.get() == "com.jetcalls.lsx4.gold"',gradle)
        self.assertIn('def storeDistribution = resolvedApplicationId.get() in ["com.jetcalls.lsx4", "com.jetcalls.lsx4.gold"]',gradle)
        self.assertIn('if (storeDistribution && !ps5Runtime.isFile())',gradle)
        self.assertIn('if (storeDistribution && !nativeCandidateProof.isPresent())',gradle)
        self.assertIn('storeDistribution && task.name == "preReleaseBuild"',gradle)
        self.assertIn('new ThemeCard[GoldFeatures.visibleThemeCount(PlayStationHomeView.THEMES.length)]',
                      (JAVA/'ThemePickerView.java').read_text(encoding='utf-8'))
        self.assertNotIn('com.android.billingclient',gradle)


if __name__=='__main__':unittest.main()

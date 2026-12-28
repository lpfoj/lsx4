"""Offline release identity guards; no build, signing or publishing."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReleaseVersionContract(unittest.TestCase):
    def test_versions_can_be_selected_without_changing_development_defaults(self):
        source = (ROOT / 'android-app/app/build.gradle').read_text(encoding='utf-8')
        self.assertIn('gradleProperty("lsx4VersionCode").orElse("1").get().toInteger()', source)
        self.assertIn('gradleProperty("lsx4VersionName").orElse("0.1.0").get()', source)
        self.assertIn('versionCode resolvedVersionCode', source)
        self.assertIn('versionName resolvedVersionName', source)
        self.assertIn('resolvedVersionCode < 1 || resolvedVersionName.isBlank()', source)
        self.assertIn('.orElse("app.lsx4.android")', source)
        self.assertIn('gradleProperty("applicationIdOverride")', source)

    def test_store_build_requires_both_current_runtimes(self):
        source = (ROOT / 'android-app/app/build.gradle').read_text(encoding='utf-8')
        self.assertIn('if (storeDistribution && !ps5Runtime.isFile())', source)
        self.assertIn('def storeDistribution = resolvedApplicationId.get() in ["com.jetcalls.lsx4", "com.jetcalls.lsx4.gold"]', source)
        self.assertIn('compileSdk 36', source)
        self.assertIn('targetSdk 36', source)
        self.assertIn('Refusing to package stale lsx4_executor_android', source)
        self.assertIn('Refusing to package stale lsx4_executor_ps5_android', source)

    def test_release_overlay_retains_store_permission_and_process_boundaries(self):
        import xml.etree.ElementTree as ET
        android = '{http://schemas.android.com/apk/res/android}'
        tools = '{http://schemas.android.com/tools}'
        overlay = ET.parse(ROOT / 'android-app/app/src/release/AndroidManifest.xml').getroot()
        permission = overlay.find('uses-permission')
        self.assertEqual(permission.get(android + 'name'), 'android.permission.MANAGE_EXTERNAL_STORAGE')
        self.assertEqual(permission.get(tools + 'node'), 'remove')
        self.assertEqual(overlay.find('application/profileable').get(tools + 'node'), 'remove')
        manifest = ET.parse(ROOT / 'android-app/app/src/main/AndroidManifest.xml').getroot()
        app = manifest.find('application')
        self.assertEqual(app.get(android + 'enableOnBackInvokedCallback'), 'false')
        game = next(a for a in app.findall('activity')
                    if a.get(android + 'name') == 'app.lsx4.android.GameActivity')
        self.assertEqual(game.get(android + 'enableOnBackInvokedCallback'), 'true')
        self.assertEqual(game.get(android + 'taskAffinity'), '${applicationId}.game')

    def test_store_discovery_does_not_request_undeclared_all_files_access(self):
        source = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/SharedGameStorage.java').read_text(encoding='utf-8')
        self.assertEqual(source.count('if (storeDistribution())'), 2)
        self.assertIn('"com.jetcalls.lsx4".equals(BuildConfig.APPLICATION_ID)', source)
        self.assertIn('"com.jetcalls.lsx4.gold".equals(BuildConfig.APPLICATION_ID)', source)
        self.assertIn('throw new IOException("Shared discovery is unavailable in this distribution")', source)
        self.assertNotIn('ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION', source)
        self.assertNotIn('requestAccessIfNeeded', source)

    def test_store_turnip_asset_is_verified_and_page_size_gated(self):
        gradle = (ROOT / 'android-app/app/build.gradle').read_text(encoding='utf-8')
        java = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/VulkanDriverManager.java').read_text(encoding='utf-8')
        self.assertIn('if (!bundledDriverAsAsset)', gradle)
        self.assertIn('gradleProperty("lsx4StandaloneDistribution")', gradle)
        self.assertIn('def bundledDriverAsAsset = storeDistribution ||', gradle)
        self.assertIn('assets.srcDir(generatedBundledDriverAssets)', gradle)
        self.assertIn('? "assets/drivers/${turnipPackagedName}"', gradle)
        self.assertIn('packagedSha256 != turnipDriverSha256', gradle)
        self.assertIn('_SC_PAGESIZE) > 4096', java)
        self.assertIn('bytes != 14782312L || !BUNDLED_TURNIP_SHA256.equals(sha256(staged))', java)
        self.assertIn('StandardCopyOption.ATOMIC_MOVE', java)
        self.assertIn('"org.tukaani:xz:1.10"', gradle)


if __name__ == '__main__':
    unittest.main()

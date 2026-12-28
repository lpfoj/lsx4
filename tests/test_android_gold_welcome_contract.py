from pathlib import Path
import hashlib
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'android-app/app/src/main/java/app/lsx4/android'


class GoldWelcomeContract(unittest.TestCase):
    def test_all_six_locales_have_complete_plain_copy(self):
        files = list((ROOT / 'android-app/app/src/main/res').glob('values*/gold_welcome_strings.xml'))
        self.assertEqual(len(files), 6)
        keys = None
        for file in files:
            values = {e.attrib['name']: ''.join(e.itertext()) for e in ET.parse(file).getroot()}
            self.assertEqual(keys or set(values), set(values))
            keys = set(values)
            self.assertTrue(all(values.values()))
            self.assertNotIn('\u2014', ''.join(values.values()))
            self.assertIn('iOS', values['gold_welcome_public_note'])

    def test_existing_purchasers_and_non_gold_scope(self):
        ui = (JAVA / 'GoldWelcomeDialog.java').read_text(encoding='utf-8')
        self.assertIn('GoldWelcomePolicy.shouldShow(GoldFeatures.available(), seen)', ui)
        self.assertIn('.getBoolean(GoldWelcomePolicy.SEEN, false)', ui)
        self.assertNotIn('firstInstallTime', ui)
        self.assertIn('manager.getSystemLocales()', ui)
        self.assertIn('Resources.getSystem()', ui)
        main = (JAVA / 'MainActivity.java').read_text(encoding='utf-8')
        self.assertIn('goldWelcomeDialog = GoldWelcomeDialog.maybeShow(this,', main)
        self.assertIn('() -> announcementController.start(() -> Telemetry.prompt(this))', main)
        self.assertLess(main.index('announcementController = new AnnouncementController(this)'),
                        main.index('goldWelcomeDialog = GoldWelcomeDialog.maybeShow(this,'))

    def test_close_never_waits_and_send_requires_explicit_action(self):
        ui = (JAVA / 'GoldWelcomeDialog.java').read_text(encoding='utf-8')
        self.assertIn('close.setOnClickListener(v -> dialog.dismiss())', ui)
        self.assertNotIn('close.setEnabled', ui)
        self.assertIn('send.setVisibility(View.INVISIBLE)', ui)
        self.assertIn('send.setOnClickListener(v -> submit())', ui)
        self.assertLess(ui.index('actions.addView(send'), ui.index('actions.addView(close'))
        self.assertIn('if (disposed || !dialog.isShowing() || activity.isDestroyed()) return', ui)
        self.assertIn('worker.shutdownNow()', ui)
        request = (JAVA / 'GoldSupportRequest.java').read_text(encoding='utf-8')
        for field in ('"nickname"', '"requestId"', '"publicConsent"'):
            self.assertIn(field, request)
        for forbidden in ('ANDROID_ID', 'getDeviceId', 'getAdvertisingId', 'purchaseToken'):
            self.assertNotIn(forbidden, request)
        self.assertIn('setInstanceFollowRedirects(false)', request)
        self.assertIn('id.equals(receipt.optString("requestId"))', request)

    def test_icon_is_exact_attachment_and_gold_only(self):
        image = ROOT / 'android-app/app/src/gold/res/drawable-nodpi/lsx4_gold_launcher_icon.png'
        self.assertEqual(hashlib.sha256(image.read_bytes()).hexdigest(),
                         '3b1aa7eb86036da3d04aa7ded27c79b9fcc552e308471fae3388f7c508080e8a')
        gradle = (ROOT / 'android-app/app/build.gradle').read_text(encoding='utf-8')
        self.assertIn('if (goldDistribution) res.srcDir("src/gold/res")', gradle)
        self.assertIn('? "@drawable/lsx4_gold_launcher_icon" : "@drawable/lsx4_launcher_icon"', gradle)


if __name__ == '__main__': unittest.main()

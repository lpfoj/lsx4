from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'android-app/app/src/main'

class GoldPromotionContract(unittest.TestCase):
    def test_all_six_locales_have_complete_resources(self):
        base=ET.parse(APP/'res/values/gold_promo_strings.xml').getroot()
        expected={e.get('name') for e in base}
        for locale in ['values','values-ru','values-de','values-es','values-fr','values-zh-rCN']:
            resources=ET.parse(APP/f'res/{locale}/gold_promo_strings.xml').getroot()
            self.assertEqual(expected,{e.get('name') for e in resources},locale)
            for e in resources:
                self.assertTrue(''.join(e.itertext()).strip(),(locale,e.get('name')))
                self.assertNotIn('\u2014',''.join(e.itertext()))

    def test_promotion_is_exact_free_distribution_only(self):
        source=(APP/'java/app/lsx4/android/GoldOffer.java').read_text(encoding='utf8')
        self.assertIn('return "com.jetcalls.lsx4".equals(packageName)',source)
        launcher=(APP/'java/app/lsx4/android/LauncherUi.java').read_text(encoding='utf8')
        self.assertIn('GoldOffer.visible(BuildConfig.APPLICATION_ID)',launcher)
        self.assertLess(launcher.index('root.addView(new GoldPromotionView'),launcher.index('root.addView(gameScroll'))

    def test_optional_gold_welcome_remains_gold_only(self):
        source=(APP/'java/app/lsx4/android/GoldWelcomeDialog.java').read_text(encoding='utf8')
        self.assertIn('GoldWelcomePolicy.shouldShow(GoldFeatures.available(), seen)',source)
        source=(APP/'java/app/lsx4/android/GoldFeatures.java').read_text(encoding='utf8')
        self.assertIn('"com.jetcalls.lsx4.gold".equals(BuildConfig.APPLICATION_ID)',source)

    def test_free_dialog_does_not_collect_a_nickname_or_purchase(self):
        source=(APP/'java/app/lsx4/android/GoldPromotionDialog.java').read_text(encoding='utf8')
        for forbidden in ['EditText','GoldSupportRequest.send','BillingClient','gold_welcome_v1_seen']:
            self.assertNotIn(forbidden,source)
        self.assertIn('WebLink.open(activity, Uri.parse(GoldOffer.PLAY_URL))',source)
        self.assertIn('close.setOnClickListener(v -> dialog.dismiss())',source)

    def test_remote_metadata_is_bounded_and_no_redirects(self):
        source=(APP/'java/app/lsx4/android/GoldOffer.java').read_text(encoding='utf8')
        for required in ['setInstanceFollowRedirects(false)','output.size() + length > MAX_BYTES',
                         'connection.disconnect()','SkinSpec.values().length - 1','CACHE_MS']:
            self.assertIn(required,source)
        self.assertNotIn('POST',source)
        self.assertNotIn('lsx4_library_layout',source)

    def test_border_only_animation_is_bounded_and_accessible(self):
        source=(APP/'java/app/lsx4/android/GoldPromotionView.java').read_text(encoding='utf8')
        for required in ['areAnimatorsEnabled()','UiSkin.effects(getContext())','setRepeatCount(2)',
                         'onDetachedFromWindow()','setFocusable(true)','surface.setStroke']:
            self.assertIn(required,source)
        self.assertNotIn('setAlpha(',source)

if __name__=='__main__':unittest.main()

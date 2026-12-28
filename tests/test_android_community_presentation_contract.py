from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'android-app/app/src/main/java/app/lsx4/android'

class CommunityPresentationContract(unittest.TestCase):
    def test_linked_thanks_remain_compatible_with_the_live_vps_schema(self):
        model = (JAVA / 'CommunityRecognitionFeed.java').read_text(encoding='utf-8')
        self.assertIn('root.optJSONObject("supporterLinks")', model)
        self.assertIn('safeLink(supporterLinks.opt(name))', model)
        self.assertIn('records.get(i) instanceof String', model)
        ui=(JAVA/'CommunityRecognitionActivity.java').read_text(encoding='utf-8')
        self.assertIn('page.addView(footerGap, new LinearLayout.LayoutParams(-1, 0, 1))',ui)
        self.assertLess(ui.index('records = new LinearLayout'),ui.index('page.addView(footerGap'))
        self.assertIn('R.string.thanks_ios_note',ui)
        for path in (ROOT / 'android-app/app/src/main/res').glob('values*/community_recognition_strings.xml'):
            entries = {n.get('name'): n.text for n in ET.parse(path).getroot()}
            self.assertIn('ko-fi.com/lsx', entries['thanks_intro'])
    def test_recognition_uses_shared_public_data_without_backend_writes(self):
        source = (JAVA / 'CommunityRecognitionRepository.java').read_text(encoding='utf-8')
        for route in ('new URL(kind.endpoint)', 'setInstanceFollowRedirects(false)', 'CommunityRecognitionFeed.MAX_BYTES'):
            self.assertIn(route, source)
        self.assertIn('cache.getString(kind.cacheKey, null)', source)
        self.assertIn('cache.edit().putString(kind.cacheKey', source)
        model = (JAVA / 'CommunityRecognitionFeed.java').read_text(encoding='utf-8')
        for route in ('https://lsx45.app/api/supporters', 'https://lsx45.app/api/credits'):
            self.assertIn(route, model)
        self.assertNotIn('POST', source); self.assertNotIn('Authorization', source)
        ui = (JAVA / 'CommunityRecognitionActivity.java').read_text(encoding='utf-8')
        for route in ('AppLocale.wrap(base)', 'UiOrientation.apply(this)', 'repository.cached()', 'repository.refresh()',
                      'token != generation', 'worker.shutdownNow()', 'sounds.release()'):
            self.assertIn(route, ui)
    def test_pages_are_localized_and_refer_to_ios(self):
        resources = list((ROOT / 'android-app/app/src/main/res').glob('values*/community_recognition_strings.xml'))
        self.assertEqual(6, len(resources)); keys = None
        for path in resources:
            entries = {n.get('name'): n.text for n in ET.parse(path).getroot()}
            self.assertTrue(all(entries.values())); self.assertEqual(keys or set(entries), set(entries)); keys = set(entries)
            for note in ('thanks_ios_note', 'bloggers_ios_note'):
                self.assertIn('iOS', entries[note]); self.assertNotIn('Android', entries[note])
        launcher = (JAVA / 'LauncherUi.java').read_text(encoding='utf-8')
        self.assertIn('"menu:users"', launcher)
        self.assertNotIn('"menu:thanks"', launcher); self.assertNotIn('"menu:credits"', launcher)
        settings = (JAVA / 'SettingsActivity.java').read_text(encoding='utf-8')
        self.assertIn('CommunityRecognitionActivity.class', settings)
        self.assertIn('thanksCategory()', settings)
        self.assertIn('root.addView(additionalInformationCategory())', settings)
        ui=(JAVA/'CommunityRecognitionActivity.java').read_text(encoding='utf-8')
        self.assertIn('EXTRA_ADDITIONAL_INFORMATION',ui)
        self.assertIn('R.string.bloggers_title',ui)

    def test_additional_information_matches_restored_ios_copy_and_stays_separate_from_thanks(self):
        files = list((ROOT / 'android-app/app/src/main/res').glob('values*/community_recognition_strings.xml'))
        for path in files:
            entries = {n.get('name'): n.text for n in ET.parse(path).getroot()}
            for key in ('bloggers_title', 'bloggers_intro', 'bloggers_empty', 'bloggers_ios_note'):
                self.assertTrue(entries[key])
            self.assertNotIn('ko-fi', entries['bloggers_intro'])
            self.assertNotIn('\u2014', entries['bloggers_intro'])
        english = {n.get('name'): n.text for n in ET.parse(ROOT / 'android-app/app/src/main/res/values/community_recognition_strings.xml').getroot()}
        self.assertEqual('Blogers&Additional Information', english['bloggers_title'])
        self.assertIn('Online mentions are detected automatically.', english['bloggers_intro'])
        self.assertIn('Anyone can request removal from the server list.', english['bloggers_intro'])
        ui=(JAVA/'CommunityRecognitionActivity.java').read_text(encoding='utf-8')
        self.assertIn('if (!additionalInformation)', ui)
        self.assertIn('CommunityRecognitionFeed.Kind.ADDITIONAL_INFORMATION', ui)
        self.assertLess(ui.index('records = new LinearLayout'), ui.index('R.string.bloggers_ios_note'))
    def test_member_list_has_no_redundant_intro_search_or_platform_copy(self):
        ui=(JAVA/'CommunityMembersActivity.java').read_text(encoding='utf-8')
        self.assertNotIn('R.string.members_intro',ui)
        self.assertNotIn('R.string.members_loaded_note',ui)
        self.assertIn('icon.setContentDescription(label)',ui)
        self.assertIn('R.string.members_empty',ui)
        self.assertIn('user.reports > 0',ui)
        self.assertNotIn('R.string.members_admin',ui)
    def test_launch_preserves_verified_frame_latch(self):
        main = (JAVA / 'MainActivity.java').read_text(encoding='utf-8')
        latch = main.split('private void latchCaughtGuestFrame()', 1)[1].split('\n    }', 1)[0]
        self.assertIn('loadingState.status() == LoadingProgressState.Status.ERROR', latch)
        self.assertLess(latch.index('frameCaught = true'), latch.index('launchPresentation.firstFrame()'))
        self.assertIn('hasNativeGuestPresent()', main); self.assertIn('PixelCopy.request(', main)
        overlay = (JAVA / 'GameLaunchOverlay.java').read_text(encoding='utf-8')
        for route in ('new LaunchParticleField(random.nextLong(), style)', 'ValueAnimator.areAnimatorsEnabled()',
                      'sounds.setAmbientLevel(1 - blend)', 'sounds.release()', 'if (failed || released) return'):
            self.assertIn(route, overlay)
        self.assertNotIn('RuntimeBridge', overlay); self.assertNotIn('Thread.sleep', overlay)
        self.assertLess(overlay.index('paint.setColor(0xffffffff); paint.setShader(gradient)'),
                        overlay.index('paint.setColor(Math.round(eased * 255) << 24)'))
    def test_blur_only_records_background_and_has_bounded_fallback(self):
        source = (JAVA / 'GlassBackdrop.java').read_text(encoding='utf-8')
        for route in ('Build.VERSION.SDK_INT >= 31', 'createBlurEffect', 'GlassPixels.blur(', '/ 320f',
                      'now - preparedAt', 'discardDisplayList()', 'getLocalVisibleRect'):
            self.assertIn(route, source)
        self.assertNotIn('PixelCopy', source)
        self.assertIn('BLUR_DP = .85f', source)
        self.assertIn('canvas.scale(lens, lens, bounds.centerX(), bounds.centerY())', source)
        home = (JAVA / 'PlayStationHomeView.java').read_text(encoding='utf-8')
        self.assertIn('new GlassBackdrop(this, this::drawBackground)', home)
        self.assertIn('if (!value) glass.release()', home); self.assertNotIn('setRenderEffect(', home)
    def test_stronger_settings_glass_does_not_change_game_menu_glass(self):
        glass=(JAVA/'GlassBackdrop.java').read_text(encoding='utf-8')
        self.assertIn('BLUR_DP = .85f',glass)
        self.assertIn('SETTINGS_BLUR_DP = 5.5f',glass)
        self.assertIn('settingsStyle ? SETTINGS_BLUR_DP : BLUR_DP',glass)
        self.assertIn('0x680b1524',glass)
        self.assertIn('0x66d7e7fc',glass)
        self.assertIn('settingsBackdrop.useSettingsGlass()', (JAVA/'SettingsActivity.java').read_text(encoding='utf-8'))
        self.assertNotIn('useSettingsStyle', (JAVA/'PlayStationHomeView.java').read_text(encoding='utf-8'))

    def test_member_directory_is_public_localized_and_reads_registration_origin(self):
        source = (JAVA / 'CommunityMembersRepository.java').read_text(encoding='utf-8')
        self.assertIn('https://lsx45.app/api/users?limit=100', source)
        self.assertIn('setInstanceFollowRedirects(false)', source)
        self.assertNotIn('Authorization', source); self.assertNotIn('POST', source)
        model = (JAVA / 'CommunityMemberPage.java').read_text(encoding='utf-8')
        self.assertIn('entry.opt("clientPlatform")', model)
        view = (JAVA / 'CommunityMembersActivity.java').read_text(encoding='utf-8')
        for icon in ('ic_member_android', 'ic_member_apple', 'ic_members'):
            self.assertIn(icon, view)
        for source in (model, view): self.assertNotIn('Build.MANUFACTURER', source)
        files = list((ROOT / 'android-app/app/src/main/res').glob('values*/community_members_strings.xml'))
        self.assertEqual(6, len(files)); expected = None
        for path in files:
            values = {node.get('name'): node.text for node in ET.parse(path).getroot()}
            self.assertEqual(expected or set(values), set(values)); expected = set(values)
            self.assertTrue(all(values.values()))
    def test_landscape_list_density_does_not_change_preference_values(self):
        home = (JAVA / 'PlayStationHomeView.java').read_text(encoding='utf-8')
        self.assertIn('UiListDensity.ribbonPitch(compactList())', home)
        self.assertIn('item.device && s > 0.02f && !compact', home)
        self.assertIn('UiListDensity.classicCover(compact)', (JAVA / 'LauncherUi.java').read_text(encoding='utf-8'))
        member = (JAVA / 'CommunityMemberPage.java').read_text(encoding='utf-8')
        self.assertIn('entry.getJSONArray("clientPlatforms")', member)
        self.assertIn('else if (!known.equals("unknown")) flags.add(known)', member)

if __name__ == '__main__': unittest.main()

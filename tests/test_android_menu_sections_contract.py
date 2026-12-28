import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / 'android-app/app/src/main/java/app/lsx4/android'
RES = ROOT / 'android-app/app/src/main/res'


class MenuSectionsContract(unittest.TestCase):
    def test_utility_items_precede_games_and_exist_in_list_mode(self):
        source = (JAVA / 'LauncherUi.java').read_text(encoding='utf-8')
        items = source.split('private List<PlayStationHomeView.Item> homeItems(', 1)[1].split('private static File', 1)[0]
        for key in ('"device"', '"menu:themes"', '"menu:cache"', '"menu:compatibility"'):
            self.assertLess(items.index(key), items.index('PLATFORM_PS4, PLATFORM_PS5'))
        self.assertNotIn('"menu:settings"', items)
        self.assertIn('homeItems(Collections.emptyList())', source)
        rendered = source.split('private void renderVisibleGames()', 1)[1].split('private View utilityRow(', 1)[0]
        self.assertIn('if (item.device) continue;', rendered)
        self.assertIn('settings.setOnClickListener(view -> openMenuSettings())', source)
        utility = source.split('private View utilityRow(', 1)[1].split('private View gameRow(', 1)[0]
        for token in ('R.drawable.ic_device', 'R.drawable.ic_compatibility', 'label(item.title, 14', 'dp(compact ? 32 : 44)'):
            self.assertIn(token, utility)
        view_menu = source.split('private void showHomeStyleMenu(', 1)[1].split('private void setHomeTheme(', 1)[0]
        self.assertNotIn('addSubMenu', view_menu)

    def test_catalog_snapshot_is_complete_pinned_and_separate_from_user_labels(self):
        snapshot = json.loads((RES / 'raw/compatibility_catalog.json').read_text(encoding='utf-8'))
        self.assertRegex(snapshot['revision'], r'^[a-f0-9]{40}$')
        self.assertEqual(104, len(snapshot['games']))
        self.assertEqual(104, len({game['title'] for game in snapshot['games']}))
        for game in snapshot['games']:
            self.assertRegex(game['image'], r'^assets/screenshots/[a-z0-9-]+\.(jpg|png)$')
            self.assertIn(game['platform'], ('PS1', 'PS4', 'PS5'))
        screen = (JAVA / 'MenuSectionActivity.java').read_text(encoding='utf-8')
        self.assertNotIn('GameCompatibilityRepository', screen)
        self.assertNotIn('RuntimeBridge', screen)
        self.assertIn('R.string.menu_device_scope', screen)
        self.assertIn('R.string.menu_fps_reading', screen)
        self.assertIn('refreshCatalogue()', screen)
        self.assertIn('CompatibilityCatalog.refresh(packagedCatalog)', screen)
        self.assertIn('for (CompatibilityCatalog.Entry game : catalog.entries)', screen)
        self.assertNotIn('GameLibraryView.visible', screen)
        self.assertIn('catalog.entries.size()', screen)

    def test_catalog_images_are_bounded_async_pinned_and_stale_results_rejected(self):
        source = (JAVA / 'CompatibilityCatalog.java').read_text(encoding='utf-8')
        for guard in ('readBounded', '8 * 1024 * 1024', 'setInstanceFollowRedirects(false)',
                      'setConnectTimeout(6000)', 'setReadTimeout(8000)', 'File.createTempFile',
                      'bounds.outWidth > 16384', '1280', 'temporary.delete()'):
            self.assertIn(guard, source)
        self.assertIn('revision + "/" + entry.image', source)
        screen = (JAVA / 'MenuSectionActivity.java').read_text(encoding='utf-8')
        self.assertIn('worker.execute', screen)
        self.assertIn('token != request', screen)
        self.assertIn('worker.shutdownNow()', screen)

    def test_fps_has_explicit_video_samples_and_separate_user_estimates(self):
        data = json.loads((RES / 'raw/compatibility_performance.json').read_text(encoding='utf-8'))
        catalog = json.loads((RES / 'raw/compatibility_catalog.json').read_text(encoding='utf-8'))
        files = {game['image'].split('/')[-1] for game in catalog['games']}
        videos = {video['id']: video for video in data['videos']}
        self.assertEqual('sampled_gameplay_hud_not_benchmark', data['kind'])
        self.assertEqual({'CQpTIQlKarM', '4UmC0u8DJmY'}, set(videos))
        for video in videos.values():
            self.assertEqual('user_confirmed', video['device_source'])
            self.assertIn('8 Gen 5', video['device'])
        for file, samples in data['samples'].items():
            self.assertIn(file, files)
            self.assertTrue(samples)
            for sample in samples:
                self.assertGreater(sample['fps'], 0)
                self.assertLessEqual(sample['fps'], 240)
                self.assertGreaterEqual(sample['second'], 0)
                self.assertLess(sample['second'], videos[sample['video']]['seconds'])
        policy = data['gen3_user_estimate']
        self.assertEqual([50, 60], policy['small_indie_fps'])
        self.assertEqual(-10, policy['aaa_delta_fps'])
        self.assertEqual(['bloodborne.jpg'], policy['aaa'])
        self.assertFalse(set(policy['aaa']) & set(policy['small_indie']))
        self.assertTrue(set(policy['small_indie']) <= files)
        self.assertNotIn('medievil.jpg', policy['aaa'])
        self.assertNotIn('limbo.jpg', data['samples'])
        self.assertEqual(30, data['samples']['hyper-light-drifter.jpg'][0]['fps'])
        self.assertEqual(45, data['samples']['dreaming-sarah.jpg'][0]['fps'])
        screen = (JAVA / 'MenuSectionActivity.java').read_text(encoding='utf-8')
        for token in ('R.string.menu_fps_video', 'R.string.menu_fps_estimate',
                      'R.string.menu_fps_sample_scope', 'R.string.menu_fps_aaa_policy',
                      'performance.range(catalog.aaaDelta)'):
            self.assertIn(token, screen)
        for token in ('sample.url()', 'sample.time()', '&t='):
            self.assertNotIn(token, screen)

    def test_one_shared_video_link_in_every_game_detail_without_timestamp(self):
        screen = (JAVA / 'MenuSectionActivity.java').read_text(encoding='utf-8')
        self.assertEqual(1, screen.count('https://www.youtube.com/watch?v=jRe0-FwPfY0'))
        details = screen.split('CompatibilityCatalog.Entry game =', 1)[1].split('private void showPerformance', 1)[0]
        for token in ('R.string.menu_catalog_video', 'Uri.parse(displayedCatalog.videoUrl.isEmpty() ? CATALOG_VIDEO_URL : displayedCatalog.videoUrl)', 'details.addView(video)'):
            self.assertIn(token, details)
        self.assertLess(details.index('details.addView(video)'), details.index('if (!active) return;'))
        self.assertNotIn('performance.samples.isEmpty()', details)

    def test_menu_style_theme_music_and_orientation_are_shared(self):
        source = (JAVA / 'MenuSectionActivity.java').read_text(encoding='utf-8')
        for contract in ('new MenuCardList(this)', 'selector.setMenuStyle(style)',
                         'selector.setTheme(theme)', 'new MenuSoundEngine', 'sounds.release()',
                         'UiOrientation.apply(this)', 'Configuration.ORIENTATION_LANDSCAPE',
                         'state.putString("selected", selectedKey)', 'backdrop.setActive(false)',
                         'putInt("launcher_home_theme_v1", index)'):
            self.assertIn(contract, source)
        self.assertNotIn('TextView rotate', source)
        self.assertNotIn('R.string.menu_horizontal', source)
        self.assertIn('body.setOrientation(LinearLayout.HORIZONTAL)', source)
        self.assertIn('selector.setCompactRail(!horizontal())', source)
        self.assertIn('selector.revealSelection()', source)

    def test_device_information_is_adaptive_with_vulkan_shader_and_extension_lists(self):
        source = (JAVA / 'DeviceInfoActivity.java').read_text(encoding='utf-8')
        for contract in ('UiOrientation.apply(this)', 'GridLayout', 'portraitTabs.setColumnCount(3)', 'portrait ? -1 : 0',
                         'shaderFeatures(facts)', 'facts.get("vk.extensions")', 'facts.get("vk.supported")'):
            self.assertIn(contract, source)
        manifest = (ROOT / 'android-app/app/src/main/AndroidManifest.xml').read_text(encoding='utf-8')
        device = manifest.split('android:name="app.lsx4.android.DeviceInfoActivity"', 1)[1].split('/>', 1)[0]
        self.assertNotIn('screenOrientation', device)
        self.assertIn('android:process=":deviceinfo"', device)
        self.assertNotIn('TextView rotate', source)

    def test_section_cards_always_show_titles_and_small_uncropped_thumbnails(self):
        source = (JAVA / 'MenuCardList.java').read_text(encoding='utf-8')
        for contract in ('label(item.title, compactRail ? 13 : 16', 'dp(84)', 'dp(52)', 'ScaleType.FIT_CENTER',
                         'new ThemeIcon', 'palette.gradientStart', 'setContentDescription(item.title)'):
            self.assertIn(contract, source)
        scroll = source.split('protected void onScrollChanged(', 1)[1].split('protected void onSizeChanged', 1)[0]
        self.assertNotIn('selectKey', scroll)

    def test_new_strings_are_localized_in_every_supported_locale(self):
        expected = None
        for path in RES.glob('values*/menu_section_strings.xml'):
            keys = {node.attrib['name'] for node in ET.parse(path).getroot()}
            if expected is None: expected = keys
            self.assertEqual(expected, keys)
        self.assertEqual(6, len(list(RES.glob('values*/menu_section_strings.xml'))))

"""The per-game Preset card must describe exactly what the native and Java presets apply."""
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'funnel-arm/src/common/title_scoped_optimization_marker.h'
JAVA = ROOT / 'android-app/app/src/main/java/app/lsx4/android'
RES = ROOT / 'android-app/app/src/main/res'
LOCALES = ['values', 'values-ru', 'values-de', 'values-es', 'values-fr', 'values-zh-rCN']
CARD_STRINGS = ['game_preset_title', 'game_preset_recommended', 'game_preset_none',
                'game_preset_value_on', 'game_preset_value_off', 'game_preset_patch',
                'game_preset_native', 'game_preset_override_note', 'game_preset_cpu_base']


def native_presets():
    text = HEADER.read_text(encoding='utf-8')
    table = text[text.index('TitleOptimizationPresets{{'):text.index('}};')]
    result = {}
    for title, marker in re.findall(r'\{"(CUSA\d{5})", "([a-z0-9-]+)"\}', table):
        result.setdefault(title, []).append(marker)
    return result


def java_mirror():
    text = (JAVA / 'TitlePresetCatalog.java').read_text(encoding='utf-8')
    result = {}
    for title, body in re.findall(r'presets\.put\("(CUSA\d{5})",.*?Arrays\.asList\((.*?)\)\)\);',
                                  text, re.S):
        result[title] = re.findall(r'"([a-z0-9-]+)"', body)
    return result


def strings(folder):
    tree = ET.parse(RES / folder / 'strings.xml')
    return {node.get('name'): node.text or '' for node in tree.getroot().findall('string')}


class TitlePresetCatalogContract(unittest.TestCase):
    def test_java_mirror_matches_native_table(self):
        native = native_presets()
        self.assertIn('CUSA00556', native)
        self.assertEqual(java_mirror(), native)
        size = re.search(r'std::array<TitleOptimizationPresetEntry, (\d+)>',
                         HEADER.read_text(encoding='utf-8'))
        self.assertEqual(int(size.group(1)), sum(len(v) for v in native.values()))

    def test_card_is_first_on_game_screen_and_reports_both_states(self):
        text = (JAVA / 'SettingsActivity.java').read_text(encoding='utf-8')
        body = text[text.index('private void buildGameRoot(LinearLayout root) {'):]
        self.assertTrue(body.split('\n', 2)[1].strip().startswith('addGamePresetCard(root);'))
        card = text[text.index('private void addGamePresetCard'):]
        card = card[:card.index('\n    }\n')]
        self.assertIn('R.string.game_preset_recommended', card)
        self.assertIn('R.string.game_preset_none', card)

    def test_bloodborne_effect_preset_is_a_default_not_an_override(self):
        main = (JAVA / 'MainActivity.java').read_text(encoding='utf-8')
        body = main[main.index('private void applyExtremePerformanceProfile('):]
        body = body[:body.index('\n    }\n')]
        self.assertNotRegex(body, r'putBoolean\(SettingsActivity\.K_DISABLE_')
        self.assertIn('for (String key : TitlePresetCatalog.EFFECT_PRESET_PREFERENCES)', body)
        self.assertIn('if (!appSettings.contains(key))', body)
        self.assertIn('editor.putBoolean(key, true);', body)
        catalog = (JAVA / 'TitlePresetCatalog.java').read_text(encoding='utf-8')
        mirror = catalog[catalog.index('EFFECT_PRESET_PREFERENCES ='):]
        mirror = mirror[:mirror.index(');')]
        keys = re.findall(r'SettingsActivity\.(K_[A-Z_]+)', mirror)
        self.assertEqual(len(keys), 6)
        settings = (JAVA / 'SettingsActivity.java').read_text(encoding='utf-8')
        names = {re.search(rf'{k} =\s*"([a-z_]+)"', settings).group(1) for k in keys}
        import json
        catalog_json = json.loads((ROOT / 'android-app/app/src/main/assets/game_patches.json')
                                  .read_text(encoding='utf-8'))
        games = catalog_json if isinstance(catalog_json, list) else catalog_json['games']
        users = [g for g in games if any(p['preferenceKey'] in names for p in g['patches'])]
        self.assertEqual([g['name'] for g in users], ['Bloodborne'])
        effect = [p for p in users[0]['patches'] if p['preferenceKey'] in names]
        self.assertEqual({p['preferenceKey'] for p in effect}, names)
        for patch in effect:

            self.assertEqual(patch.get('defaultEnabled', False),
                             not patch.get('inverted', True), patch['id'])

    def test_native_title_paths_exist(self):
        catalog = (JAVA / 'TitlePresetCatalog.java').read_text(encoding='utf-8')
        table = catalog[catalog.index('nativeTitlePaths() {'):]
        table = table[:table.index('return')]
        entries = re.findall(r'paths\.put\("(CUSA\d{5})",.*?Arrays\.asList\((.*?)\)\)\);',
                             table, re.S)
        self.assertTrue(entries)
        rasterizer = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp'
                      ).read_text(encoding='utf-8')
        for title, body in entries:
            for function in re.findall(r'"([A-Za-z0-9_]+)"', body):
                start = rasterizer.index(f'static bool {function}()')
                self.assertIn(f'g_game_serial == "{title}"', rasterizer[start:start + 600])

    def test_card_strings_are_localized(self):
        base = strings('values')
        for name in CARD_STRINGS + ['game_preset_item', 'game_preset_cpu']:
            self.assertIn(name, base)
        for folder in LOCALES[1:]:
            localized = strings(folder)
            for name in CARD_STRINGS:
                self.assertIn(name, localized, f'{folder}:{name}')
                self.assertNotEqual(localized[name], base[name], f'{folder}:{name} untranslated')

    def test_cpu_labels_have_default_and_russian_resources(self):
        base = strings('values')
        ru = strings('values-ru')
        java = (JAVA / 'CpuTuningSettings.java').read_text(encoding='utf-8')
        keys = re.findall(r'new Field\("([a-z_0-9]+)"', java)
        for key in keys:
            self.assertIn(f'cpu_field_{key}', base)
            self.assertIn(f'cpu_field_{key}', ru)
        for name in [n for n in base if n.startswith('cpu_choice_')]:
            self.assertIn(name, ru)

    def test_tlou_patch_titles_are_localized(self):
        import json
        catalog = json.loads((ROOT / 'android-app/app/src/main/assets/game_patches.json')
                             .read_text(encoding='utf-8'))
        games = catalog if isinstance(catalog, list) else catalog['games']
        tlou = [g for g in games if 'CUSA00556' in g['titleIds']]
        self.assertTrue(tlou)
        base = strings('values')
        for patch in tlou[0]['patches']:
            title = patch.get('title', '')
            self.assertTrue(title, patch['id'])
            self.assertEqual(base[title], patch['label'])
            for folder in LOCALES[1:]:
                localized = strings(folder)
                self.assertIn(title, localized, f'{folder}:{title}')
                self.assertNotEqual(localized[title], base[title], f'{folder}:{title}')

    def test_tlou_preset_values(self):
        profile = (JAVA / 'GameProfileSettings.java').read_text(encoding='utf-8')
        self.assertIn('tlou.put(SettingsActivity.K_ARM_GPU_FAST_PATH, Boolean.FALSE);', profile)
        self.assertIn('VulkanDriverManager.SELECTION_SYSTEM', profile)
        cpu = (JAVA / 'CpuTuningSettings.java').read_text(encoding='utf-8')
        self.assertIn('static Map<String, Integer> gameDbOverrides(String titleId)', cpu)


if __name__ == '__main__':
    unittest.main()

"""Guarded resolution port and removable defaults, without modifying a game."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'android-app/app/src/main/assets'
JAVA = ROOT / 'android-app/app/src/main/java/app/lsx4/android'


class Gow3Preset(unittest.TestCase):
    def test_payload_is_resolution_only_and_every_byte_is_guarded(self):
        xml = ET.parse(ASSETS / 'patches/lsx4-bundled/GodOfWarIIIRemastered.xml').getroot()
        self.assertEqual([n.text for n in xml.findall('TitleID/ID')], ['CUSA01715'])
        metadata = xml.findall('Metadata')
        self.assertEqual(len(metadata), 1)
        meta = metadata[0]
        self.assertEqual(meta.get('AppVer'), '01.00')
        self.assertEqual(meta.get('isEnabled'), 'false')
        guards = meta.findall('Guards/Instruction')
        self.assertEqual(len(guards), 8)
        before, expected = {}, {}
        for g in guards:
            start = int(g.get('Address'), 16)
            a, b = bytes.fromhex(g.get('Original')), bytes.fromhex(g.get('Patched'))
            self.assertEqual(len(a), len(b))
            before.update({start+i: v for i, v in enumerate(a)})
            expected.update({start+i: v for i, v in enumerate(b)})
        actual = dict(before)
        lines = meta.findall('PatchList/Line')
        self.assertEqual(len(lines), 8)
        for line in lines:
            self.assertEqual(line.get('Type'), 'bytes')
            start = int(line.get('Address'), 16)
            value = bytes.fromhex(line.get('Value'))
            original = bytes(before[start+i] for i in range(len(value)))
            self.assertIn((int.from_bytes(original, 'little'), int.from_bytes(value, 'little')),
                          ((1920, 1280), (1080, 720)))
            actual.update({start+i: v for i, v in enumerate(value)})
        self.assertEqual(actual, expected)
        self.assertNotIn(0x7cd918, actual)

    def test_bundle_version_guard_and_manifest(self):
        cpp = (ROOT / 'funnel-arm/src/common/memory_patcher.cpp').read_text()
        guard = cpp.split('if (guarded_gow3_bundle) {')[1].split('if (!group.empty()')[0]
        for token in ('g_game_serial == "CUSA01715"', 'metadata_app_version == "01.00"',
                      'app_version == "01.00"', 'content_version == "01.01"',
                      'guard_count != 8', 'BundledInstructionMatches', 'continue;'):
            self.assertIn(token, guard)
        self.assertNotIn('PatchMemory(', guard)
        manifest = json.loads((ASSETS / 'patches/lsx4-bundled/files.json').read_text())
        self.assertEqual(manifest['GodOfWarIIIRemastered.xml'], ['CUSA01715'])
        self.assertIn('"GodOfWarIIIRemastered.xml"', (JAVA / 'MainActivity.java').read_text())

    def test_catalog_has_unique_master_and_localized_switch(self):
        games = json.loads((ASSETS / 'game_patches.json').read_text(encoding='utf-8'))['games']
        game = next(g for g in games if g['titleIds'] == ['CUSA01715'])
        self.assertEqual(game['presetPreferenceKey'], 'gow3_0100_mobile_preset_enabled')
        self.assertEqual(sum(bool(g.get('presetPreferenceKey')) for g in games), 1)
        self.assertEqual(len(game['patches']), 1)



        self.assertFalse(game['patches'][0]['defaultEnabled'])
        keys = [p['preferenceKey'] for g in games for p in g['patches']]
        self.assertEqual(len(keys), len(set(keys)))
        for locale in ('values', 'values-ru', 'values-de', 'values-fr', 'values-es', 'values-zh-rCN'):
            strings = ET.parse(ROOT / 'android-app/app/src/main/res' / locale /
                               'game_patch_preset.xml').getroot()
            self.assertEqual({n.get('name') for n in strings},
                             {'game_patch_preset_enabled', 'game_patch_preset_note',
                              'patch_gow3_0100_720p'})
        ui = (JAVA / 'SettingsActivity.java').read_text()
        self.assertIn('game.titleIds.contains(CpuTuningSettings.normalizeTitleId(gameTitleId))', ui)
        self.assertIn('putBoolean(game.presetPreferenceKey, checked)', ui)

    def test_execute_real_java_preference_precedence(self):
        jdk = Path(os.environ.get('JAVA_HOME', r'C:\Program Files\Android\Android Studio\jbr'))
        jar = Path(os.environ.get('ANDROID_HOME', r'C:\Users\Litesav\AppData\Local\Android\Sdk')) / 'platforms/android-35/android.jar'
        if not (jdk / 'bin/javac.exe').exists() or not jar.exists():
            self.skipTest('JDK and Android SDK required')
        program = '''package app.lsx4.android;
import java.util.*;
import java.lang.reflect.Proxy;
import android.content.SharedPreferences;
public class PresetCheck {
 public static void main(String[] args) {
  Map<String,Boolean> values = new HashMap<>();
  SharedPreferences prefs = (SharedPreferences)Proxy.newProxyInstance(
   SharedPreferences.class.getClassLoader(), new Class<?>[]{SharedPreferences.class},
   (proxy, method, a) -> {
    if (method.getName().equals("contains")) return values.containsKey((String)a[0]);
    if (method.getName().equals("getBoolean")) return values.getOrDefault((String)a[0], (Boolean)a[1]);
    throw new AssertionError(method.getName());
   });
  GamePatchCatalog.Patch gow = new GamePatchCatalog.Patch("g", "gow", 0, "", "m", "",
   Collections.emptyList(), false, true, "gow_master");
  GamePatchCatalog.Patch bb = new GamePatchCatalog.Patch("b", "bb", 0, "", "", "",
   Collections.emptyList(), true, true, "");
  assert gow.isChecked(prefs) && bb.isChecked(prefs);
  values.put("gow_master", false);
  assert !gow.isChecked(prefs) && bb.isChecked(prefs);
  values.put("gow", true);
  assert gow.isChecked(prefs); // Explicit on survives disabled defaults.
  values.put("gow", false); values.put("gow_master", true);
  assert !gow.isChecked(prefs); // Explicit off survives enabled defaults.
  values.remove("gow"); assert gow.isChecked(prefs);
  values.put("bb", true); assert !bb.isChecked(prefs); // Legacy inversion unchanged.
  values.put("bb", false); assert bb.isChecked(prefs);
 }
}'''
        with tempfile.TemporaryDirectory(prefix='lsx4-gow-preset-test-') as tmp:
            directory = Path(tmp)
            src = directory / 'PresetCheck.java'
            src.write_text(program)
            subprocess.run([str(jdk / 'bin/javac.exe'), '-cp', str(jar), '-d', tmp,
                            str(JAVA / 'GamePatchCatalog.java'), str(src)], check=True, timeout=30)
            subprocess.run([str(jdk / 'bin/java.exe'), '-ea', '-cp', tmp + os.pathsep + str(jar),
                            'app.lsx4.android.PresetCheck'], check=True, timeout=15)


if __name__ == '__main__':
    unittest.main()

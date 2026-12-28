"""TLOU catalog/payload guards; no device or game modification."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'android-app/app/src/main/assets'
XML = ASSETS / 'patches/lsx4-bundled/TheLastOfUsRemastered.xml'
EXPECTED_XML_PATCHES = 38
EXPECTED_NATIVE_PATCHES = 2


class TlouBundle(unittest.TestCase):
    def setUp(self):
        self.xml = ET.parse(XML).getroot()
        self.metadata = self.xml.findall('Metadata')
        self.catalog = json.loads((ASSETS / 'game_patches.json').read_text(encoding='utf-8'))
        self.game = next(g for g in self.catalog['games'] if g['titleIds'] == ['CUSA00556'])

    def test_exact_title_default_off_and_unique_settings(self):
        self.assertEqual([i.text for i in self.xml.findall('TitleID/ID')], ['CUSA00556'])
        native = [p for p in self.game['patches'] if p.get('native')]
        payload = [p for p in self.game['patches'] if not p.get('native')]
        self.assertEqual(len(self.metadata), EXPECTED_XML_PATCHES)
        self.assertEqual(len(payload), EXPECTED_XML_PATCHES)
        self.assertEqual(len(native), EXPECTED_NATIVE_PATCHES)
        self.assertTrue(all(p['inverted'] is False for p in self.game['patches']))
        self.assertTrue(all(m.get('isEnabled') == 'false' and m.get('AppVer') == '01.00'
                            for m in self.metadata))
        self.assertEqual({p['marker'] for p in payload},
                         {m.get('LSX4Marker') for m in self.metadata})

        liverpool = (ROOT / 'funnel-arm/src/video_core/amdgpu/liverpool.cpp').read_text(
            encoding='utf-8')
        self.assertIn('MemoryPatcher::g_game_serial != "CUSA00556"', liverpool)
        for patch in native:
            self.assertNotIn(patch['marker'], {m.get('LSX4Marker') for m in self.metadata})
            self.assertIn('ExecutorTlouNativePatchEnabled("' + patch['marker'] + '")',
                          liverpool)
            self.assertFalse(patch.get('defaultEnabled', False))
        for key in ('id', 'preferenceKey'):
            entries = [p[key] for g in self.catalog['games'] for p in g['patches']]
            self.assertEqual(len(entries), len(set(entries)))
        self.assertTrue(all(p['marker'].startswith('lsx4-tlou-0100-')
                            for p in self.game['patches']))

    def test_every_write_is_covered_by_complete_guard_and_exact_patched_bytes(self):
        all_sites = {}
        for meta in self.metadata:
            guards = meta.findall('Guards/Instruction')
            self.assertTrue(guards)
            before = {}
            after = {}
            for guard in guards:
                start = int(guard.get('Address'), 16)
                original = bytes.fromhex(guard.get('Original'))
                patched = bytes.fromhex(guard.get('Patched'))
                self.assertEqual(len(original), len(patched))
                before.update({start+i: b for i, b in enumerate(original)})
                after.update({start+i: b for i, b in enumerate(patched)})
            computed = dict(before)
            for line in meta.findall('PatchList/Line'):
                self.assertEqual(line.get('Type'), 'bytes')
                start = int(line.get('Address'), 16)
                value = bytes.fromhex(line.get('Value'))
                for i, byte in enumerate(value):
                    self.assertIn(start+i, before)

                    group = meta.get('LSX4Group', '')
                    if start+i in all_sites:
                        self.assertTrue(group)
                        self.assertEqual(all_sites[start+i], group)
                    all_sites[start+i] = group
                    computed[start+i] = byte
            self.assertEqual(computed, after)

    def test_manifest_and_java_materializer_include_file(self):
        manifest = json.loads((XML.parent / 'files.json').read_text())
        self.assertEqual(manifest[XML.name], ['CUSA00556'])
        java = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/MainActivity.java').read_text(encoding='utf-8')
        files = java.split('String[] BUNDLED_PATCH_FILES = {', 1)[1].split('};', 1)[0]
        self.assertIn('"TheLastOfUsRemastered.xml"', files)

    def test_tlou_guard_is_separate_from_existing_bloodborne_rule(self):
        cpp = (ROOT / 'funnel-arm/src/common/memory_patcher.cpp').read_text()
        self.assertIn('path.filename() == "Bloodborne.xml"', cpp)
        self.assertIn('path.filename() == "TheLastOfUsRemastered.xml"', cpp)
        gate = cpp.split('if (guarded_tlou_bundle) {', 1)[1].split('if (!group.empty()', 1)[0]
        for token in ('g_game_serial == "CUSA00556"', 'app_version == "01.00"',
                      'content_version == "01.00"', 'guard_count == 0',
                      'BundledInstructionMatches(', 'continue;'):
            self.assertIn(token, gate)

    def test_excluded_unreviewed_variants_and_honest_attribution(self):
        labels = ' '.join(p['label'] for p in self.game['patches'])
        self.assertNotIn('Bachata', labels)
        self.assertEqual({m.get('Author') for m in self.metadata[:5]},
                         {'erickmendes22'})
        self.assertTrue(all('Bachata' not in m.get('Author', '') for m in self.metadata))
        for marker in ('lsx4-tlou-0100-720p', 'lsx4-tlou-0100-bloom'):
            self.assertNotIn(marker, {m.get('LSX4Marker') for m in self.metadata})
            self.assertNotIn(marker, {p['marker'] for p in self.game['patches']})
        written_sites = {int(line.get('Address'), 16) + i
                         for m in self.metadata for line in m.findall('PatchList/Line')
                         for i in range(len(bytes.fromhex(line.get('Value'))))}
        self.assertTrue(written_sites.isdisjoint(range(0xd105fd, 0xd105ff)))
        self.assertTrue(written_sites.isdisjoint(range(0xd464a4, 0xd464ae)))
        for strings in (ROOT / 'android-app/app/src/main/res').glob('values*/strings.xml'):
            doc = ET.parse(strings).getroot()
            for entry in doc.findall('string'):
                self.assertNotIn(entry.get('name'), ('patch_title_tlou_0100_720p',
                                                     'patch_title_tlou_0100_bloom'))
                if entry.get('name', '').startswith('patch_title_tlou_0100_'):
                    self.assertNotIn('Bachata', ''.join(entry.itertext()))
        self.assertIn('experimental', labels)
        self.assertIn('not an FPS boost', labels)
        self.assertNotIn('540p', labels)
        self.assertNotIn('macOS', labels)

    def test_execute_real_instruction_guard(self):
        header = ROOT / 'funnel-arm/src/common/bundled_patch_guard.h'
        code = '#include "' + header.as_posix() + '"\n' + r'''
#include <array>
#include <cassert>
using MemoryPatcher::BundledInstructionMatches;
int main() {
  std::array<std::uint8_t, 6> original{0x0f,0x85,0x83,0x03,0,0};
  assert(BundledInstructionMatches(original,"0x400000","0f8583030000","e98403000090"));
  const auto retained=original;
  assert(!BundledInstructionMatches(original,"0x400001","0f8583030000","e98403000090"));
  assert(!BundledInstructionMatches(original,"0x3fffff","0f8583030000","e98403000090"));
  assert(!BundledInstructionMatches(original,"0x400000junk","0f8583030000","e98403000090"));
  assert(!BundledInstructionMatches(original,"","0f8583030000","e98403000090"));
  assert(!BundledInstructionMatches(original,"0x400000","",""));
  assert(!BundledInstructionMatches(original,"0x400000","0f8","e98"));
  assert(!BundledInstructionMatches(original,"0x400000","xx8583030000","xx8403000090"));
  assert(original==retained);
  std::array<std::uint8_t, 6> patched{0xe9,0x84,0x03,0,0,0x90};
  assert(BundledInstructionMatches(patched,"0x400000","0f8583030000","e98403000090"));
  patched[1]=0x85;
  assert(!BundledInstructionMatches(patched,"0x400000","0f8583030000","e98403000090"));
  assert(!BundledInstructionMatches(original,"0xffffffffffffffff","0f","e9"));
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-tlou-patch-guard-') as tmp:
            folder = Path(tmp)
            src = folder / 'guard.cpp'
            exe = folder / ('guard.exe' if os.name == 'nt' else 'guard')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            args = ([str(src), '/Fe:' + str(exe), '/Fo:' + str(folder / 'guard.obj')]
                    if msvc else [str(src), '-o', str(exe)])
            result = subprocess.run(cmd + args, cwd=folder, env=env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            subprocess.run([str(exe)], check=True, timeout=10)

if __name__ == '__main__':
    unittest.main()

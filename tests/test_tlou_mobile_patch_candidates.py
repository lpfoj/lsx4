"""Offline byte-level contracts, not gameplay/FPS acceptance."""
from pathlib import Path
import struct
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
XML = ROOT / 'android-app/app/src/main/assets/patches/lsx4-bundled/TheLastOfUsRemastered.xml'
NEW = {'lsx4-tlou-0100-standard-shadows', 'lsx4-tlou-0100-foreground-lod-08'}


def writes(meta):
    result = {}
    for line in meta.findall('PatchList/Line'):
        assert line.get('Type') == 'bytes'
        start = int(line.get('Address'), 16)
        result.update({start+i: b for i, b in enumerate(bytes.fromhex(line.get('Value')))})
    return result


def matches(image, guard):
    start = int(guard.get('Address'), 16)
    old = bytes.fromhex(guard.get('Original'))
    new = bytes.fromhex(guard.get('Patched'))
    return bytes(image[start+i] for i in range(len(old))) in (old, new)


class MobileCandidates(unittest.TestCase):
    def setUp(self):
        self.entries = ET.parse(XML).getroot().findall('Metadata')
        self.by_marker = {m.get('LSX4Marker'): m for m in self.entries}

    def test_new_writes_do_not_overlap_any_other_writes_or_guards(self):
        for marker in NEW:
            mine = set(writes(self.by_marker[marker]))
            for other in self.entries:
                if other.get('LSX4Marker') == marker:
                    continue
                self.assertFalse(mine.intersection(writes(other)))
                for guard in other.findall('Guards/Instruction'):
                    start = int(guard.get('Address'), 16)
                    self.assertFalse(mine.intersection(
                        range(start, start+len(bytes.fromhex(guard.get('Original'))))))

    def test_all_1024_enabled_combinations_commute_and_are_idempotent(self):
        original = {}
        for meta in self.entries:
            for guard in meta.findall('Guards/Instruction'):
                start = int(guard.get('Address'), 16)
                for i, b in enumerate(bytes.fromhex(guard.get('Original'))):
                    self.assertEqual(original.get(start+i, b), b)
                    original[start+i] = b
        def check(selected):
            outcomes = []
            for order in (selected, list(reversed(selected))):
                image = dict(original)
                for _ in range(2):
                    for meta in order:
                        self.assertTrue(all(matches(image, g) for g in meta.findall('Guards/Instruction')))
                        image.update(writes(meta))
                outcomes.append(image)
            self.assertEqual(outcomes[0], outcomes[1])

        base = self.entries[:10]
        for mask in range(1 << len(base)):
            check([m for i, m in enumerate(base) if mask & (1 << i)])


        for i, a in enumerate(self.entries):
            for b in self.entries[i + 1:]:
                group = a.get('LSX4Group', '')
                if group and group == b.get('LSX4Group', ''):
                    continue
                check([a, b])
        chosen, groups = [], set()
        for meta in self.entries:
            group = meta.get('LSX4Group', '')
            if group in groups:
                continue
            if group:
                groups.add(group)
            chosen.append(meta)
        check(chosen)

    def test_shadow_changes_only_override_selector_default(self):
        meta = self.by_marker['lsx4-tlou-0100-standard-shadows']
        self.assertEqual(writes(meta), {0xd46416: 0})
        g = meta.find('Guards/Instruction')
        old, new = (bytes.fromhex(g.get(k)) for k in ('Original', 'Patched'))
        self.assertEqual(old[:6], bytes.fromhex('c78374010000'))
        self.assertEqual(new[:9], old[:9])
        self.assertEqual(old[6:], b'\1\1\1\1')
        self.assertEqual(new[6:], b'\1\1\1\0')
        manual = meta.findall('Guards/Instruction')[1]
        self.assertEqual(manual.get('Original'), manual.get('Patched'))

    def test_each_new_guard_rejects_unknown_bytes_including_literal(self):
        for marker in NEW:
            for g in self.by_marker[marker].findall('Guards/Instruction'):
                start = int(g.get('Address'), 16)
                old = bytes.fromhex(g.get('Original'))
                image = {start+i: b for i, b in enumerate(old)}
                self.assertTrue(matches(image, g))

                image[start] ^= 0xff
                self.assertFalse(matches(image, g))

    def test_remaining_six_original_payloads_unchanged(self):
        expected = {
            'ssao': {0xd46363: '00'},
            'motion-blur': {0xd463e2: '00', 0xd46824: '00'},
            'dof': {0xd463fe: '00'},
            'sun-shadows': {0xcefd22: 'e98403000090'},
            'subsurface': {0xcf2490: 'e9330b000090'},
            'frame-assert': {0xd92862: '9090'},
        }
        for suffix, sites in expected.items():
            meta = self.by_marker['lsx4-tlou-0100-'+suffix]
            before = {a+i: b for a, value in sites.items()
                      for i, b in enumerate(bytes.fromhex(value))}
            self.assertEqual(writes(meta), before)

    def test_lod_redirects_only_one_reader_to_readonly_literal(self):
        meta = self.by_marker['lsx4-tlou-0100-foreground-lod-08']
        guard = meta.find('Guards/Instruction')
        address = int(guard.get('Address'), 16)
        old, new = (bytes.fromhex(guard.get(k)) for k in ('Original', 'Patched'))
        self.assertEqual(old[:3], bytes.fromhex('488d05'))
        self.assertEqual(new[:3], old[:3])
        target = lambda b: address + len(b) + struct.unpack('<i', b[3:])[0]
        self.assertEqual(target(old), 0x1905474)
        self.assertEqual(target(new), 0x14243fc)
        literal = meta.findall('Guards/Instruction')[2]
        self.assertEqual(int(literal.get('Address'), 16), target(new))
        self.assertAlmostEqual(struct.unpack('<f', bytes.fromhex(literal.get('Original')))[0], 0.8)
        self.assertEqual(literal.get('Original'), literal.get('Patched'))
        self.assertEqual(set(writes(meta)), set(range(address, address+7)))
        self.assertNotIn(0x1905474, writes(meta))
        self.assertNotIn(0x13666d1, writes(meta))

    def test_lod_threshold_model_preserves_order_and_clamp(self):

        def select(distance, scale, thresholds=(0, 10, 25, 60)):
            selected = 0
            for i, threshold in enumerate(thresholds):
                if (threshold*scale)**2 <= distance**2:
                    selected = i
            return selected
        for distance in range(101):
            self.assertGreaterEqual(select(distance, 0.8), select(distance, 1.0))
            self.assertLessEqual(select(distance, 0.8), 3)
        self.assertEqual(select(2, 0.8), 0)
        self.assertEqual(select(9, 0.8), 1)


if __name__ == '__main__':
    unittest.main()

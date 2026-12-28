"""Full container/semantic checks, not blind variable-length digit insertion."""
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest import mock


class NativeFixtureResolution(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / 'tools/sons_native_fixture_resolution.py'
        spec = importlib.util.spec_from_file_location('native_fixture_test', path)
        self.m = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {'sons_primary_parity_control': types.SimpleNamespace()}):
            spec.loader.exec_module(self.m)
        self.obj = {'version': '0.1', 'globalSaveDataV1ref': {
            'graphics': {'resolutionIndex': 8, 'fullScreenMode': 0, 'other': [1, 2.5, 'keep']}}}
        self.raw = self.container(self.obj)

    def container(self, obj):
        body = json.dumps(obj, separators=(',', ':')).encode('utf-32le')
        return bytes(range(10)) + body[10:]

    def test_only_one_semantic_field_changes_and_every_other_byte_survives(self):
        for index in (10, 11, 12):
            result = self.m.selected_profile(self.raw, index)
            obj = self.m.decode_settings(result)
            self.assertEqual(obj['globalSaveDataV1ref']['graphics'].pop('resolutionIndex'), index)
            obj['globalSaveDataV1ref']['graphics']['resolutionIndex'] = 8
            self.assertEqual(obj, self.obj)
            self.assertEqual(result[:10], self.raw[:10])
            self.assertEqual(len(result), len(self.raw) + 4)

    def test_unknown_header_version_trailer_encoding_and_ambiguous_field_refused(self):
        invalid = [b'bad' + self.raw[3:], self.raw + b'crc!', self.raw[:-1],
                   self.container(dict(self.obj, version='0.2')),
                   self.container(dict(self.obj, unknown=1))]
        for raw in invalid:
            with self.assertRaises((AssertionError, UnicodeError, ValueError)):
                self.m.selected_profile(raw, 11)
        self.obj['globalSaveDataV1ref']['duplicate'] = {'resolutionIndex': 8}
        with self.assertRaises(AssertionError):
            self.m.selected_profile(self.container(self.obj), 11)

    def test_no_unknown_index_or_repeat_over_another_native_profile(self):
        for index in (0, 8, 9, 13, -1):
            with self.assertRaises(AssertionError):
                self.m.selected_profile(self.raw, index)
        with self.assertRaises(AssertionError):
            self.m.selected_profile(self.m.selected_profile(self.raw, 11), 12)


if __name__ == '__main__':
    unittest.main()

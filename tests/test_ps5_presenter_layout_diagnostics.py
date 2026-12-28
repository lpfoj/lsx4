import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from capture_ps5_presenter_counters import parse_layout


class LayoutDiagnostics(unittest.TestCase):
    def fixture(self):
        return '''*** Dumping AST Record Layout
         0 | struct Lsx4::Ps5Desktop::(anonymous namespace)::Presenter
         0 |   std::uint64_t tile_batch_groups
         8 |   std::uint64_t tile_batch_draws
        16 |   std::uint64_t queued_pressure_waits
        24 |   struct Bundle graphics_pipeline_bundle_stats
        24 |     std::uint64_t pipeline_create_calls
        32 |   struct Output queued_output_stats
        32 |     std::uint64_t fallbacks
        40 |   struct std::shared_ptr<Owner> owner
        40 |     Owner * __ptr_
        48 |     std::uint64_t unsafe_inside_control_block
        56 |   VkDevice_T * device
           | [sizeof=64, dsize=64, align=8,
           |  nvsize=64, nvalign=8]
'''

    def test_no_pointer_or_container_internals(self):
        size, fields = parse_layout(self.fixture())
        self.assertEqual(size, 64)
        self.assertEqual(len(fields), 5)
        self.assertEqual(fields['queued_output_stats.fallbacks']['offset'], 32)
        self.assertFalse(any('owner' in name or 'device' in name for name in fields))

    def test_refuses_missing_or_duplicate_presenter(self):
        with self.assertRaises(AssertionError):
            parse_layout(self.fixture().replace('::Presenter', '::Other'))
        with self.assertRaises(AssertionError):
            parse_layout(self.fixture()*2)

    def test_refuses_unaligned_or_out_of_range(self):
        for offset in (33, 64):
            with self.assertRaises(AssertionError):
                parse_layout(self.fixture().replace('        32 |     std::uint64_t fallbacks',
                    f'        {offset} |     std::uint64_t fallbacks'))


if __name__ == '__main__':
    unittest.main()

"""Strict rounding-interval inference, not widened GPU timestamp acceptance."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from analyze_ps5_async_tile_gpu import infer_tick_period


class GpuTickRounding(unittest.TestCase):
    def test_short_and_long_samples_share_the_exact_original_half_ns_rounding(self):
        period=1000/19.2
        rows=[{'first':5_831_453_000_000,'last':5_831_453_000_000+ticks,
               'span-ns':round(ticks*period)} for ticks in (3,7,11,29,137,92763,111903)]
        inferred=infer_tick_period(rows)
        self.assertTrue(all(abs((r['last']-r['first'])*inferred-r['span-ns'])<=.500001 for r in rows))

    def test_inconsistent_clock_units_still_fail_closed(self):
        with self.assertRaises(AssertionError):
            infer_tick_period([{'first':1,'last':1001,'span-ns':52083},
                               {'first':2001,'last':3001,'span-ns':100000}])

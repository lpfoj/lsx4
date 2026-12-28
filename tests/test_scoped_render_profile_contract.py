"""Title-local access to existing CPU/wait observers must not alter rendering."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
VK = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'


class ScopedRenderProfileContract(unittest.TestCase):
    def test_cached_opt_ins_are_ps4_only_and_identified(self):
        cases = (
            ('vk_rasterizer.cpp', 'ExecutorDrawStageProfileEnabled',
             'run-diagnostic-draw-stage-profile'),
            ('vk_scheduler.cpp', 'ExecutorFinishWaitProfileEnabled',
             'run-diagnostic-vk-finish-wait'),
            ('vk_scheduler.cpp', 'ExecutorSubmitReasonsEnabled',
             'run-diagnostic-submit-reasons'),
        )
        presets = (ROOT / 'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text()
        for filename, function, marker in cases:
            with self.subTest(marker=marker):
                gate = (VK / filename).read_text().split('bool ' + function + '()', 1)[1]
                gate = gate.split('\n}\n', 1)[0]
                self.assertEqual(gate.count('#if !defined(LSX4_PS5_DESKTOP_PATH)'), 2)
                self.assertLess(gate.index('g_game_serial.empty()'),
                                gate.index('static const bool enabled'))
                self.assertIn('Common::TitleScopedOptimizationMarkerEnabled("' + marker + '")', gate)
                self.assertIn('::access(', gate)
                self.assertIn('return enabled;', gate)
                self.assertNotIn('CUSA', gate)
                self.assertNotIn('getenv', gate)
                self.assertNotIn('cmdbuf.', gate)
                self.assertNotIn('"' + marker + '"', presets)


if __name__ == '__main__':
    unittest.main()

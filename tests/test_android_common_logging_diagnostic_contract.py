"""Source contracts for opt-in Android common-log bootstrap, not gameplay proof."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CommonLoggingDiagnostic(unittest.TestCase):
    def test_explicit_title_and_ps4_only(self):
        source = (ROOT / 'funnel-arm/src/core/libraries/libs.cpp').read_text()
        body = source.split('void InitHLELibs(', 1)[1].split('#endif', 1)[0]
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)', body)
        self.assertIn('Common::ElfInfo::Instance().GameSerial()', body)
        self.assertIn('TitleScopedOptimizationMarkerEnabled(diagnostic_title,', body)
        self.assertIn('"run-diagnostic-common-log"', body)
        self.assertIn('!Common::Log::IsActive()', body)
        self.assertLess(body.index('TitleScopedOptimizationMarkerEnabled'),
                        body.index('Config::setLoggingEnabled'))

    def test_no_global_default_or_console_spam(self):
        source = (ROOT / 'funnel-arm/src/core/libraries/libs.cpp').read_text()
        body = source.split('void InitHLELibs(', 1)[1].split('#endif', 1)[0]
        self.assertIn('Config::setLogType("async", true)', body)
        self.assertIn('Common::Log::SetColorConsoleBackendEnabled(false)', body)
        self.assertIn('"*:Warning ', body)
        self.assertIn('diagnostic-{}-{}-{}.log', body)
        self.assertIn('steady_clock::now()', body)
        preset = (ROOT / 'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text()
        self.assertNotIn('run-diagnostic-common-log', preset)

    def test_predicate_observation_is_bounded_not_evaluation(self):
        source = (ROOT / 'funnel-arm/src/video_core/amdgpu/liverpool.cpp').read_text()
        body = source.split('const auto trace_pm4_diff_draw =', 1)[1].split(
            'Pm4DiffTrace::ProbeRequestedResourceWriteWatch', 1)[0]
        self.assertIn('"run-diagnostic-pm4-predicate"', body)
        self.assertIn('seen_programs.size() < 256', body)
        self.assertIn('samples < 2', body)
        self.assertIn('draw_header->raw & 1u', body)
        self.assertNotIn('rasterizer->', body)
        self.assertNotIn('return;', body)
        self.assertNotIn('co_yield', body)
        self.assertIn('diagnostic_count < 32', source)


if __name__ == '__main__':
    unittest.main()

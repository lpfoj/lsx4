"""A bounded content capture must be selectable without a global opt-in."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ScopedContentConfig(unittest.TestCase):
    def test_title_path_uses_existing_validator_and_ps4_guard(self):
        source = (ROOT / 'src/executor/native_runtime_api.cpp').read_text(encoding='utf-8')
        block = source.split('auto gpu_content_probe_sentinel =', 1)[1]
        block = block.split('if (std::filesystem::exists(gpu_content_probe_sentinel))', 1)[0]
        self.assertIn('#if !defined(LSX4_PS5_DESKTOP_PATH)', block)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', block)
        self.assertIn('g_guest_cpu_backend_launch_title_id, "run-gpu-content-probe"', block)
        self.assertIn('/ "title-markers" /', block)
        self.assertNotIn('CUSA', block)
        self.assertNotIn('setenv', block)

    def test_scoped_source_reuses_existing_bounded_parser(self):
        source = (ROOT / 'src/executor/native_runtime_api.cpp').read_text(encoding='utf-8')
        block = source.split('auto gpu_content_probe_sentinel =', 1)[1]
        block = block.split('const auto bisect_skip_tess_sentinel', 1)[0]
        for contract in ('MaxProbeConfigBytes = 4096',
                         'std::ifstream config_stream(gpu_content_probe_sentinel)',
                         '"EXECUTOR_GPU_CONTENT_PROBE_BUDGET", 1, 32',
                         '"EXECUTOR_GPU_CONTENT_PROBE_MAX_BYTES", 4096',
                         '"value_out_of_range"'):
            self.assertIn(contract, block)
        presets = (ROOT / 'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text()
        self.assertNotIn('"run-gpu-content-probe"', presets)


if __name__ == '__main__':
    unittest.main()

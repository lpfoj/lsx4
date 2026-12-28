"""Keep architectural RDTSC separate from the raw process-counter domain."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIME = (ROOT/'funnel-arm/src/core/libraries/kernel/time.cpp').read_text()
STUBS = (ROOT/'funnel-arm/src/core/aerolib/stubs.cpp').read_text()

class ArchitecturalTscContract(unittest.TestCase):
    def test_opt_in_is_title_scoped_and_ps5_excluded(self):
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(\n        "run-enable-fex-architectural-tsc")', TIME)
        gate = TIME.split('bool ArchitecturalTscEnabled()', 1)[1].split('bool RefreshGuestTimePage()', 1)[0]
        self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)', gate)
        self.assertIn('std::memory_order_relaxed', gate)
        for fn in ('sceKernelGetTscFrequency()', 'sceKernelReadTsc()'):
            body = TIME.split('u64 PS4_SYSV_ABI '+fn, 1)[1].split('\nu64 ', 1)[0]
            self.assertIn('executor_lsx4_android_fex_signal_api_active()', body)

    def test_process_counter_pair_unchanged(self):
        body = TIME.split('u64 PS4_SYSV_ABI sceKernelGetProcessTimeCounter()', 1)[1].split('u64 PS4_SYSV_ABI sceKernelReadTsc()', 1)[0]
        self.assertNotIn('ComputeFexTscShift', body)
        self.assertNotIn('ArchitecturalTscEnabled', body)
        self.assertIn('clock->GetUptime() - initial_ptc', body)
        self.assertIn('return clock->GetTscFrequency();', body)

    def test_inline_frequency_imports_are_separate(self):
        classify = STUBS.split('static GuestInlineTimeKind ClassifyGuestInlineTime', 1)[1].split('static bool GuestInlineTimeEnabled', 1)[0]
        self.assertIn('return GuestInlineTimeKind::ProcessCounterFrequency;', classify)
        self.assertIn('architectural_tsc ? tsc_frequency << tsc_shift : tsc_frequency', STUBS)
        emit = STUBS.split('static void EmitGuestInlineTimePrefix', 1)[1]
        read = emit.split('case GuestInlineTimeKind::ReadTsc:', 1)[1].split('break;', 1)[0]
        self.assertIn('emit_architectural_tsc();', read)
        self.assertIn('emit_raw_tsc();', read)
        self.assertIn('emit_ready_check();', read)

    def test_watchdog_domain_arithmetic(self):
        for host_hz in (19_200_000, 24_000_000, 1_000_000_000):
            hz, shift = host_hz, 0
            while hz < 1_000_000_000:
                hz <<= 1
                shift += 1
            self.assertEqual(((host_hz * 10) << shift) // hz, 10)

            self.assertEqual((host_hz * 10) // host_hz, 10)
        self.assertEqual(10 / (1 << 6), 0.15625)

if __name__ == '__main__':
    unittest.main()

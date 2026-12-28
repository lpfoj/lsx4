import dataclasses
import unittest
from collections import defaultdict
from tools import analyze_gpu_timeline as timeline


class CalibrationCausalityTests(unittest.TestCase):
    def source(self):
        return timeline.parse_timeline_text(timeline._synthetic_calibrated_timeline())

    def test_valid_mapping_retains_attribution(self):
        result = timeline.analyze(self.source())
        self.assertIsNotNone(result.inter_batch_classification)
        self.assertIsNone(result.inter_batch_classification_unavailable_reason)

    def test_shifted_mapping_blocks_attribution_not_relative_durations(self):
        parsed = self.source()
        baseline = timeline.analyze(parsed)
        parsed.calibrations = [dataclasses.replace(
            c, cpu_before_ns=c.cpu_before_ns-100, cpu_after_ns=c.cpu_after_ns-100)
            for c in parsed.calibrations]
        result = timeline.analyze(parsed)
        self.assertIsNone(result.inter_batch_classification)
        self.assertIn('precedes CPU submit', result.inter_batch_classification_unavailable_reason)
        self.assertEqual(result.complete_frames, baseline.complete_frames)

    def test_uncertainty_is_respected(self):
        parsed = self.source()
        parsed.calibrations = [dataclasses.replace(
            c, cpu_before_ns=c.cpu_before_ns-10, cpu_after_ns=c.cpu_after_ns-10,
            max_deviation_ns=20) for c in parsed.calibrations]
        self.assertIsNotNone(timeline.analyze(parsed).inter_batch_classification)

    def test_gpu_before_submit_return_is_allowed(self):
        parsed = self.source()
        parsed.queues = [dataclasses.replace(q, cpu_end_ns=q.cpu_end_ns+10)
                         for q in parsed.queues]
        intervals, bits, period = timeline._unwrap_samples(parsed.samples, defaultdict(set))
        self.assertIsNone(timeline._calibration_submission_causality_error(
            intervals, parsed.queues, parsed.calibrations, bits, period))


if __name__ == '__main__':
    unittest.main()

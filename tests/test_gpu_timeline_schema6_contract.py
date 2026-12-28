import unittest

from tools import analyze_gpu_timeline as timeline


class Schema6Tests(unittest.TestCase):
    def source(self):
        source = timeline._synthetic_calibrated_timeline()
        queue = next(line for line in source.splitlines() if line.startswith('Q '))
        return source.replace('schema=5', 'schema=6 queueTail=1', 1) + queue.replace('Q ', 'QT ', 1) + '\n'

    def test_duplicate_tail_is_not_counted_twice(self):
        baseline = timeline.parse_timeline_text(timeline._synthetic_calibrated_timeline())
        parsed = timeline.parse_timeline_text(self.source())
        self.assertEqual(parsed.queues, baseline.queues)
        self.assertEqual(len(timeline.analyze(parsed, trim_epochs=3).complete_frames), 6)

    def test_conflicting_tail_rejected(self):
        source = self.source().splitlines()
        source[-1] = source[-1].replace('result=0', 'result=-4')
        with self.assertRaisesRegex(timeline.TimelineError, 'Q/QT mismatch'):
            timeline.parse_timeline_text('\n'.join(source))

    def test_truncated_tail_rejected(self):
        with self.assertRaisesRegex(timeline.TimelineError, 'queueTail=2, parsed 1'):
            timeline.parse_timeline_text(self.source().replace('queueTail=1', 'queueTail=2'))

    def test_older_schema_rejects_tail(self):
        with self.assertRaisesRegex(timeline.TimelineError, 'QT records require'):
            timeline.parse_timeline_text(self.source().replace('schema=6', 'schema=5'))

    def test_unique_tail_retained(self):
        source = self.source().splitlines()
        source[-1] = source[-1].replace('sequence=1 ', 'sequence=999 ')
        parsed = timeline.parse_timeline_text('\n'.join(source))
        self.assertEqual(parsed.queues[-1].sequence, 999)


if __name__ == '__main__':
    unittest.main()

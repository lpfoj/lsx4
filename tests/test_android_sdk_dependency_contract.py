"""Actual resolved versions, not just direct Gradle declarations, govern Play warnings."""
import copy
from pathlib import Path
import unittest
from tools.check_android_sdk_dependencies import MINIMUM, verify

ROOT = Path(__file__).resolve().parents[1]


def graph_report(activity='1.10.1', fragment='1.8.9'):
    components = [dict(group=key.split(':')[0], module=key.split(':')[1], version=value)
                  for key, value in zip(MINIMUM, (activity, fragment))]
    return dict(schema='lsx4.android-sdk-dependencies.v1', graphs=[
        dict(configuration=name, components=copy.deepcopy(components))
        for name in ('debugRuntimeClasspath', 'releaseRuntimeClasspath')])


class PlaySdkDependencies(unittest.TestCase):
    def test_actual_notified_versions_fail_in_either_runtime_graph(self):
        for coordinate, old in (('androidx.activity:activity', '1.0.0'),
                                ('androidx.fragment:fragment', '1.1.0')):
            for index in (0, 1):
                with self.subTest(coordinate=coordinate, graph=index):
                    report = graph_report()
                    entry = next(c for c in report['graphs'][index]['components']
                                 if c['group'] + ':' + c['module'] == coordinate)
                    entry['version'] = old
                    with self.assertRaisesRegex(ValueError, 'is obsolete'):
                        verify(report)

    def test_baselines_and_newer_stable_versions_pass_numeric_comparison(self):
        self.assertEqual(verify(graph_report())['releaseRuntimeClasspath'], MINIMUM)
        self.assertEqual(verify(graph_report('1.13.0', '1.9.1'))[
            'debugRuntimeClasspath']['androidx.activity:activity'], '1.13.0')
        with self.assertRaisesRegex(ValueError, 'is obsolete'):
            verify(graph_report('1.9.3'))
        with self.assertRaisesRegex(ValueError, 'explicit stable'):
            verify(graph_report('1.14.0-alpha03'))

    def test_missing_duplicate_or_unresolved_graph_is_not_acceptance(self):
        for report in ({}, graph_report()):
            if report:
                report['graphs'][1]['configuration'] = 'debugRuntimeClasspath'
            with self.assertRaises(ValueError):
                verify(report)
        report = graph_report()
        report['graphs'][1]['components'] = []
        with self.assertRaisesRegex(ValueError, 'empty'):
            verify(report)

    def test_removed_sdk_is_allowed_but_parallel_old_copy_is_not(self):
        report = graph_report()
        report['graphs'][1]['components'] = [dict(group='example', module='app', version='1')]
        self.assertEqual(verify(report)['releaseRuntimeClasspath'], {})
        report = graph_report()
        report['graphs'][1]['components'].append(
            dict(group='androidx.activity', module='activity', version='1.0.0'))
        with self.assertRaisesRegex(ValueError, 'is obsolete'):
            verify(report)

    def test_build_constrains_transitives_and_checks_both_real_graphs(self):
        build = (ROOT / 'android-app/app/build.gradle').read_text(encoding='utf-8')
        constraints = build.split('    constraints {', 1)[1].split('    testImplementation', 1)[0]
        for coordinate, minimum in MINIMUM.items():
            self.assertIn(f'implementation("{coordinate}:{minimum}")', constraints)
        self.assertIn('configuration.incoming.resolutionResult.allComponents', build)
        self.assertIn('["debugRuntimeClasspath", "releaseRuntimeClasspath"]', build)
        self.assertIn('dependsOn(verifyBundledDriverAssets, verifyPlaySdkDependencies)', build)
        self.assertIn('check_android_sdk_dependencies.py', build)
        self.assertIn('minSdk 26', build)
        self.assertIn('targetSdk 36', build)


if __name__ == '__main__':
    unittest.main()

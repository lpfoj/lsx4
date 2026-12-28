"""Real guarded combat window of LSX4's independently implemented PS5 path.

The existing physical measurement harness runs byte-for-byte unchanged. Run
only after personally reviewing live gameplay and actual1920x1080 registration.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import sons_primary_parity_control as p


def require_complete_input_watch(owner):
    """Do not silently benchmark a deferred, unopened part of the combination.

    The paired control intentionally measures that state and owns opening it.
    This guard never changes a selector or claims that protection is effective.
    """
    deferred = owner.get('deferredWatchTrial', {})
    if deferred.get('status') == 'active':
        assert owner.get('beginWatchTrial', {}).get('status') == 'active', (
            'Deferred input watch has not been opened. Use the reviewed-fight '
            'paired watch control before a complete-combination benchmark.')


def main(label, profile=False, arena=False):
    assert label.isalnum()
    owner, maps = p.owned()
    require_complete_input_watch(owner)
    focus = p.D.text('shell', 'dumpsys', 'window')
    assert any('mCurrentFocus=' in line and 'app.lsx4.android.GameActivity' in line
               for line in focus.splitlines())
    output_root=Path(r'D:/LProj/PetProj/artifacts/ps5-live-profiles-20261031')
    output_root.mkdir(parents=True,exist_ok=True)
    target = output_root / ('combat-' + label)
    target.mkdir(exist_ok=False)
    script = Path(r'D:\LProj\PetProj\tlou-gold-vivo-20261006\measure_tlou_window.py')
    provenance = dict(owner=owner, harness=str(script),
                      harnessSha256=hashlib.sha256(script.read_bytes()).hexdigest(),
                      harnessChanges=[], gameplayProven=False,
                      guard=dict(button='L1', x=185, y=205, milliseconds=45000))
    (target / 'maps-before.txt').write_text(maps, encoding='utf-8')
    guard = subprocess.Popen([*p.D.base, 'shell', 'input', 'swipe',
                              '185', '205', '185', '205', '45000'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    started = time.monotonic()
    try:
        (target / 'before.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        with (target / 'measurement.txt').open('xb') as output:
            result = subprocess.run([sys.executable, str(script), '--out', str(target / 'window'),
                                     '--seconds', '20', '--target', '10AG263F1B001HM'],
                                    stdout=output, stderr=subprocess.STDOUT, timeout=90)
        (target / 'after.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        current, _ = p.owned()
        assert (current['pid'], current['start']) == (owner['pid'], owner['start'])
        (target / 'native-logcat.txt').write_bytes(p.D.call(
            'logcat', '-d', '--pid', str(owner['pid']), '-T', owner['logStart']).stdout)
        result.check_returncode()
        metrics_path = target / 'window' / 'frame-metrics.json'
        assert metrics_path.is_file(), (
            'The original frame parser did not accept a game window. '
            'Do not profile a frozen/loading window as a combat result.')
        metrics = json.loads(metrics_path.read_text(encoding='utf-8'))
        layer = metrics['layer']
        assert layer['kind'] == 'game-blast-surfaceview' and layer['totalFrames'] > 0
        provenance['measured'] = True
        print('Own combat window captured; full visual/extent/clock review required:', target, flush=True)
        if arena:
            import capture_ps5_presenter_counters as counters
            tag = Path(owner['nativeUpdate']['source']).name.split('-')[2].upper()
            counters.LAYOUT = counters.LAYOUT.with_name('presenter-layout-' + tag)
            selection = {'program_uploads.stats.' + n for n in
                         ('uploads', 'bytes', 'allocations', 'rewinds', 'refusals')}
            selection.add('graphics_pipeline_bundle_stats.selected_draws')
            before = counters.read(label + 'ArenaStart', selection, True)
            time.sleep(5)
            after = counters.read(label + 'ArenaEnd', selection, True)
            delta = {k: after['values'][k] - before['values'][k] for k in selection}
            assert all(value >= 0 for value in delta.values())
            provenance['separatePostFpsArena'] = dict(
                deltas=delta, start=before, end=after,
                note='Non-atomic inline field snapshots after FPS. No exact per-frame ratios or refusal-cause attribution.')
            print('Separate post-FPS arena diagnostic:', delta, flush=True)
        if profile:


            with (target / 'cpu-profile-output.txt').open('xb') as output:
                sampled = subprocess.run([sys.executable, str(Path(__file__).with_name(
                    'profile_own_ps5_control.py')), label], stdout=output,
                    stderr=subprocess.STDOUT, timeout=65)
            provenance['separatePostFpsCpuProfileExit'] = sampled.returncode
            print('Separate post-FPS CPU recorder exit:', sampled.returncode, flush=True)
    finally:
        try:
            guard.wait(timeout=max(1, 60 - (time.monotonic() - started)))
            provenance['guardReleased'] = guard.returncode == 0
        finally:
            try:
                p.close()
            finally:
                p.restore()
                provenance['closedAndRestored']=p.state()['status']=='restored'
                (target / 'provenance.json').write_text(json.dumps(provenance, indent=2), encoding='utf-8')


if __name__ == '__main__':
    assert sys.argv[2:] in ([], ['--profile'], ['--arena'])
    main(sys.argv[1], sys.argv[2:] == ['--profile'], sys.argv[2:] == ['--arena'])

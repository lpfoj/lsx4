"""Within one reviewed live fight, open only deferred FIRST page protection.

Same original unmodified SF/clock harness before and after; no FPS extrapolation.
The whole bounded input guard ends before exact game close and settings restore.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import sons_primary_parity_control as p


def main(label):
    assert label.isalnum()
    owner, maps = p.owned()
    assert owner['deferredWatchTrial']['status'] == 'active'
    assert owner['beginWatchTrial']['status'] == 'parked'
    assert owner['patternTrial']['status'] == 'parked'
    assert not owner['patternTrial']['enabled']
    root = p.ROOT / ('combat-' + label)
    root.mkdir(exist_ok=False)
    script = Path(r'D:\LProj\PetProj\tlou-gold-vivo-20261006\measure_tlou_window.py')
    receipt = dict(owner=owner, harness=str(script), harnessChanges=[],
                   harnessSha256=hashlib.sha256(script.read_bytes()).hexdigest(),
                   sceneComparisonVerified=False, guardMilliseconds=90000)
    (root / 'maps-before.txt').write_text(maps, encoding='utf-8')
    guard = subprocess.Popen([*p.D.base, 'shell', 'input', 'swipe',
                              '185', '205', '185', '205', '90000'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    started = time.monotonic()
    try:
        for phase in ('beforegate', 'aftergate'):
            if phase == 'aftergate':
                p.begin_input_watch()
                time.sleep(3)
            current, _ = p.owned()
            assert (current['pid'], current['start']) == (owner['pid'], owner['start'])
            (root / (phase + '-before.png')).write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
            with (root / (phase + '-measurement.txt')).open('xb') as output:
                subprocess.run([sys.executable, str(script), '--out', str(root / phase),
                                '--seconds', '20', '--target', '10AG263F1B001HM'],
                               stdout=output, stderr=subprocess.STDOUT, timeout=90).check_returncode()
            (root / (phase + '-after.png')).write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
            receipt[phase] = 'captured-unreviewed'
            print(phase, 'captured; review full scenes and measured clocks', flush=True)
        (root / 'native-logcat.txt').write_bytes(p.D.call(
            'logcat', '-d', '--pid', str(owner['pid']), '-T', owner['logStart']).stdout)
        with (root / 'cpu-profile-output.txt').open('xb') as output:
            result = subprocess.run([sys.executable, str(Path(__file__).with_name(
                'profile_own_ps5_control.py')), label], stdout=output,
                stderr=subprocess.STDOUT, timeout=65)
        receipt['separatePostFpsCpuProfileExit'] = result.returncode
        print('Separate post-FPS CPU sample exit:', result.returncode, flush=True)
    finally:
        guard.wait(timeout=max(1, 105 - (time.monotonic() - started)))
        receipt['guardReleased'] = guard.returncode == 0
        (root / 'provenance.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        p.close()
        p.restore()


if __name__ == '__main__':
    main(sys.argv[1])

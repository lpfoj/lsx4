"""One already-reviewed combat, coordinated counters and heap, no FPS verdict."""
import json
from pathlib import Path
import subprocess
import sys
import time
import capture_own_ps5_heap as heap
import capture_ps5_presenter_counters as counters
import sons_primary_parity_control as p


def main(label):
    assert label.isalnum()
    owner, _ = p.owned()
    root = counters.ROOT / ('resources-'+label)
    root.mkdir(exist_ok=False)
    receipt = dict(owner=owner, notFpsAcceptance=True, guardMilliseconds=75000,
                   noRuntimeOrSettingsChange=True, asynchronousCounters=True)
    guard = subprocess.Popen([*p.D.base, 'shell', 'input', 'swipe', '185', '205',
        '185', '205', '75000'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW)
    start = time.monotonic()
    try:
        p.begin_input_watch()
        time.sleep(3)
        (root/'before.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        first = counters.read(label+'Before')
        time.sleep(8)
        last = counters.read(label+'After')
        assert (first['pid'], first['start']) == (last['pid'], last['start'])
        deltas = {name: last['values'][name]-value for name, value in first['values'].items()}
        (root/'counter-deltas.json').write_text(json.dumps(dict(
            windowSeconds=last['hostMonotonicStart']-first['hostMonotonicStart'],
            approximateReadSeconds=[first['readDurationSeconds'],last['readDurationSeconds']],
            deltas=deltas, before=first['values'], after=last['values']), indent=2))
        heap.capture(label)
        (root/'after.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        (root/'logcat.txt').write_bytes(p.D.call('logcat', '-d', '--pid', str(owner['pid']), '-T', owner['logStart']).stdout)
        receipt['completed'] = True
    finally:
        guard.wait(timeout=max(1, 85-(time.monotonic()-start)))
        receipt['guardReleased'] = guard.returncode == 0
        (root/'receipt.json').write_text(json.dumps(receipt, indent=2))
        p.close()
        p.restore()


if __name__ == '__main__':
    main(sys.argv[1])

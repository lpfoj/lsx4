"""Bounded already-reviewed own fight, diagnostic-only; always close/restore."""
from pathlib import Path
import json
import subprocess
import sys
import time
import sons_primary_parity_control as p


def main(label):
    assert label.isalnum()
    owner, _ = p.owned()
    target = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030') / ('shader-audit-' + label)
    target.mkdir(exist_ok=False)
    record = dict(owner=owner, notFpsAcceptance=True, guardMilliseconds=90000)
    guard = subprocess.Popen([*p.D.base, 'shell', 'input', 'swipe', '185', '205', '185', '205', '90000'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    start = time.monotonic()
    with (target / 'audit-logcat.txt').open('xb') as log:
        logger = subprocess.Popen([*p.D.base, 'logcat', '--pid', str(owner['pid']), '-T', owner['logStart'],
            '-s', 'LSX4-PS5-AUDIT:I'], stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            p.begin_input_watch()
            time.sleep(6)
            p.snapshot(label + 'AuditOpen')
            print('Audit opened during reviewed fight, recording bounded exact comparisons', flush=True)
            p.begin_stage_accounting()
            time.sleep(11)
            subprocess.run([sys.executable, str(Path(__file__).with_name('inspect_own_ps5_stages.py')),
                label], check=True, timeout=60)
            p.snapshot(label + 'AuditComplete')
            record['completed'] = True
            print('Audit and8s stage counters captured, releasing guard then restoring', flush=True)
        finally:
            logger.terminate()
            logger.wait(timeout=10)
            guard.wait(timeout=max(1, 100 - (time.monotonic() - start)))
            (target / 'receipt.json').write_text(json.dumps(record, indent=2), encoding='utf-8')
            p.close()
            p.restore()


if __name__ == '__main__':
    main(sys.argv[1])

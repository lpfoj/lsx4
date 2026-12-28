"""Bounded timing-only combat diagnostic, existing native instrumentation."""
import json
from pathlib import Path
import subprocess
import sys
import time
import sons_primary_parity_control as p


def main(label):
    assert label.isalnum()
    owner, _ = p.owned()
    assert owner['stageAccountingTrial']['status'] == 'parked'
    assert owner['beginWatchTrial']['status'] == 'parked'
    assert any('mCurrentFocus=' in line and 'app.lsx4.android.GameActivity' in line
               for line in p.D.text('shell', 'dumpsys', 'window').splitlines())
    record = p.ROOT/('stage-capture-'+label+'.json')
    assert not record.exists()
    guard = subprocess.Popen([*p.D.base, 'shell', 'input', 'swipe',
                              '185', '205', '185', '205', '45000'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    receipt = dict(owner=owner, timingOnly=True, fpsMeasured=False, sceneVerified=False)
    started = time.monotonic()
    try:
        p.begin_input_watch()
        time.sleep(3)
        p.snapshot(label+'BeforeStages')
        p.begin_stage_accounting()


        time.sleep(12)
        subprocess.run([sys.executable, str(Path(__file__).with_name('inspect_own_ps5_stages.py')), label],
                       check=True, timeout=60)
        p.snapshot(label+'AfterStages')
        receipt['captured'] = True
    finally:
        guard.wait(timeout=max(1, 65-(time.monotonic()-started)))
        receipt['guardReleased'] = guard.returncode == 0
        record.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        p.close()
        p.restore()


if __name__ == '__main__':
    main(sys.argv[1])

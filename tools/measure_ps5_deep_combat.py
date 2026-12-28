"""One reviewed fight: existing FPS harness, then separate deep diagnostics."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import capture_ps5_deep_parity as deep


def main(mode, label, with_heap=False, frequency=99, recyclers=False, stages=False):
    assert mode in ('own', 'reference') and label.isalnum()
    assert not with_heap or mode == 'own'
    assert not recyclers or mode == 'own'
    assert not stages or mode == 'own'
    authority = deep.own if mode == 'own' else deep.reference
    owner, _ = authority.owned()
    root = deep.reference.ROOT / ('combat-' + mode + '-' + label)
    root.mkdir(exist_ok=False)
    original = Path(r'D:\LProj\PetProj\tlou-gold-vivo-20261006\measure_tlou_window.py')
    source = original.read_text(encoding='utf-8')
    if mode == 'own':
        script = original
        changes = []
    else:
        assert source.count("PACKAGE+':game'") == 2
        adapted = source.replace("PACKAGE+':game'", "PACKAGE+':ps5reference'")
        output = "'--output', str(a.out/'frame-metrics.json')"
        assert adapted.count(output) == 1
        adapted = adapted.replace(output, "'--activity', 'ps5reference', " + output)
        adapted = 'import sys\nsys.path.insert(0, ' + repr(str(original.parent)) + ')\n' + adapted
        script = root / 'controlled-harness.py'
        script.write_text(adapted, encoding='utf-8')
        changes = ['Only exact reference process/component selection and original import directory']
    guard_ms = 180000 if stages else (150000 if with_heap or recyclers else 110000)
    receipt = dict(owner=owner, sourceSha256=hashlib.sha256(source.encode()).hexdigest(),
                   harnessChanges=changes, guardMilliseconds=guard_ms, sceneVerified=False,
                   separateHeapDiagnostic=with_heap,
                   separateRecyclerDiagnostic=recyclers,
                   separateBoundedStageDiagnostic=stages,
                   deepDiagnosticsSeparateFromFps=True)
    x, y = (185, 205) if mode == 'own' else (190, 230)
    guard = subprocess.Popen([*authority.D.base, 'shell', 'input', 'swipe',
        str(x), str(y), str(x), str(y), str(guard_ms)], stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    started = time.monotonic()
    try:
        if mode == 'own':
            authority.begin_input_watch()
            time.sleep(3)
        (root / 'before.png').write_bytes(authority.D.call('exec-out', 'screencap', '-p').stdout)
        with (root / 'measurement.txt').open('xb') as output:
            subprocess.run([sys.executable, str(script), '--out', str(root / 'window'),
                '--seconds', '20', '--target', '10AG263F1B001HM'], stdout=output,
                stderr=subprocess.STDOUT, timeout=90).check_returncode()
        (root / 'after.png').write_bytes(authority.D.call('exec-out', 'screencap', '-p').stdout)
        print('Uninstrumented FPS captured; separately profiling the same owned fight', flush=True)
        deep.capture(mode, label, frequency)
        if with_heap:
            import capture_own_ps5_heap
            capture_own_ps5_heap.capture(label)
        if recyclers:
            import capture_ps5_presenter_counters as counters
            tag=Path(owner['nativeUpdate']['source']).name.split('-')[2].upper()
            assert tag in ('R86','R87','R88','R89','R90','R91','R92','R93','R94'), 'Compile a frozen exact layout before any new candidate'
            counters.LAYOUT=counters.LAYOUT.with_name('presenter-layout-'+tag)
            counters.read(label+'PoolsBefore')
            time.sleep(8)
            counters.read(label+'PoolsAfter')
        if stages:



            assert authority.state()['stageAccountingTrial']['status'] == 'parked'
            authority.begin_stage_accounting()
            time.sleep(12)
            subprocess.run([sys.executable, str(Path(__file__).with_name('inspect_own_ps5_stages.py')),
                label], check=True, timeout=60)
        receipt['completed'] = True
    finally:
        guard.wait(timeout=max(1, guard_ms/1000 + 10 - (time.monotonic() - started)))
        receipt['guardReleased'] = guard.returncode == 0
        (root / 'receipt.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        authority.close()
        authority.restore()


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('own','reference'))
    parser.add_argument('label')
    parser.add_argument('--heap',action='store_true')
    parser.add_argument('--frequency',type=int,choices=(99,999),default=99)
    parser.add_argument('--recyclers',action='store_true')
    parser.add_argument('--stages',action='store_true')
    args=parser.parse_args()
    main(args.mode,args.label,args.heap,args.frequency,args.recyclers,args.stages)

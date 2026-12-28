"""Recover only the completed R99 evidence receipt after disk exhaustion.

Preserves the original empty failed receipt; no gameplay/FPS acceptance claim.
"""
import hashlib
import json
from pathlib import Path
import sons_primary_parity_control as p

ROOT = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/wait-exit-R99WaitCause')


def main():
    assert ROOT.resolve(strict=True) == ROOT and not ROOT.is_symlink()
    owner = p.state()
    p.idle()
    assert owner['status'] == 'restored' and owner['pid'] == 37075 and owner['start'] == '27870044'
    assert owner['primaryCore'] == 'd20793a45fe19b45b45d884a6403f7eb3c718592bdfc0dc551a05a4c42e67570'
    original = ROOT/'receipt.json'
    parked = ROOT/'receipt-write-failed-empty.json'
    assert original.is_file() and original.stat().st_size == 0 and not parked.exists()
    assert 'Trace written into the output file' in (ROOT/'trace-record.txt').read_text()
    names = p.D.app('ls', '-1', 'files/lsx4-home').stdout.decode().splitlines()
    names = [n for n in names if n.startswith('diag-ps5-wait-exit-37075-') and n.endswith('.txt')]
    assert len(names) == 1
    remote = 'files/lsx4-home/' + names[0]
    report = (ROOT/'wait-observations.txt').read_bytes()
    digest = hashlib.sha256(report).hexdigest()
    assert report and report.endswith(b'\n') and len(report) < 2*1024*1024
    assert p.D.digest(remote) == digest
    threads = (ROOT/'threads.txt').read_text().splitlines()[1:]
    assert threads and all(row.split()[0] == '37075' for row in threads)
    with (ROOT/'schedule.perfetto-trace').open('rb') as stream:
        trace_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
    owner = dict(owner)
    owner['recoveredFromRestoredControllerState'] = True
    receipt = dict(owner=owner, notFpsAcceptance=True, observerOnly=True, waitSemanticsChanged=False,
        traceExit=0, traceSha256=trace_sha,
        privateWaitReport=dict(path=remote, bytes=len(report), sha256=digest),
        captureCompletedEvidenceRecovered=True, originalCaptureReceiptLost=True,
        guardReleased=True, exactOwnedProcessClosedAndOriginalStateRestored=True,
        recovery='Original receipt was empty after ENOSPC. Guard ended. Exact controller recovery closed/restored; raw trace/report/full PNGs retained and report rehashed against phone. No inferred FPS or wait result.',
        recoverySourceSha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    original.rename(parked)
    with original.open('x') as stream:
        json.dump(receipt, stream, indent=2)
    print(json.dumps(dict(path=str(original), reportBytes=len(report), traceSha256=trace_sha)), flush=True)


if __name__ == '__main__':
    main()

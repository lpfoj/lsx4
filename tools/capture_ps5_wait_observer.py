"""Bounded private wait-exit observer and ordinary system trace, never FPS acceptance."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import sons_primary_parity_control as p
from capture_ps5_deep_parity import CONFIG


def main(label):
    assert label.isalnum()
    owner, _ = p.owned()
    assert Path(owner['nativeUpdate']['source']).name in ('lsx4-sons-r98-20261028', 'lsx4-sons-r99-20261028')
    assert not owner['hleInflightAuditTrial']['enabled'] and not owner['hleCountsAuditTrial']['enabled']
    out = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030') / ('wait-exit-' + label)
    out.mkdir(exist_ok=False)
    receipt = dict(owner=owner, notFpsAcceptance=True, observerOnly=True,
        sourceSha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), waitSemanticsChanged=False)
    guard = subprocess.Popen([*p.D.base, 'shell', 'input', 'swipe', '185', '205', '185', '205', '50000'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        (out/'before.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        (out/'threads.txt').write_bytes(p.D.call('shell', 'ps', '-T', '-p', str(owner['pid']), '-o', 'PID,TID,COMM').stdout)
        p.begin_input_watch()
        time.sleep(3)
        p.begin_stage_accounting()
        remote = '/data/misc/perfetto-traces/lsx4-wait-exit-' + str(owner['pid']) + '-' + label + '.trace'
        assert p.D.call('shell', 'test', '-e', remote, check=False).returncode == 1
        (out/'config.pbtxt').write_bytes(CONFIG)
        result = subprocess.run([*p.D.base, 'shell', 'perfetto', '--txt', '-c', '-', '-o', remote],
                                input=CONFIG, capture_output=True, timeout=35)
        (out/'trace-record.txt').write_bytes(result.stdout + result.stderr)
        receipt['traceExit'] = result.returncode
        current, _ = p.owned()
        assert (current['pid'], current['start']) == (owner['pid'], owner['start'])
        if not result.returncode:
            p.D.call('pull', remote, str(out/'schedule.perfetto-trace'))
            with (out/'schedule.perfetto-trace').open('rb') as stream:
                receipt['traceSha256'] = hashlib.file_digest(stream, 'sha256').hexdigest()
        (out/'native-logcat.txt').write_bytes(p.D.call('logcat', '-d', '--pid', str(owner['pid']), '-T', owner['logStart']).stdout)
        if Path(owner['nativeUpdate']['source']).name == 'lsx4-sons-r99-20261028':
            prefix = 'diag-ps5-wait-exit-' + str(owner['pid']) + '-'
            names = p.D.app('ls', '-1', 'files/lsx4-home').stdout.decode().splitlines()
            names = [name for name in names if name.startswith(prefix)]
            assert len(names) == 1 and names[0].endswith('.txt')
            remote_report = 'files/lsx4-home/' + names[0]
            data = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', remote_report).stdout
            digest = hashlib.sha256(data).hexdigest()
            assert data and len(data) < 2*1024*1024 and data.endswith(b'\n')
            assert p.D.digest(remote_report) == digest
            (out/'wait-observations.txt').write_bytes(data)
            receipt['privateWaitReport'] = dict(path=remote_report, bytes=len(data), sha256=digest)
        (out/'after.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        receipt['completed'] = True
    except BaseException as error:
        receipt['error'] = repr(error)
        print('Wait observation failed: ' + repr(error), flush=True)
        raise
    finally:
        guard.wait(timeout=60)
        receipt['guardReleased'] = guard.returncode == 0
        with (out/'receipt.json').open('x') as stream:
            json.dump(receipt, stream, indent=2)
        p.close()
        p.restore()
    print(out, flush=True)


if __name__ == '__main__':
    main(sys.argv[1])

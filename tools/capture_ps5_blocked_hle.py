"""Use existing owned HLE observers to identify timer-parked guest threads.

No native replacement, changed wait duration, heap profiler or FPS claim.
The observer disables the optional pure-RAX seam, so this is diagnosis only.
"""
import base64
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
    assert all(owner[k]['status'] == 'active' for k in ('hleInflightAuditTrial', 'hleCountsAuditTrial'))
    out = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030') / ('blocked-hle-' + label)
    out.mkdir(exist_ok=False)
    marker = 'files/lsx4-home/claude-ps5-hle-dump'
    output = marker + '.txt'
    token = ('blocked-hle-' + str(owner['pid']) + '-' + owner['start'] + '-' + label + '\n').encode()
    digest = hashlib.sha256(token).hexdigest()
    receipt = dict(owner=owner, notFpsAcceptance=True, nativeChanges=False, waitSemanticsChanged=False,
                   sourceSha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), dumps=[])

    def request_hash():



        value = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', marker, check=False)
        missing = ('cat: ' + marker + ': No such file or directory').encode()
        if missing in value.stderr + value.stdout:
            assert not value.stdout or value.stdout.rstrip(b'\r\n') == missing
            return None
        assert not value.returncode and not value.stderr
        return hashlib.sha256(value.stdout).hexdigest()

    def check():
        current, _ = p.owned()
        assert (current['pid'], current['start']) == (owner['pid'], owner['start'])

    guard = subprocess.Popen([*p.D.base, 'shell', 'input', 'swipe', '185', '205', '185', '205', '65000'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        (out/'before.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        (out/'threads.txt').write_bytes(p.D.call('shell', 'ps', '-T', '-p', str(owner['pid']), '-o', 'PID,TID,NAME').stdout)
        for number in range(8):
            check()
            assert request_hash() is None
            before = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', output, check=False)
            before = before.stdout if not before.returncode else b''
            p.D.script('umask 077; set -C; toybox base64 -d > ' + marker, data=base64.b64encode(token))
            for attempt in range(24):
                value = request_hash()
                assert value in (None, digest)
                if value is None:
                    time.sleep(.3)
                    break
                time.sleep(.15)
            else:
                raise RuntimeError('Existing diagnostic request was not consumed')
            after = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', output).stdout
            assert after.startswith(before) and len(after) > len(before)
            delta = after[len(before):]
            (out/('dump-' + str(number) + '.txt')).write_bytes(delta)
            receipt['dumps'].append(dict(number=number, hostTime=time.time(), sha256=hashlib.sha256(delta).hexdigest()))
            time.sleep(1.8)
        remote = '/data/misc/perfetto-traces/lsx4-blocked-' + str(owner['pid']) + '-' + label + '.trace'
        assert p.D.call('shell', 'test', '-e', remote, check=False).returncode == 1
        (out/'config.pbtxt').write_bytes(CONFIG)
        result = subprocess.run([*p.D.base, 'shell', 'perfetto', '--txt', '-c', '-', '-o', remote],
                                input=CONFIG, capture_output=True, timeout=35)
        (out/'trace-record.txt').write_bytes(result.stdout + result.stderr)
        receipt['traceExit'] = result.returncode
        check()
        if not result.returncode:
            p.D.call('pull', remote, str(out/'schedule.perfetto-trace'))
            with (out/'schedule.perfetto-trace').open('rb') as stream:
                receipt['traceSha256'] = hashlib.file_digest(stream, 'sha256').hexdigest()
        (out/'after.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        receipt['completed'] = True
    except BaseException as error:
        receipt['error'] = repr(error)
        print('Diagnostic capture failed before cleanup: ' + repr(error), flush=True)
        raise
    finally:
        guard.wait(timeout=75)
        receipt['guardReleased'] = guard.returncode == 0
        with (out/'receipt.json').open('x') as stream:
            json.dump(receipt, stream, indent=2)
        remaining = request_hash()
        if remaining is not None:
            assert remaining == digest
            parked = marker + '.off-blocked-' + label
            assert p.D.digest(parked) is None
            p.D.app('mv', marker, parked)
        p.close()
        p.restore()
        p.select_hle_counter_audit(False)
    print(out, flush=True)


if __name__ == '__main__':
    main(sys.argv[1])

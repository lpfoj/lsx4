"""Bounded existing HLE counters and supported PID-only native heap tracing.

Diagnostic overhead is intentional and never used as a throughput result.
No native replacement, raw-register capture, permission/security changes or
custom injection. Cleanup parks selectors and restores original preferences.
"""
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import sons_primary_parity_control as p


def capture(label):
    assert label.isalnum()
    owner, _ = p.owned()
    assert all(owner[k]['status'] == 'active' for k in ('hleInflightAuditTrial', 'hleCountsAuditTrial'))
    root = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030') / ('counters-' + label)
    root.mkdir(exist_ok=False)
    marker = 'files/lsx4-home/claude-ps5-hle-dump'
    output = marker + '.txt'
    assert p.D.digest(marker) is None, 'Do not consume another diagnostic request'
    receipt = dict(owner=owner, notFpsAcceptance=True, noRoot=True, noSecurityChanges=True,
        sourceSha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        note='Existing HLE counter mode disables optional pure-RAX seam; do not mistake those additional calls for original slow dispatch.')
    def check():
        current, _ = p.owned()
        assert (current['pid'], current['start']) == (owner['pid'], owner['start'])
    token = ('owned-hle-dump-'+str(owner['pid'])+'-'+owner['start']+'-'+label+'\n').encode()
    digest = hashlib.sha256(token).hexdigest()
    def request_hash():


        current = p.D.app('cat', marker, check=False)
        if current.returncode != 0:
            assert 'No such file' in current.stderr.decode(errors='replace')
            return None
        return hashlib.sha256(current.stdout).hexdigest()
    def dump(number):
        check()
        assert request_hash() is None
        before = p.D.app('cat', output, check=False)
        before = before.stdout if before.returncode == 0 else b''
        p.D.script('umask 077; set -C; toybox base64 -d > '+marker, data=base64.b64encode(token))
        assert request_hash() in (digest, None)
        for _ in range(16):
            if request_hash() is None:
                time.sleep(.3)
                break
            time.sleep(.25)
        else: raise RuntimeError('Existing HLE dump not consumed; no alternate control path')
        after = p.D.app('cat', output).stdout
        assert after.startswith(before) and len(after) > len(before)
        delta = after[len(before):]
        (root/('hle-'+str(number)+'.txt')).write_bytes(delta)
        return delta
    guard = subprocess.Popen([*p.D.base, 'shell', 'input', 'swipe', '185', '205', '185', '205', '75000'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    began = time.monotonic()
    try:
        (root/'before.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        p.begin_input_watch(); time.sleep(3)
        dump(0)
        time.sleep(8)
        delta = dump(1).decode()
        counts = [dict(nid=n, calls=int(c), delta=int(d), errors=int(e), errorDelta=int(ed))
                  for n,c,d,e,ed in re.findall(r'hle symbol=(\S+) calls=(\d+) delta=(\d+) errors=(\d+) error_delta=(\d+)', delta)]
        assert counts
        counts.sort(key=lambda r:r['delta'], reverse=True)
        (root/'counts.json').write_text(json.dumps(counts, indent=2))
        print(json.dumps(counts[:25]), flush=True)
        pid = str(owner['pid'])
        config = ('''buffers { size_kb: 16384 fill_policy: RING_BUFFER }
duration_ms: 10000
data_sources { config { name: "android.heapprofd" heapprofd_config {
 pid: '''+pid+'''
 sampling_interval_bytes: 262144
 shmem_size_bytes: 33554432
 block_client: false
 no_startup: true
 continuous_dump_config { dump_phase_ms: 4000 dump_interval_ms: 4000 }
} } }
''').encode()
        remote = '/data/misc/perfetto-traces/lsx4-hleheap-'+pid+'-'+label+'.perfetto-trace'
        assert p.D.call('shell', 'test', '-e', remote, check=False).returncode == 1
        (root/'heap-config.pbtxt').write_bytes(config)
        traced = subprocess.run([*p.D.base, 'shell', 'perfetto', '--txt', '-c', '-', '-o', remote],
            input=config, capture_output=True, timeout=35)
        (root/'heap-record.txt').write_bytes(traced.stdout+traced.stderr)
        receipt['heapRecordExit'] = traced.returncode
        check()
        if traced.returncode == 0:
            pulled = p.D.call('pull', remote, str(root/'heap.perfetto-trace'), check=False)
            (root/'heap-pull.txt').write_bytes(pulled.stdout+pulled.stderr)
            receipt['heapPullExit'] = pulled.returncode
        (root/'after.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        receipt['completed'] = True
        print('Diagnostic HLE deltas and separate heap capture completed; no FPS acceptance', flush=True)
    finally:
        guard.wait(timeout=max(1, 85-(time.monotonic()-began)))
        receipt['guardReleased'] = guard.returncode == 0
        (root/'receipt.json').write_text(json.dumps(receipt, indent=2))

        remaining = request_hash()
        if remaining is not None:
            assert remaining == digest
            parked = marker+'.off-hot-'+label
            assert p.D.digest(parked) is None
            p.D.app('mv', marker, parked)
        p.close(); p.restore(); p.select_hle_counter_audit(False)


if __name__ == '__main__':
    assert len(sys.argv) == 2
    capture(sys.argv[1])

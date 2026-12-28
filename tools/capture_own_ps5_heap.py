"""Separate bounded heap diagnostic of an already-owned healthy game.

Caller owns input guard/closure. Never run inside an FPS or CPU-profile window.
Only supported PID-only Perfetto tracing, no permission/property changes.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import sons_primary_parity_control as p


def capture(label):
    assert label.isalnum()
    owner,_=p.owned()
    root=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030')/('heap-'+label)
    root.mkdir(exist_ok=False)
    pid=str(owner['pid'])
    config=('''buffers { size_kb: 16384 fill_policy: RING_BUFFER }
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
    remote='/data/misc/perfetto-traces/lsx4-heap-'+pid+'-'+label+'.perfetto-trace'
    assert p.D.call('shell','test','-e',remote,check=False).returncode==1
    receipt=dict(owner=owner,notFpsAcceptance=True,noRoot=True,noSecurityChanges=True,
        samplingIntervalBytes=262144,shmemBytes=33554432,callerOwnsInputGuardAndClosure=True,
        sourceSha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (root/'heap-config.pbtxt').write_bytes(config)
    traced=subprocess.run([*p.D.base,'shell','perfetto','--txt','-c','-','-o',remote],
        input=config,capture_output=True,timeout=35)
    (root/'heap-record.txt').write_bytes(traced.stdout+traced.stderr)
    receipt['heapRecordExit']=traced.returncode
    if traced.returncode==0:
        pulled=p.D.call('pull',remote,str(root/'heap.perfetto-trace'),check=False)
        (root/'heap-pull.txt').write_bytes(pulled.stdout+pulled.stderr)
        receipt['heapPullExit']=pulled.returncode
    current=p.state()
    receipt['primarySessionStateAfter']=current['status']
    if current['status']=='launched':
        current,_=p.owned()
        assert (current['pid'],current['start'])==(owner['pid'],owner['start'])
        receipt['sameOwnerAfter']=True
    else:
        receipt['sameOwnerAfter']=False
        receipt['note']='Primary guard closed/restored while collector completed; verify trace coverage.'
    (root/'receipt.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(dict(path=str(root),exit=traced.returncode,ownerStillLive=receipt['sameOwnerAfter'])),flush=True)


if __name__=='__main__':capture(sys.argv[1])

"""One bounded standalone GPU check; leaves the pinned BB3 game untouched."""
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import argparse

from inspect_order_pipeline_links import APK, INODE, NATIVE, PID, PKG, SDK, SERIAL, START

ROOT = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-codex-aaa-builds-20261014')
LOCAL = ROOT / 'order-alias-access-20261015-bb3/ca23-vs-oracle-1325'
REMOTE = '/data/local/tmp/ca23-vs-oracle-41234-3819157-1325'
ADB = [str(SDK / 'platform-tools/adb.exe'), '-s', SERIAL]


def call(*parts, check=True, timeout=15):
    return subprocess.run(ADB + list(parts), capture_output=True, check=check, timeout=timeout)


def owner():
    assert call('shell', 'getprop', 'ro.serialno').stdout.strip() == SERIAL.encode()
    assert call('shell', 'pidof', PKG + ':game').stdout.strip() == str(PID).encode()
    raw = call('exec-out', 'run-as', PKG, 'cat', f'/proc/{PID}/stat').stdout.decode()
    fields = raw[raw.rindex(') ') + 2:].split()
    assert fields[19] == START and fields[0] not in ('T', 't', 'Z')
    assert call('exec-out', 'run-as', PKG, 'cat', f'/proc/{PID}/cmdline').stdout.split(b'\0')[0] == (PKG + ':game').encode()
    status = call('exec-out', 'run-as', PKG, 'cat', f'/proc/{PID}/status').stdout
    assert re.search(rb'TracerPid:\s+0\n', status)
    return raw


def main(indexed_gs=False):
    global LOCAL, REMOTE
    if indexed_gs:
        LOCAL = ROOT / 'order-alias-access-20261015-bb3/ca23-indexed-gs-1355'
        REMOTE = '/data/local/tmp/ca23-indexed-gs-41234-3819157-1355'
    executable = 'ca23-indexed-gs' if indexed_gs else 'ca23-vs-oracle'
    files = {executable: LOCAL / executable,
             'vertex.spv': LOCAL / 'vertex.spv', 'inputs.bin': LOCAL / 'inputs.bin'}
    if indexed_gs:
        files.update({'vertex.spv': LOCAL / 'indexed-vertex.spv',
            'inputs.bin': ROOT / 'order-alias-access-20261015-bb3/ca23-vs-oracle-1325/inputs.bin',
            'geometry.spv': LOCAL / 'observed-geometry.spv',
            'indices.bin': ROOT / 'order-alias-access-20261015-bb3/ca23-indices-1346/ca23-p0-captured-indices.bin'})
        assert hashlib.sha256(files['inputs.bin'].read_bytes()).hexdigest() == 'eff4fb5c0d5785dcd9d498c499b1175b2ef3d2e7791b6e5dd64610a9ec268691'
        assert hashlib.sha256(files['indices.bin'].read_bytes()).hexdigest() == 'd3b3ff6d83967fb7633e4063e952a3b9e639f8573aba27d138fe980d92e8494b'
    assert not (LOCAL / 'run.json').exists(), 'One-shot diagnostic already attempted'
    before = owner()
    processes = call('shell', 'ps', '-A', '-o', 'PID,NAME,ARGS').stdout
    assert not re.search(rb'lldb-server|screenrecord|ca23-vs-oracle|ca23-indexed-gs|geometry-oracle', processes)
    assert re.search(rb'topResumedActivity=.*app\.lsx4\.android/\.GameActivity',
                     call('shell', 'dumpsys', 'activity', 'activities').stdout)
    assert re.search(rb'TouchStatesByDisplay:\s*<no displays touched>', call('shell', 'dumpsys', 'input').stdout)
    power = call('shell', 'dumpsys', 'power').stdout.decode()
    touch = re.search(r'mLastUserActivityTime\(excludingAttention\)=(\d+)', power)
    uptime = float(call('shell', 'cat', '/proc/uptime').stdout.split()[0]) * 1000
    assert touch and uptime - int(touch[1]) > 30000
    thermal = call('shell', 'dumpsys', 'thermalservice').stdout
    skin = [float(v) for v in re.findall(rb'mValue=([\d.]+), mType=3, mName=skin', thermal)]
    assert skin and max(skin) < 48, 'No extra diagnostic GPU work at skin critical threshold'
    deployment = json.loads((ROOT / 'aaa-order-alias-access-complete-20261015/native-deployment.json').read_text())
    assert call('shell', 'pm', 'path', PKG).stdout.decode().strip() == 'package:' + deployment['apkPath']
    assert call('shell', 'sha256sum', deployment['apkPath']).stdout.split()[0] == APK.encode()
    assert call('exec-out', 'run-as', PKG, 'sha256sum', deployment['remote']).stdout.split()[0] == NATIVE.encode()
    maps = call('exec-out', 'run-as', PKG, 'cat', f'/proc/{PID}/maps').stdout
    rows = [line.split() for line in maps.decode().splitlines() if '/files/runtime/liblsx4_executor_android.so' in line]
    assert rows and all(row[4] == INODE for row in rows)
    assert call('shell', 'test', '-e', REMOTE, check=False).returncode == 1
    call('shell', 'mkdir', REMOTE)
    record = dict(started=datetime.datetime.now().isoformat(), native=NATIVE, apk=APK,
                  game_pid=PID, game_start=START, before_stat=before, files={},
                  scope=('standalone indexed ca23 VS+GS raw transport; no rasterization/FS/live scene proof'
                         if indexed_gs else 'standalone saved VS numerical test; NOT game fix/acceptance'))
    (LOCAL / 'thermal-before.txt').write_bytes(thermal)
    try:
        for name, path in files.items():
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            call('push', str(path), REMOTE + '/' + name)
            assert call('shell', 'sha256sum', REMOTE + '/' + name).stdout.split()[0] == sha.encode()
            record['files'][name] = sha
        call('shell', 'chmod', '700', REMOTE + '/' + executable)
        owner()
        command = ['shell', 'timeout', '-s', 'TERM', '15', REMOTE + '/' + executable,
                   REMOTE + '/vertex.spv', REMOTE + '/inputs.bin']
        if indexed_gs:
            command += [REMOTE + '/geometry.spv', REMOTE + '/indices.bin']
        record['command'] = ADB + command
        began = time.monotonic()
        result = call(*command, check=False, timeout=20)
        record.update(exit_code=result.returncode, elapsed_seconds=time.monotonic() - began)
        (LOCAL / 'result.txt').write_bytes(result.stdout + result.stderr)
        print((result.stdout + result.stderr).decode(errors='replace'))
    finally:
        record['after_stat'] = owner()
        (LOCAL / 'thermal-after.txt').write_bytes(call('shell', 'dumpsys', 'thermalservice').stdout)
        record['finished'] = datetime.datetime.now().isoformat()
        (LOCAL / 'run.json').write_text(json.dumps(record, indent=2))
    assert record['exit_code'] == 0, 'Oracle did not pass; preserve the result'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--indexed-gs', action='store_true')
    main(parser.parse_args().indexed_gs)

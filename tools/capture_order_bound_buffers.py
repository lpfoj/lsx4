"""One existing, unused buffer observer window on the pinned AZ2 process.

The eight boundary-only claims remain exhausted. This uses epoch 9 and the
unused image/buffer observers, without resetting ANY runtime counter. Only
diagnostic selectors are temporarily parked; no renderer setting is changed.
Requires the existing buffers observer to be uninitialized, verified read-only.
"""
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

RUN = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-codex-aaa-builds-20261014\order-publish-control-20261015-az2')
ROOT = Path(r'D:\LProj\PetProj\tlou-gold-vivo-20261006')
ADB = [r'C:\Users\Litesav\AppData\Local\Android\Sdk\platform-tools\adb.exe', '-s', '10AG263F1B001HM']
PACKAGE = 'app.lsx4.android'
PREFIX = 'files/lsx4-home/title-markers/CUSA00785/'
ARM = 'files/lsx4-home/diag-gpu-frame-arm'
NATIVE = '3db7effe3c42f835f12f3c6c482518abb47ed3018e771161d2de0395f83c34d5'


def call(*args, check=True):
    result = subprocess.run(ADB + list(args), capture_output=True, timeout=15)
    if check:
        assert result.returncode == 0, result.stderr.decode(errors='replace')
    return result


def read(*args):
    return call('exec-out', 'run-as', PACKAGE, *args).stdout


def identity():
    assert call('shell', 'getprop', 'ro.serialno').stdout.strip() == b'10AG263F1B001HM'
    assert call('shell', 'pidof', PACKAGE+':game').stdout.strip() == b'8348'
    stat = read('cat', '/proc/8348/stat').decode()
    fields = stat[stat.rindex(') ')+2:].split()
    assert fields[19] == '2034592' and fields[0] not in ('T', 't', 'Z')
    assert read('cat', '/proc/8348/cmdline').split(b'\0')[0] == b'app.lsx4.android:game'
    assert re.search(rb'TracerPid:\s+0\n', read('cat', '/proc/8348/status'))


def main():
    identity()
    assert read('sha256sum', 'files/runtime/liblsx4_executor_android.so').decode().split()[0] == NATIVE
    mappings = read('cat', '/proc/8348/maps').decode()
    rows = [line.split() for line in mappings.splitlines()
            if '/files/runtime/liblsx4_executor_android.so' in line and 'r-x' in line]
    assert len(rows) == 1 and rows[0][4] == '3129551'
    base = int(rows[0][0].split('-')[0], 16)
    assert int(rows[0][2], 16) == 0
    guards = read('dd', 'if=/proc/8348/mem', 'bs=65536', f'skip={base+0x8034810}',
                  'count=24', 'iflag=skip_bytes,count_bytes', 'status=none')
    assert guards == bytes(24), 'Observer already initialized; do not mutate cached state'
    package_path = call('shell', 'pm', 'path', PACKAGE).stdout.decode().strip()
    assert package_path == 'package:/data/app/~~EeP4oZlYkFd8GnGwQXhWOQ==/app.lsx4.android-iu672Eblnte0lqGHkzs8PA==/base.apk'
    focus = call('shell', 'dumpsys', 'activity', 'activities').stdout
    assert re.search(rb'topResumedActivity=.*app\.lsx4\.android/\.GameActivity', focus)
    touches = call('shell', 'dumpsys', 'input').stdout
    assert re.search(rb'TouchStatesByDisplay:\s*<no displays touched>', touches)
    processes = call('shell', 'ps', '-A', '-o', 'PID,NAME,ARGS').stdout
    assert not re.search(rb'lldb-server|screenrecord|geometry-oracle', processes)
    assert call('shell', 'run-as', PACKAGE, 'test', '-e', ARM, check=False).returncode != 0
    thermal = call('shell', 'dumpsys', 'thermalservice').stdout.decode()
    skin = [float(x) for x in re.findall(r'mValue=([\d.]+), mType=3, mName=skin', thermal)]
    assert skin and max(skin) < 48, 'No diagnostic load at skin critical threshold'
    old_meta = read('cat', 'files/lsx4-home/frame-probe-8348-8.txt')
    assert b'END completed=1' in old_meta and b'BOUNDARY_RESULT' in old_meta
    remote = 'files/lsx4-home/frame-probe-8348-9.txt'
    assert call('shell', 'run-as', PACKAGE, 'test', '-e', remote, check=False).returncode != 0
    assert read('cat', PREFIX+'run-diagnostic-frame-fragments').strip() == b'14819dbf@7'
    token = datetime.datetime.now().strftime('bound-buffer-%Y%m%d-%H%M%S')
    output = RUN/token
    output.mkdir(exist_ok=False)
    record = dict(native=NATIVE, pid=8348, start='2034592', serial='10AG263F1B001HM',
                  scope='one existing observer; epoch9; no counter reset or emulator replacement',
                  package_path=package_path, guards_before=list(guards), changes=[])
    (output/'thermal-before.txt').write_text(thermal)
    (output/'previous-complete.txt').write_bytes(old_meta)
    parked = []
    live = None
    try:
        for name in ('run-diagnostic-frame-boundary', 'run-diagnostic-stage-images-only'):
            path = PREFIX+name
            prior = read('cat', path)
            assert len(prior) <= 32
            if name.endswith('boundary'):
                assert prior == b'baseline\n'
            backup = path+'.off-'+token
            assert call('shell', 'run-as', PACKAGE, 'test', '-e', backup, check=False).returncode != 0
            call('shell', 'run-as', PACKAGE, 'mv', path, backup)
            parked.append((path, backup, prior))
            record['changes'].append(dict(path=path, parked=backup, content=prior.decode()))
        identity()
        with (output/'live-logcat.txt').open('xb') as log:
            command = ADB+['logcat', '-T', '1', '-v', 'threadtime', '--pid=8348']
            live = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            record['log_process'] = dict(pid=live.pid, command=command,
                created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
            result = subprocess.run([sys.executable, str(ROOT/'aaa_capture_one_frame.py'), '--run', str(RUN)],
                                    capture_output=True, timeout=25)
            (output/'arm.txt').write_bytes(result.stdout+result.stderr)
            assert result.returncode == 0
            deadline = time.monotonic()+30
            metadata = b''
            while time.monotonic() < deadline:
                response = call('exec-out', 'run-as', PACKAGE, 'cat', remote, check=False)
                metadata = response.stdout
                if re.search(rb'END completed=1 records=\d+\n$', metadata):
                    break
                time.sleep(.5)
            (output/'frame-probe-8348-9.txt').write_bytes(metadata)
            assert re.search(rb'END completed=1 records=\d+\n$', metadata), 'Incomplete capture, no success claim'
            record['completed'] = True
    finally:
        if live is not None:
            live.terminate()
            live.wait(timeout=5)
            record['log_process']['exit_code'] = live.returncode
        identity()
        for path, backup, prior in reversed(parked):
            assert call('shell', 'run-as', PACKAGE, 'test', '-e', path, check=False).returncode != 0
            assert read('cat', backup) == prior
            call('shell', 'run-as', PACKAGE, 'mv', backup, path)
            assert read('cat', path) == prior
        record['selectors_restored'] = True
        record['finished_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        record['files'] = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                           for path in output.iterdir() if path.is_file()}
        (output/'record.json').write_text(json.dumps(record, indent=2))
        print(output, flush=True)
    identity()


if __name__ == '__main__':
    main()

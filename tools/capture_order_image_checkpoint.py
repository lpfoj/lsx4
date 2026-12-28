"""One bounded existing image checkpoint; no native replacement or game-state edit.

Temporarily changes only CUSA00785 observer selectors, restores their exact bytes,
and never resets any renderer budget. First capture is allowed only with no prior
metadata; subsequent captures require every existing metadata file completed.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

ROOT = Path(r'D:\LProj\PetProj\tlou-gold-vivo-20261006')
sys.path.insert(0, str(ROOT))
from aaa_fragment_selection import encode

PKG = 'app.lsx4.android'
PREFIX = 'files/lsx4-home/title-markers/CUSA00785/'
ARM = 'files/lsx4-home/diag-gpu-frame-arm'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', required=True, type=Path)
    parser.add_argument('--deployment', required=True, type=Path)
    parser.add_argument('--fragments', required=True, nargs='+')
    args = parser.parse_args()
    selected = encode(args.fragments)
    owner = json.loads((args.run/'identity.json').read_text())
    deployment = json.loads(args.deployment.read_text())
    assert owner['title'] == 'CUSA00785'
    assert deployment['status'] == 'loaded-verified-not-gameplay-acceptance'
    assert all(owner[k] == deployment['loaderProof']['owner'][k]
               for k in ('pid', 'start', 'title', 'serial'))
    adb = [r'C:\Users\Litesav\AppData\Local\Android\Sdk\platform-tools\adb.exe',
           '-s', owner['serial']]

    def call(*command, check=True):
        result = subprocess.run(adb+list(command), capture_output=True, timeout=20)
        if check:
            assert result.returncode == 0, result.stderr.decode(errors='replace')
        return result

    def read(*command):
        return call('exec-out', 'run-as', PKG, *command).stdout

    def exists(path):
        return call('shell', 'run-as', PKG, 'test', '-e', path, check=False).returncode == 0

    def identity():
        assert call('shell', 'getprop', 'ro.serialno').stdout.strip() == b'10AG263F1B001HM'
        assert call('shell', 'pidof', PKG+':game').stdout.strip() == str(owner['pid']).encode()
        stat = read('cat', f'/proc/{owner["pid"]}/stat').decode()
        fields = stat[stat.rindex(') ')+2:].split()
        assert fields[19] == owner['start'] and fields[0] not in ('T', 't', 'Z')
        assert read('cat', f'/proc/{owner["pid"]}/cmdline').split(b'\0')[0] == (PKG+':game').encode()
        assert re.search(rb'TracerPid:\s+0\n', read('cat', f'/proc/{owner["pid"]}/status'))

    identity()
    assert hashlib.sha256(Path(deployment['source']).read_bytes()).hexdigest() == deployment['sha256']
    assert read('sha256sum', deployment['remote']).decode().split()[0] == deployment['sha256']
    assert call('shell', 'pm', 'path', PKG).stdout.decode().strip() == 'package:'+deployment['apkPath']
    inode = read('stat', '-c', '%i', deployment['remote']).decode().strip()
    maps = read('cat', f'/proc/{owner["pid"]}/maps')
    rows = [line.split() for line in maps.decode().splitlines()
            if 'liblsx4_executor_android.so' in line]
    allowed = {f'/data/data/{PKG}/'+deployment['remote'], f'/data/user/0/{PKG}/'+deployment['remote']}
    assert rows and all(row[-1] in allowed and row[4] == inode for row in rows)
    assert any('x' in row[1] for row in rows)
    focus = call('shell', 'dumpsys', 'activity', 'activities').stdout
    assert re.search(rb'topResumedActivity=.*app\.lsx4\.android/\.GameActivity', focus)
    inputs = call('shell', 'dumpsys', 'input').stdout
    assert re.search(rb'TouchStatesByDisplay:\s*<no displays touched>', inputs)
    assert not re.search(rb'lldb-server|screenrecord|geometry-oracle',
                         call('shell', 'ps', '-A', '-o', 'PID,NAME,ARGS').stdout)
    assert not exists(ARM)
    assert exists(PREFIX+'run-diagnostic-stage-images-only')
    assert exists(PREFIX+'run-diagnostic-gpu-content-images')
    thermal = call('shell', 'dumpsys', 'thermalservice').stdout
    skin = [float(x) for x in re.findall(rb'mValue=([\d.]+), mType=3, mName=skin', thermal)]
    assert skin and max(skin) < 48, 'No extra diagnostic load at critical skin temperature'
    metadata = read('find', 'files/lsx4-home', '-maxdepth', '1', '-type', 'f',
                    '-name', f'frame-probe-{owner["pid"]}-*.txt').decode().splitlines()
    epochs = []
    for name in metadata:
        match = re.fullmatch(r'files/lsx4-home/frame-probe-'+str(owner['pid'])+r'-(\d+)\.txt', name)
        assert match
        assert re.search(rb'END completed=1 records=\d+\n$', read('cat', name))
        epochs.append(int(match[1]))
    epoch = max(epochs, default=0)+1

    assert epoch <= 4, 'No repeat campaign or budget reset'
    token = datetime.datetime.now().strftime('image-checkpoint-%Y%m%d-%H%M%S')
    out = args.run/token
    out.mkdir(exist_ok=False)
    (out/'thermal-before.txt').write_bytes(thermal)
    (out/'input-before.txt').write_bytes(inputs)
    (out/'maps-before.txt').write_bytes(maps)
    record = dict(owner=owner, native=deployment['sha256'], inode=inode, epoch=epoch,
                  selected=selected.decode(), started=datetime.datetime.now().isoformat(),
                  scope='existing image observer only; no runtime budget write', completed=False)
    boundary = PREFIX+'run-diagnostic-frame-boundary'
    request = PREFIX+'run-diagnostic-frame-fragments'
    prior = read('cat', request)
    assert 0 < len(prior) <= 128 and read('cat', boundary) == b'baseline\n'
    backup_request, backup_boundary = request+'.off-'+token, boundary+'.off-'+token
    temporary, used = request+'.tmp-'+token, request+'.used-'+token
    for path in (backup_request, backup_boundary, temporary, used):
        assert not exists(path)
    record['previous_request'] = prior.decode()
    record['boundary_before'] = 'baseline\n'
    (out/'record.json').write_text(json.dumps(record, indent=2))
    parked_request = parked_boundary = installed = False
    live = None
    try:
        command = 'set -C; cat > '+shlex.quote(temporary)
        response = subprocess.run(adb+['shell', 'run-as', PKG, 'sh', '-c', shlex.quote(command)],
                                  input=selected, capture_output=True, timeout=15)
        assert response.returncode == 0, response.stderr
        assert read('cat', temporary) == selected
        identity()
        call('shell', 'run-as', PKG, 'mv', request, backup_request)
        parked_request = True
        call('shell', 'run-as', PKG, 'mv', temporary, request)
        installed = True
        call('shell', 'run-as', PKG, 'mv', boundary, backup_boundary)
        parked_boundary = True
        with (out/'live-logcat.txt').open('xb') as log:
            live = subprocess.Popen(adb+['logcat', '-T', '1', '-v', 'threadtime',
                                         '--pid='+str(owner['pid'])], stdout=log,
                                    stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
            record['local_log_pid'] = live.pid
            response = subprocess.run([sys.executable, '-B', str(ROOT/'aaa_capture_one_frame.py'),
                                       '--run', str(args.run)], capture_output=True, timeout=25)
            (out/'arm.txt').write_bytes(response.stdout+response.stderr)
            assert response.returncode == 0, response.stderr
            remote = f'files/lsx4-home/frame-probe-{owner["pid"]}-{epoch}.txt'
            deadline = time.monotonic()+30
            content = b''
            while time.monotonic() < deadline:
                content = call('exec-out', 'run-as', PKG, 'cat', remote, check=False).stdout
                if re.search(rb'END completed=1 records=\d+\n$', content):
                    break
                time.sleep(.5)
            (out/remote.rsplit('/', 1)[1]).write_bytes(content)
            assert re.search(rb'END completed=1 records=\d+\n$', content), 'Incomplete capture'
            record['completed'] = True
    finally:
        if live is not None:
            live.terminate()
            live.wait(timeout=5)
            record['local_log_exit'] = live.returncode
        identity()
        if parked_boundary:
            assert not exists(boundary) and read('cat', backup_boundary) == b'baseline\n'
            call('shell', 'run-as', PKG, 'mv', backup_boundary, boundary)
        if installed:
            assert read('cat', request) == selected
            call('shell', 'run-as', PKG, 'mv', request, used)
        if parked_request:
            assert not exists(request) and read('cat', backup_request) == prior
            call('shell', 'run-as', PKG, 'mv', backup_request, request)
        record['restored'] = read('cat', request) == prior and read('cat', boundary) == b'baseline\n'
        record['finished'] = datetime.datetime.now().isoformat()
        record['files'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in out.iterdir() if p.is_file() and p.name != 'record.json'}
        (out/'record.json').write_text(json.dumps(record, indent=2))
        print(out, flush=True)
    assert record['restored'] and not exists(ARM)


if __name__ == '__main__':
    main()

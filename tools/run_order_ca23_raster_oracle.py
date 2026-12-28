"""One-shot frozen raster differential; pinned game or explicitly idle device."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import time
import run_order_ca23_oracle as guard


guard.PID, guard.START = 19807, '4220636'
B = guard.ROOT
OUT = B / 'order-alias-access-20261015-bb4a/ca23-raster-1435'
REMOTE = '/data/local/tmp/ca23-raster-19807-4220636-1435'
call = guard.call


def idle_owner():
    """No live game is needed for immutable fixtures; never start or stop one."""
    assert call('shell', 'getprop', 'ro.serialno').stdout.strip() == guard.SERIAL.encode()
    game = call('shell', 'pidof', guard.PKG + ':game', check=False)
    assert game.returncode == 1 and not game.stdout.strip(), 'Game appeared; leave it untouched'
    assert re.search(rb'topResumedActivity=.*com\.bbk\.launcher2/\.Launcher',
                     call('shell', 'dumpsys', 'activity', 'activities').stdout), 'Manual app use'
    assert re.search(rb'TouchStatesByDisplay:\s*<no displays touched>', call('shell', 'dumpsys', 'input').stdout)
    power = call('shell', 'dumpsys', 'power').stdout.decode()
    touch = re.search(r'mLastUserActivityTime\(excludingAttention\)=(\d+)', power)
    uptime = float(call('shell', 'cat', '/proc/uptime').stdout.split()[0]) * 1000
    assert touch and uptime - int(touch[1]) > 30000, 'Recent manual use'
    return 'No game; launcher idle; physical serial verified; no touch >30s'


def main(idle_fixture=False, explain_msaa=False, raw_transport=False, uint_transport=False, transport_control=False, packed_field=False, self_transport=False, normal_prefix=False, uv_prefix=False):
    global OUT, REMOTE
    assets = OUT
    if uv_prefix:
        assert not normal_prefix
        normal_prefix = True
    if normal_prefix:
        assert idle_fixture and not any((explain_msaa,raw_transport,uint_transport,transport_control,packed_field,self_transport))
        raw_transport = True
    if self_transport:
        assert idle_fixture and not any((explain_msaa,uint_transport,transport_control,packed_field))
        raw_transport = True
    if packed_field:
        assert idle_fixture and not explain_msaa and not uint_transport and not transport_control
        assert 'rgbMismatchPixels=0' in (B / 'order-ca23-transport-control-20261015-1458/result.txt').read_text()
        raw_transport = True
    if explain_msaa:
        prior = json.loads((OUT / 'run.json').read_text())
        assert prior['exit_code'] == 1 and 'alphaMismatch=858' in (OUT / 'result.txt').read_text()
        OUT = B / 'order-ca23-msaa-explanation-20261015-1448'
        REMOTE = '/data/local/tmp/order-ca23-msaa-explanation-20261015-1448'
    if transport_control:
        assert idle_fixture and not uint_transport and not explain_msaa
        raw_transport = True
    if uint_transport:
        assert idle_fixture and not explain_msaa
        assert 'rgbMismatchPixels=16534' in (B / 'order-ca23-raw-transport-20261015-1451/result.txt').read_text()
        raw_transport = True
    if raw_transport:
        assert not explain_msaa and idle_fixture
        prior = B / 'order-ca23-msaa-explanation-20261015-1448/result.txt'
        assert 'maxAlphaDelta=1 occupancyDelta=0' in prior.read_text()
        OUT = B / 'order-ca23-raw-transport-20261015-1451'
        REMOTE = '/data/local/tmp/order-ca23-raw-transport-20261015-1451'
        if uint_transport:
            OUT = B / 'order-ca23-uint-transport-20261015-1455'
            REMOTE = '/data/local/tmp/order-ca23-uint-transport-20261015-1455'
        if transport_control:
            OUT = B / 'order-ca23-transport-control-20261015-1458'
            REMOTE = '/data/local/tmp/order-ca23-transport-control-20261015-1458'
        if packed_field:
            OUT = B / 'order-ca23-packed-field-20261015-1501'
            REMOTE = '/data/local/tmp/order-ca23-packed-field-20261015-1501'
        if self_transport:
            OUT = B / 'order-ca23-transport-selfcheck-20261015-1505'
            REMOTE = '/data/local/tmp/order-ca23-transport-selfcheck-20261015-1505'
        if normal_prefix:
            OUT = B / 'order-ca23-normal-prefix-20261015-1520'
            REMOTE = '/data/local/tmp/order-ca23-normal-prefix-20261015-1520'
        if uv_prefix:
            OUT = B / 'order-ca23-uv-prefix-20261015-1525'
            REMOTE = '/data/local/tmp/order-ca23-uv-prefix-20261015-1525'
    assert not (OUT / 'run.json').exists(), 'One-shot already attempted; do not repeat'
    owner = idle_owner if idle_fixture else guard.owner
    before = owner()
    processes = call('shell', 'ps', '-A', '-o', 'PID,NAME,ARGS').stdout
    assert not re.search(rb'lldb-server|screenrecord|oracle|ca23-indexed-gs|ca23-raster', processes)
    if not idle_fixture:
        assert re.search(rb'topResumedActivity=.*app\.lsx4\.android/\.GameActivity',
                         call('shell', 'dumpsys', 'activity', 'activities').stdout)
    assert re.search(rb'TouchStatesByDisplay:\s*<no displays touched>', call('shell', 'dumpsys', 'input').stdout)
    power = call('shell', 'dumpsys', 'power').stdout.decode()
    touch = re.search(r'mLastUserActivityTime\(excludingAttention\)=(\d+)', power)
    uptime = float(call('shell', 'cat', '/proc/uptime').stdout.split()[0]) * 1000
    assert touch and uptime - int(touch[1]) > 30000
    thermal = call('shell', 'dumpsys', 'thermalservice').stdout
    skin = [float(v) for v in re.findall(rb'mValue=([\d.]+), mType=3, mName=skin', thermal)]
    assert skin and max(skin) < 48
    deployment = json.loads((B / 'aaa-order-alias-access-complete-20261015/native-deployment.json').read_text())
    assert call('shell', 'pm', 'path', guard.PKG).stdout.decode().strip() == 'package:' + deployment['apkPath']
    assert call('shell', 'sha256sum', deployment['apkPath']).stdout.split()[0] == guard.APK.encode()
    assert call('exec-out', 'run-as', guard.PKG, 'sha256sum', deployment['remote']).stdout.split()[0] == guard.NATIVE.encode()
    maps = None
    if not idle_fixture:
        maps = call('exec-out', 'run-as', guard.PKG, 'cat', f'/proc/{guard.PID}/maps').stdout
        rows = [r.split() for r in maps.decode().splitlines() if '/files/runtime/liblsx4_executor_android.so' in r]
        assert rows and all(r[4] == guard.INODE for r in rows)
    files = {
        'ca23-raster': OUT / 'ca23-raster',
        'vertex.spv': B / 'order-alias-access-20261015-bb2/direct-ca23-modules-1235/ca23f108-p0-bridge.bin',
        'inputs.bin': B / 'order-alias-access-20261015-bb3/ca23-vs-oracle-1325/inputs.bin',
        'geometry.spv': B / 'order-alias-access-20261015-bb3/ca23-indexed-gs-1355/geometry.spv',
        'indices.bin': B / 'order-alias-access-20261015-bb3/ca23-indices-1346/ca23-p0-captured-indices.bin',
        'direct.frag.spv': assets / 'direct.frag.spv',
        'geometry.frag.spv': assets / 'geometry.frag.spv',
    }
    if raw_transport:
        files.update({'direct.frag.spv': OUT / 'direct.frag.spv',
                      'geometry.frag.spv': OUT / 'geometry.frag.spv',
                      'reference.geom.spv': OUT / 'reference.geom.spv'})
    for name, expected in {
        'vertex.spv': '5a9784b3e8e80154295715b285068d897d12d2e2d7596fd96de3a575cc0b315b',
        'inputs.bin': 'eff4fb5c0d5785dcd9d498c499b1175b2ef3d2e7791b6e5dd64610a9ec268691',
        'indices.bin': 'd3b3ff6d83967fb7633e4063e952a3b9e639f8573aba27d138fe980d92e8494b',
        'geometry.spv': '470794def45d78cdb6855ee3e83a0c5d61894589f8ddaee42600f6da94ada140',
    }.items():
        assert hashlib.sha256(files[name].read_bytes()).hexdigest() == expected
    if uint_transport:
        files['geometry.spv'] = OUT / 'geometry.spv'
    if transport_control:
        files['vertex.spv'] = OUT / 'vertex.spv'
    if self_transport:
        files['geometry.spv'] = OUT / 'geometry.spv'
    assert call('shell', 'test', '-e', REMOTE, check=False).returncode == 1
    record = dict(started=datetime.datetime.now().isoformat(), native=guard.NATIVE, apk=guard.APK,
                  game_pid=None if idle_fixture else guard.PID,
                  game_start=None if idle_fixture else guard.START,
                  idle_fixture=idle_fixture, explain_msaa=explain_msaa,
                  raw_transport=raw_transport, uint_transport=uint_transport,
                  transport_control=transport_control,
                  packed_field=packed_field,
                  self_transport=self_transport,
                  normal_prefix=normal_prefix,
                  uv_prefix=uv_prefix,
                  before_stat=before, files={},
                  scope='frozen VS versus VS+GS alpha coverage,1x/2x; NOT original FS or live game proof')

    if raw_transport:
        record['scope'] = 'Frozen raw-attribute XOR before versus after GS-to-FS transport; 1x only; NOT live/original FS'
    if transport_control:
        record['scope'] = 'Known finite constants, synthetic VS control for raw-attribute transport comparator; NOT game shader'
    if packed_field:
        record['scope'] = 'Only packed snorm low16 attr2, excludes ordinary position floats; frozen original VS/GS not live proof'
    if self_transport:
        record['scope'] = 'Compare GS pre-export raw hash with fragment raw arrays in SAME pipeline; private GS observation; not live proof'
    if normal_prefix:
        record['scope'] = 'Exact 03c normal arithmetic slice versus independent signed-shift decode/interpolation; 2/255 tolerance; same frozen VS/GS; not textures/full FS/live proof'
    if uv_prefix:
        record['scope'] = 'Exact 03c half-word decode/FMA UV slice versus unpackHalf2x16 and weighted sum; UNORM8 encoding .5*UV+.5,2/255 tolerance; frozen fixture not full FS/live proof'
    (OUT / 'run.json').write_text(json.dumps(record, indent=2))
    if maps is not None:
        (OUT / 'maps.txt').write_bytes(maps)
    (OUT / 'thermal-before.txt').write_bytes(thermal)
    try:
        call('shell', 'mkdir', REMOTE)
        for name, path in files.items():
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            call('push', str(path), REMOTE + '/' + name)
            assert call('shell', 'sha256sum', REMOTE + '/' + name).stdout.split()[0] == sha.encode()
            record['files'][name] = sha
        call('shell', 'chmod', '700', REMOTE + '/ca23-raster')
        owner()
        command = ['shell', 'timeout', '-s', 'TERM', '30', REMOTE + '/ca23-raster']
        command += [REMOTE + '/' + n for n in ('vertex.spv', 'inputs.bin', 'geometry.spv', 'indices.bin', 'direct.frag.spv', 'geometry.frag.spv')]
        if explain_msaa:
            command += ['explain-msaa']
        if raw_transport:
            command += ['normal-prefix' if normal_prefix else 'raw-transport', REMOTE + '/reference.geom.spv']
        record['command'] = guard.ADB + command
        began = time.monotonic()
        result = call(*command, check=False, timeout=40)
        record.update(exit_code=result.returncode, elapsed_seconds=time.monotonic() - began)
        (OUT / 'result.txt').write_bytes(result.stdout + result.stderr)
        print((result.stdout + result.stderr).decode(errors='replace'))
    finally:
        record['after_stat'] = owner()
        (OUT / 'thermal-after.txt').write_bytes(call('shell', 'dumpsys', 'thermalservice').stdout)
        record['finished'] = datetime.datetime.now().isoformat()
        (OUT / 'run.json').write_text(json.dumps(record, indent=2))
    assert record['exit_code'] == 0, 'Preserve differing or incomplete result; no automatic rerun'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--idle-fixture', action='store_true',
                        help='Explicit no-game mode after human resume; preserves the SAME one-shot budget')
    parser.add_argument('--explain-msaa', action='store_true',
                        help='Bounded alpha-value analysis of the observed 2x mismatch; no 1x repeats')
    parser.add_argument('--raw-transport', action='store_true',
                        help='Compare packed attribute hash before/after the uninstrumented raster interface')
    parser.add_argument('--uint-transport', action='store_true',
                        help='Causal integer interface variant after float transport failure; no app change')
    parser.add_argument('--transport-control', action='store_true',
                        help='Known finite constants verify reference versus production GS raster interfaces')
    parser.add_argument('--packed-field', action='store_true',
                        help='Isolate packed attr2 from ordinary float-position rounding differences')
    parser.add_argument('--self-transport', action='store_true',
                        help='Same-pipeline checksum excludes between-pipeline VS compiler differences')
    parser.add_argument('--normal-prefix', action='store_true',
                        help='Exact original fragment normal arithmetic compared to independent decode')
    parser.add_argument('--uv-prefix', action='store_true',
                        help='Exact original fragment packed-half UV decode compared to independent unpack')
    args = parser.parse_args()
    main(args.idle_fixture, args.explain_msaa, args.raw_transport, args.uint_transport, args.transport_control, args.packed_field, args.self_transport, args.normal_prefix, args.uv_prefix)

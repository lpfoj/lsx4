"""Pinned full-stack control in the SAME private APK/package as the own path.

Never replaces a core, reinstalls an APK or mixes implementations. This exact
0.0.3 binary fixture is for local diagnosis only, not a shipping implementation.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import sons_primary_parity_control as p

D = p.D
ROOT = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-deep-parity-20261030')
RUN = ROOT / 'reference500'
PROCESS = 'app.lsx4.android:ps5reference'
CORE = '1b39f565cbf657dcb2bd77dda6db4c9cb2f2fbd59607c4b8d18f1edd2c0f8715'
OWN = '5bcb4051b8a696075c35218d56bf8cb2b8c709c95b7de2cd6aa86bc218020494'
FIXTURE = Path(os.environ.get('LSX4_PS5_REFERENCE_FIXTURE', '.'))
CORE_NAME = p.existing.REFERENCE_CORE
GAME = '/storage/emulated/0/Emulation/PS4/games/PPSA28997/eboot.bin'
ASYNC_PIPELINES = True


def select_session(name, *, asynchronous_pipelines=True):
    """Separate receipts; old frozen controls are never overwritten/retried."""
    global RUN, OWN, ASYNC_PIPELINES
    assert re.fullmatch(r'[A-Za-z0-9]{1,50}',name)
    RUN=ROOT/('reference500-'+name)
    if RUN.exists():
        s=state();OWN=s['ownCore'];ASYNC_PIPELINES=s['asyncPipelines']
    else:
        assert p.state()['status']=='restored'
        OWN=p.state()['primaryCore'];ASYNC_PIPELINES=bool(asynchronous_pipelines)


def state():
    return json.loads((RUN / 'identity.json').read_text())


def save(s):
    (RUN / 'identity.json').write_text(json.dumps(s, indent=2), encoding='utf-8')


def pins():
    p.pins()
    assert p.state()['primaryCore'] == OWN and p.state()['status'] == 'restored'
    manifest = json.loads((FIXTURE / 'manifest.json').read_text())
    assert manifest['apkSha256'] == '70f68874eae0cdc04e4e518d0f6ae22dfbd4de7b05d400b2b661ba65adb0dc7c'
    assert manifest['sourceRevision'] == 'f74eed38d31a95e12a557d2fccabd3ebfd34c4bf'
    assert next(n for n in manifest['native'] if n['name'] == CORE_NAME)['sha256'] == CORE
    return manifest


def prepare():
    p.idle(); pins()
    assert not RUN.exists()
    assert p.existing.prefs() == (p.ROOT / 'settings-before.xml').read_bytes()
    for flags in ((), ('--uid',)):
        assert D.text('shell', 'cmd', 'appops', 'get', *flags, 'app.lsx4.android',
                      'MANAGE_EXTERNAL_STORAGE').startswith('MANAGE_EXTERNAL_STORAGE: default;')
    saves = {}
    for slot in (0, 999):
        path = ('files/ps5-reference/v003/user/_SaveData/PPSA28997/GOWSOSSAVE' +
                str(slot) + '/GoW_SoS' + str(slot) + '.dat')
        digest = D.digest(path); assert digest is not None
        if slot == 0:
            assert digest == 'a85fca83879d98d8eead54092816c71c25d85e9bd0bfa45be0981eb87a07881c'
        saves[path] = digest
    before = p.existing.prefs()
    tree = ET.fromstring(before)
    for key, value in (('ps5_implementation_v1', 1), ('ps5_reference_resolution_v1', 500)):
        name = 'game.profile.PPSA28997.' + key
        for node in list(tree):
            if node.get('name') == name:
                tree.remove(node)
        ET.SubElement(tree, 'int', name=name, value=str(value))
    if not ASYNC_PIPELINES:
        name='game.profile.PPSA28997.ps5_reference_async_shaders_v1'
        for node in list(tree):
            if node.get('name')==name:tree.remove(node)
        ET.SubElement(tree,'boolean',name=name,value='false')
    candidate = ET.tostring(tree, encoding='utf-8', xml_declaration=True)
    D.call('shell', 'am', 'force-stop', 'app.lsx4.android')
    RUN.mkdir(parents=True)
    (RUN / 'settings-before.xml').write_bytes(before)
    (RUN / 'settings-candidate.xml').write_bytes(candidate)
    save(dict(status='preparing', privateApk=p.existing.APK, ownCore=OWN,
              referenceCore=CORE, scale=500, driver='System', asyncPipelines=ASYNC_PIPELINES,
              originalSaves=saves, accessBefore='default', accessLease='preparing'))
    p.access('allow')
    s = state(); s['accessLease'] = 'active'; save(s)
    p.publish(before, candidate)
    s['status'] = 'prepared'; save(s)
    print('Same-package reference500 prepared with exact cores, normal temporary access and no save edits')


def launch():
    p.idle(); pins(); s = state(); assert s['status'] in ('prepared', 'closed')
    assert p.existing.prefs() == (RUN / 'settings-candidate.xml').read_bytes()
    if 'pid' in s:
        s.setdefault('closedRuns', []).append({k: s[k] for k in ('pid', 'start', 'logStart')})
    s['logStart'] = D.script("date '+%m-%d %H:%M:%S.000'").stdout.decode().strip()
    result = D.call('shell', 'am', 'start', '-f', '0x34000000', '-n',
        'app.lsx4.android/.MainActivity', '--ez', 'autoload_existing_runtime', 'true',
        '--ez', 'autoinit_runtime', 'true', '--es', 'game_platform', 'ps5',
        '--es', 'settings_game_title_id', 'PPSA28997', '--es', 'launch_game_path', GAME,
        '--es', 'scan_game_path', GAME, '--ez', 'fullscreen_render', 'true')
    (RUN / 'launch.txt').write_bytes(result.stdout + result.stderr)
    for _ in range(40):
        pid = D.call('shell', 'pidof', PROCESS, check=False).stdout.decode().strip()
        if pid:
            break
        time.sleep(.25)
    assert pid.isdigit()
    s.update(status='launched', pid=int(pid), start=D.app('cat', '/proc/' + pid + '/stat').stdout.decode().rsplit(') ', 1)[1].split()[19])
    save(s)
    owned(False)
    print(json.dumps({k: s[k] for k in ('status', 'pid', 'start', 'logStart')}))


def identity():
    s = state(); assert s['status'] == 'launched'
    pid = str(s['pid'])
    assert D.text('shell', 'pidof', PROCESS) == pid
    assert D.app('cat', '/proc/' + pid + '/stat').stdout.decode().rsplit(') ', 1)[1].split()[19] == s['start']
    assert D.app('cat', '/proc/' + pid + '/cmdline').stdout.split(b'\0')[0] == PROCESS.encode()
    return s


def owned(require_core=True):
    s = identity(); pid = str(s['pid'])
    maps = D.app('cat', '/proc/' + pid + '/maps').stdout.decode()
    assert 'liblsx4_' not in maps and 'libFEXCore.so' not in maps
    rows = [row.split() for row in maps.splitlines() if '/ps5-reference/v003/native-' in row and row.endswith('/' + CORE_NAME)]
    if require_core:
        assert any('x' in row[1] for row in rows)
        paths = {row[-1] for row in rows}; assert len(paths) == 1
        path = paths.pop()
        assert path.startswith('/data/data/app.lsx4.android/files/ps5-reference/v003/native-')
        assert re.fullmatch(r'[0-9a-f]{16}/' + re.escape(CORE_NAME), path.split('native-')[1])
        if 'remoteCore' in s:
            assert path == s['remoteCore']
        else:
            assert D.text('exec-out', 'run-as', 'app.lsx4.android', 'sha256sum', path).split()[0] == CORE
            s['remoteCore'] = path; s['inode'] = rows[0][4]; save(s)
        assert all('/ps5-reference/v003/native-' in row for row in maps.splitlines() if 'libc++_shared.so' in row)
    return s, maps


def snapshot(label):
    assert label.isalnum()
    s, maps = owned()
    for name, data in (('screen.png', D.call('exec-out', 'screencap', '-p').stdout),
                       ('maps.txt', maps.encode()),
                       ('logcat.txt', D.call('logcat', '-d', '--pid', str(s['pid']), '-T', s['logStart']).stdout)):
        with (RUN / (label + '-' + name)).open('xb') as output:
            output.write(data)
    print('Same-package full reference snapshot:', label)


def close():
    s, _ = owned(False)
    D.app('kill', '-15', str(s['pid']))
    for _ in range(40):
        if not D.call('shell', 'pidof', PROCESS, check=False).stdout.strip():
            s['status'] = 'closed'; save(s); return
        time.sleep(.25)
    owned(False)
    assert not D.call('shell', 'pidof', p.PROCESS, check=False).stdout.strip()
    D.call('shell', 'am', 'force-stop', 'app.lsx4.android')
    assert not D.call('shell', 'pidof', PROCESS, check=False).stdout.strip()
    s['status'] = 'closed'; save(s)


def restore():
    p.idle(); pins(); s = state(); assert s['status'] in ('prepared', 'closed')
    D.call('shell', 'am', 'force-stop', 'app.lsx4.android')
    p.publish((RUN / 'settings-candidate.xml').read_bytes(), (RUN / 'settings-before.xml').read_bytes())
    p.access(s['accessBefore'])
    for name, data in p.existing.state()['saves'].items():
        assert D.digest(name) == data['sha256']
    s.update(status='restored', accessLease='restored'); save(s)
    print('Same-package control closed; exact original preferences/access/source saves restored')


def deadline(seconds):
    assert 1 <= seconds <= 600
    original = identity(); end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            s = identity()
            assert (s['pid'], s['start']) == (original['pid'], original['start'])
        except (AssertionError, subprocess.CalledProcessError):
            return
        time.sleep(min(4, max(0, end - time.monotonic())))
    close(); restore()


if __name__ == '__main__':
    if sys.argv[1] == 'snapshot':
        snapshot(sys.argv[2])
    elif sys.argv[1] == 'deadline':
        deadline(int(sys.argv[2]))
    else:
        {'prepare': prepare, 'launch': launch, 'close': close, 'restore': restore,
         'owned': lambda: print(owned()[0])}[sys.argv[1]]()

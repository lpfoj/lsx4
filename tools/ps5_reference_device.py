"""Owned, bounded physical checks of the complete private reference process."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shlex
import sys
import time
import xml.etree.ElementTree as ET
try:
    from android_game_process_guard import assert_device_games_idle
except ModuleNotFoundError:
    from tools.android_game_process_guard import assert_device_games_idle

sys.path.insert(0, r'D:\LProj\PetProj\tlou-gold-vivo-20261006')
from aaa_stage_ps4_runtime import Device

D = Device('10AG263F1B001HM')
ROOT = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-full-reference-device-20261029')
APK = '045d60d9f2871898d6fe1e07ad3ea1827369fcf2771aa0866d360072c82383f5'
PROCESS = 'app.lsx4.android:ps5reference'
PREFS = 'shared_prefs/lsx4_settings.xml'
KEY = 'game.profile.PPSA28997.ps5_implementation_v1'
GAME = 'files/sons-test-20261028/PPSA28997'
REFERENCE_CORE = os.environ.get('LSX4_PS5_REFERENCE_CORE', 'libreference.so')


def save(s): (ROOT / 'state.json').write_text(json.dumps(s, indent=2), encoding='utf-8')
def state(): return json.loads((ROOT / 'state.json').read_text())
def prefs(): return D.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', PREFS).stdout


def pins():
    D.apk(APK)
    assert D.digest('files/runtime/liblsx4_executor_android.so') == '7ab6c0ff222ece0635da6705e6faf8748cef6dcf40e277456fb8333a919c0288'
    assert D.digest('files/runtime/liblsx4_executor_ps5_android.so') == 'b26fd2f68412a14a4fa5bb16c3c2a96c1fcbe2fba536f9928f8e7b91bc6f3cab'


def idle():
    pins()
    assert_device_games_idle(D)
    for process in (PROCESS, 'app.lsx4.android:game'):
        assert not D.call('shell', 'pidof', process, check=False).stdout.strip(), process


def prepare():
    idle()
    assert not ROOT.exists()
    before = prefs()
    assert before == Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-sons-resume-20261028\settings-candidate.xml').read_bytes()
    tree = ET.fromstring(before)
    assert all(n.get('name') != KEY for n in tree)
    D.call('shell', 'am', 'force-stop', 'app.lsx4.android')
    ROOT.mkdir()
    (ROOT / 'settings-before.xml').write_bytes(before)


    target = 'files/ps5-reference/v003/user/_SaveData/PPSA28997'
    assert D.app('test', '-e', target, check=False).returncode == 1
    saves = {}
    for slot in (0, 999):
        source = GAME + '/.lsx4-savedata/GoW_SoS' + str(slot) + '.dat'
        data = D.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', source).stdout
        digest = hashlib.sha256(data).hexdigest()
        assert D.digest(source) == digest
        (ROOT / ('source-save-' + str(slot) + '.dat')).write_bytes(data)
        directory = target + '/GOWSOSSAVE' + str(slot)
        D.app('mkdir', '-p', directory)
        destination = directory + '/GoW_SoS' + str(slot) + '.dat'
        assert D.digest(destination) is None
        D.app('cp', source, destination)
        assert D.digest(destination) == digest
        saves[source] = dict(sha256=digest, copy=destination)
    ET.SubElement(tree, 'int', {'name': KEY, 'value': '1'})
    candidate = ET.tostring(tree, encoding='utf-8', xml_declaration=True)
    (ROOT / 'settings-reference.xml').write_bytes(candidate)
    assert prefs() == before
    temporary = PREFS + '.reference-trial-20261029'
    assert D.digest(temporary) is None
    D.script('umask 077; set -C; toybox base64 -d > ' + temporary, data=base64.b64encode(candidate))
    assert D.digest(temporary) == hashlib.sha256(candidate).hexdigest()
    D.app('mv', temporary, PREFS)
    assert prefs() == candidate
    save(dict(status='prepared', apk=APK, changedKey=KEY, saves=saves,
              referenceDriver='System', referenceResolution=1000, referenceAsyncShaders=True))
    print('Prepared exact private candidate, one temporary per-title key, isolated unchanged save copies')


def launch():
    idle(); s = state(); assert s['status'] in ('prepared', 'closed')
    assert prefs() == (ROOT / 'settings-reference.xml').read_bytes()
    if 'pid' in s:
        old = {k: s[k] for k in ('pid', 'start', 'logStart', 'apk')}
        old['apk'] = s.get('runApk', s['apk'])
        s.setdefault('closedRuns', []).append(old)
    s['logStart'] = D.script("date '+%m-%d %H:%M:%S.000'").stdout.decode().strip()
    path = s.get('gamePath', '/data/user/0/app.lsx4.android/' + GAME + '/eboot.bin')
    assert path in ('/data/user/0/app.lsx4.android/' + GAME + '/eboot.bin',
                    '/storage/emulated/0/Emulation/PS4/games/PPSA28997/eboot.bin')
    result = D.call('shell', 'am', 'start', '-f', '0x34000000', '-n', 'app.lsx4.android/.MainActivity',
                    '--ez', 'autoload_existing_runtime', 'true', '--ez', 'autoinit_runtime', 'true',
                    '--es', 'game_platform', 'ps5', '--es', 'settings_game_title_id', 'PPSA28997',
                    '--es', 'launch_game_path', path, '--es', 'scan_game_path', path,
                    '--ez', 'fullscreen_render', 'true')
    with (ROOT / ('launch' + str(len(s.get('closedRuns', []))) + '.txt')).open('xb') as record:
        record.write(result.stdout + result.stderr)
    pid = ''
    for _ in range(40):
        pid = D.call('shell', 'pidof', PROCESS, check=False).stdout.decode().strip()
        if pid: break
        time.sleep(.25)
    assert pid.isdigit(), 'Reference did not start; inspect focused UI and launch evidence'
    s.update(pid=int(pid), start=D.app('cat', f'/proc/{pid}/stat').stdout.decode().rsplit(') ', 1)[1].split()[19], status='launched', runApk=APK)
    save(s)
    print(json.dumps(s))


def accept_ui_update():
    idle(); s = state(); assert s['status'] == 'closed'
    assert s['apk'] == 'c3f8bb101373a6e309289399122cb5f76613dd12861fdb27ea2315289c375c6f'
    assert prefs() == (ROOT / 'settings-reference.xml').read_bytes()
    s['runApk'] = s['apk']
    s.setdefault('uiUpdates', []).append({'before': s['apk'], 'after': APK,
            'reason': 'Private-only normal storage permission declaration for complete original game; no startup permission request'})
    s['apk'] = APK
    save(s); print('Private full-source manifest accepted; executor cores unchanged')


def seed_checkpoint():
    idle(); s = state(); assert s['status'] == 'closed'
    root = 'files/ps5-reference/v003/user/_SaveData/PPSA28997'
    slot = root + '/GOWSOSSAVE0'
    assert D.app('test', '-e', slot, check=False).returncode == 1
    metadata = root + '/GOWSOSSAVE999/sce_sys'
    assert D.app('test', '-d', metadata, check=False).returncode == 0
    source = GAME + '/.lsx4-savedata/GoW_SoS0.dat'
    assert D.digest(source) == s['saves'][source]['sha256']
    D.app('mkdir', slot)
    D.app('cp', '-R', metadata, slot + '/sce_sys')
    D.app('cp', source, slot + '/GoW_SoS0.dat')
    assert D.digest(slot + '/GoW_SoS0.dat') == s['saves'][source]['sha256']
    s['seededCheckpoint'] = dict(contentSha256=D.digest(source),
            nativeMetadataCopiedFrom=metadata, sourceUntouched=True,
            note='Only isolated slot0 populated; native-generated default container metadata, unchanged game-native save content')
    save(s); print('Unchanged slot0 copied into isolated native-initialized container, original source untouched')


def restore_source_game_state():
    idle(); s = state(); assert s['status'] == 'closed'
    assert s.get('seededCheckpoint') and 'reseededNativeContainers' not in s
    receipts = {}
    for slot in (0, 999):
        source = GAME + '/.lsx4-savedata/GoW_SoS' + str(slot) + '.dat'
        expected = s['saves'][source]['sha256']
        assert D.digest(source) == expected
        target = 'files/ps5-reference/v003/user/_SaveData/PPSA28997/GOWSOSSAVE' + str(slot) + '/GoW_SoS' + str(slot) + '.dat'
        backup = target + '.before-source-state-control'
        assert D.digest(backup) is None
        previous = D.digest(target)
        assert previous is not None
        D.app('cp', target, backup)
        assert D.digest(backup) == previous
        D.app('cp', source, target)
        assert D.digest(target) == expected
        receipts[target] = dict(before=previous, after=expected, backup=backup,
                nativeMetadataRetained=True, sourceUntouched=True)
    s['reseededNativeContainers'] = receipts
    save(s); print('Both original game-native slot and global state copied into isolated native containers; originals untouched')


def native_global_profile():
    idle(); s = state(); assert s['status'] == 'closed'
    path = 'files/ps5-reference/v003/user/_SaveData/PPSA28997/GOWSOSSAVE999/GoW_SoS999.dat'
    native = path + '.before-source-state-control'
    expected = s['reseededNativeContainers'][path]['before']
    assert D.digest(native) == expected
    backup = path + '.before-native-profile-control'
    assert D.digest(backup) is None
    previous = D.digest(path)
    D.app('cp', path, backup)
    assert D.digest(backup) == previous
    D.app('cp', native, path)
    assert D.digest(path) == expected
    s['nativeGlobalProfileControl'] = dict(before=previous, after=expected, backup=backup,
            originalLsx4SaveUntouched=True, resolutionIndex=0,
            note='Use the native-created global settings, not the LSX4 global file (different resolutionIndex and apparent trailing JSON data). Slot0 game save remains unchanged.')
    save(s); print('Native reference global profile restored in its private test copy only')


def park_incomplete_save_containers():
    idle(); s = state(); assert s['status'] == 'closed'
    source = 'files/ps5-reference/v003/user/_SaveData'
    parked = source + '.missing-metadata-control-20261029'
    assert D.app('test', '-e', parked, check=False).returncode == 1
    assert D.app('test', '-d', source, check=False).returncode == 0
    for directory in ('GOWSOSSAVE0', 'GOWSOSSAVE999'):
        assert D.app('test', '-e', source + '/PPSA28997/' + directory + '/sce_sys', check=False).returncode == 1


    D.app('mv', source, parked)
    s['parkedIncompleteSaveContainers'] = parked

    if s.get('closedRuns', [{}])[0].get('pid') == 16445:
        s['closedRuns'][0]['apk'] = s['previousApk']
        s['receiptCorrection'] = 'First canonical-path-rejected run belonged to previousApk; native core was never initialized there.'
    save(s)
    print('Parked only this test save copy, original LSX4 and official saves untouched')


def full_source_access():
    idle(); s = state(); assert s['status'] == 'closed' and 'accessLease' not in s
    uid = D.text('shell', 'cmd', 'appops', 'get', '--uid', 'app.lsx4.android', 'MANAGE_EXTERNAL_STORAGE')
    package = D.text('shell', 'cmd', 'appops', 'get', 'app.lsx4.android', 'MANAGE_EXTERNAL_STORAGE')
    assert uid.startswith('MANAGE_EXTERNAL_STORAGE: default;')
    assert package.startswith('MANAGE_EXTERNAL_STORAGE: default;')
    s['accessLease'] = dict(uidBefore='default', packageBefore='default', status='preparing',
                            authorization='Human approved temporary app.lsx4.android access for tests, restore afterwards')
    save(s)
    D.call('shell', 'cmd', 'appops', 'set', '--user', '0', 'app.lsx4.android', 'MANAGE_EXTERNAL_STORAGE', 'allow')
    D.call('shell', 'cmd', 'appops', 'set', '--uid', 'app.lsx4.android', 'MANAGE_EXTERNAL_STORAGE', 'allow')
    path = '/storage/emulated/0/Emulation/PS4/games/PPSA28997/eboot.bin'
    original = D.text('shell', 'sha256sum', path).split()[0]
    assert original == D.digest(GAME + '/eboot.bin')
    s['accessLease']['status'] = 'active'
    s['gamePath'] = path
    s['sameExecutableSha256'] = original
    save(s)
    print('Temporary normal storage app-op lease recorded; full original source selected, eboot hash identical')


def owned(require_core=True):
    pins(); s = state(); pid = str(s['pid'])
    assert D.text('shell', 'pidof', PROCESS) == pid
    assert D.app('cat', f'/proc/{pid}/stat').stdout.decode().rsplit(') ', 1)[1].split()[19] == s['start']
    assert D.app('cat', f'/proc/{pid}/cmdline').stdout.split(b'\0')[0] == PROCESS.encode()
    maps = D.app('cat', f'/proc/{pid}/maps').stdout.decode()
    assert 'liblsx4_' not in maps and 'libFEXCore.so' not in maps
    if require_core:
        assert '/ps5-reference/v003/native-' in maps and ('/' + REFERENCE_CORE) in maps
        cxx = [n for n in maps.splitlines() if 'libc++_shared.so' in n]
        assert cxx and all('/ps5-reference/v003/native-' in n for n in cxx)
    return s, maps


def snapshot(label):
    assert label.isalnum()
    s, maps = owned(False)
    focus = D.text('shell', 'dumpsys', 'window')
    assert any('mCurrentFocus=' in n and 'app.lsx4.android' in n for n in focus.splitlines())
    for suffix, data in (('screen.png', D.call('exec-out', 'screencap', '-p').stdout),
                         ('maps.txt', maps.encode()),
                         ('logcat.txt', D.call('logcat', '-d', '--pid', str(s['pid']), '-T', s['logStart']).stdout),
                         ('thermal.txt', D.call('shell', 'dumpsys', 'thermalservice').stdout)):
        with (ROOT / (label + '-' + suffix)).open('xb') as output: output.write(data)
    print('Captured owned reference', label)


def threads():
    s, _ = owned()
    command = 'for t in /proc/' + str(s['pid']) + '/task/*; do printf "%s " "${t##*/}"; '
    command += 'cat "$t/comm" | tr "\\n" " "; cat "$t/wchan"; printf "\\n"; done'
    data = D.script(command).stdout
    with (ROOT / ('threads-' + str(time.time_ns()) + '.txt')).open('xb') as output: output.write(data)
    print(data.decode())


def inventory():
    owned()
    paths = {'private': '/data/user/0/app.lsx4.android/' + GAME,
             'original': '/storage/emulated/0/Emulation/PS4/games/PPSA28997'}
    result = {}
    for label, path in paths.items():
        command = 'find ' + shlex.quote(path) + " -type f -exec stat -c '%s %n' {} +"
        raw = (D.script(command) if label == 'private' else
               D.call('shell', 'sh', '-c', shlex.quote(command))).stdout
        (ROOT / ('inventory-' + label + '.txt')).write_bytes(raw)
        items = {}
        for line in raw.decode().splitlines():
            size, name = line.split(' ', 1)
            relative = name.removeprefix(path + '/')
            if any(p.startswith(('.lsx4', '_SaveData', '_PipelineCache', '_Log')) for p in relative.split('/')):
                continue
            items[relative] = int(size)
        result[label] = items
    diff = {name: [result['private'].get(name), result['original'].get(name)]
            for name in set(result['private']) | set(result['original'])
            if result['private'].get(name) != result['original'].get(name)}
    report = {'counts': {k: len(v) for k, v in result.items()}, 'differentSizesOrNames': diff}
    (ROOT/'inventory-comparison.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


def close():
    s, _ = owned(False)
    D.app('kill', '-15', str(s['pid']))
    for _ in range(40):
        if not D.call('shell', 'pidof', PROCESS, check=False).stdout.strip():
            s['status'] = 'closed'; save(s); print('Exact owned reference closed'); return
        time.sleep(.25)


    current, _ = owned(False)
    assert (current['pid'], current['start']) == (s['pid'], s['start'])
    D.app('kill', '-9', str(s['pid']))
    for _ in range(40):
        if not D.call('shell', 'pidof', PROCESS, check=False).stdout.strip():
            s['status'] = 'closed'; s['closeRequiredOwnSigkill'] = True
            save(s); print('Exact owned reference ended after SIGTERM grace interval'); return
        time.sleep(.25)
    raise RuntimeError('Reference process did not exit after exact-owned cleanup')


def deadline(seconds):
    assert 1 <= seconds <= 600
    initial, _ = owned(False)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            current = state()
            assert current['pid'] == initial['pid'] and current['start'] == initial['start']
            pid = str(initial['pid'])
            assert D.text('shell', 'pidof', PROCESS) == pid
            assert D.app('cat', f'/proc/{pid}/stat').stdout.decode().rsplit(') ', 1)[1].split()[19] == initial['start']
            assert D.app('cat', f'/proc/{pid}/cmdline').stdout.split(b'\0')[0] == PROCESS.encode()
        except (AssertionError, subprocess.CalledProcessError): return
        time.sleep(min(4, max(0, end-time.monotonic())))
    close()


def restore():
    idle(); s = state(); assert s['status'] == 'closed'
    assert prefs() == (ROOT/'settings-reference.xml').read_bytes()
    before = (ROOT/'settings-before.xml').read_bytes()
    D.call('shell', 'am', 'force-stop', 'app.lsx4.android')
    temporary = PREFS + '.reference-restore-20261029'
    assert D.digest(temporary) is None
    D.script('umask 077; set -C; toybox base64 -d > ' + temporary, data=base64.b64encode(before))
    assert D.digest(temporary) == hashlib.sha256(before).hexdigest()
    D.app('mv', temporary, PREFS)
    assert prefs() == before
    for source, saved in s['saves'].items(): assert D.digest(source) == saved['sha256']
    if s.get('accessLease', {}).get('status') == 'active':
        D.call('shell', 'cmd', 'appops', 'set', '--user', '0', 'app.lsx4.android', 'MANAGE_EXTERNAL_STORAGE', s['accessLease']['packageBefore'])
        D.call('shell', 'cmd', 'appops', 'set', '--uid', 'app.lsx4.android', 'MANAGE_EXTERNAL_STORAGE', s['accessLease']['uidBefore'])
        assert D.text('shell', 'cmd', 'appops', 'get', '--uid', 'app.lsx4.android', 'MANAGE_EXTERNAL_STORAGE').startswith('MANAGE_EXTERNAL_STORAGE: default;')
        s['accessLease']['status'] = 'restored'
    s['status'] = 'restored'; save(s); print('Exact original settings and source saves verified')


if __name__ == '__main__':
    command = sys.argv[1]
    if command == 'snapshot': snapshot(sys.argv[2])
    elif command == 'deadline': deadline(int(sys.argv[2]))
    else: {'prepare': prepare, 'launch': launch, 'close': close, 'restore': restore, 'threads': threads, 'accept-ui-update': accept_ui_update,
           'park-incomplete-saves': park_incomplete_save_containers, 'inventory': inventory,
           'full-source-access': full_source_access,
           'seed-checkpoint': seed_checkpoint,
           'restore-source-game-state': restore_source_game_state,
           'native-global-profile': native_global_profile,
           'owned': lambda: print(owned()[0])}[command]()

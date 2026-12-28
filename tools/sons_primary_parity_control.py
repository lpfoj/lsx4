"""Reversible full-resource control of LSX4's OWN PS5 implementation.

No reference runtime, code import, APK install, user-save edit or primary-core
replacement. The fixture owns its saves and small game files. Only immutable
Media resources resolve to the complete original folder through a recorded link.
"""
import base64
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import ps5_reference_device as existing
try:
    from android_game_process_guard import assert_device_games_idle
except ModuleNotFoundError:
    from tools.android_game_process_guard import assert_device_games_idle

D = existing.D
ROOT = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-primary-parity-20261029')
REMOTE = 'files/sons-full-parity-20261029/PPSA28997'
SOURCE = '/storage/emulated/0/Emulation/PS4/games/PPSA28997'
GAME = '/data/user/0/app.lsx4.android/' + REMOTE + '/eboot.bin'
PROCESS = 'app.lsx4.android:game'
PREFS = existing.PREFS
RUNTIME = 'files/runtime/liblsx4_executor_ps5_android.so'
SHA = 'b26fd2f68412a14a4fa5bb16c3c2a96c1fcbe2fba536f9928f8e7b91bc6f3cab'
CANDIDATE = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-sons-r64-20261028')
SCALE_TRIALS = {2: 'renderScaleHalfTrial', 3: 'renderScaleThirdTrial',
                6: 'renderScaleSixthTrial'}
TRIAL_KEYS = ('geometryTrial', 'patternTrial', 'deferredWatchTrial',
              'beginWatchTrial', 'aprLocalReadTrial', 'allocationCapacityTrial',
              'imageBackingTrial', 'directDepthStagingTrial',
              'stageAccountingTrial', 'frameQueueTrial', 'addressWaitTrial',
              'shaderReuseAuditTrial', 'vertexProgramIdentityTrial',
              'hleInflightAuditTrial', 'hleCountsAuditTrial',
              'agcHleDispatchTrial', 'copyPollAmortizationTrial',
              'immutableShaderArtifactTrial', 'hostInputReadDependenciesTrial',
              'cachedHostReadTrial', 'frameBufferRecyclerTrial', 'readonlyAllocationTrial',
              'mutexLookupCacheTrial', 'inertDepthContinuityTrial', 'inactiveColorContinuityTrial',
              'scalarTsoTrial', *SCALE_TRIALS.values())
RECOVERY_STATE = Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/primary-control-recovery-state.json')
RECOVERY_CANDIDATE=RECOVERY_STATE.with_name('settings-candidate-recovery.xml')


def _atomic_bytes(path, data):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='wb',prefix='state-publish-',suffix='.json.partial',
                                         dir=path.parent,delete=False) as stream:
            temporary=Path(stream.name)
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
    except BaseException:
        if temporary is not None and temporary.exists():temporary.unlink()
        raise


def _atomic_json(path,value):
    _atomic_bytes(path,json.dumps(value,indent=2).encode('utf-8'))


def candidate_preferences_path():
    if RECOVERY_CANDIDATE.exists():
        _recovery_envelope()
        return RECOVERY_CANDIDATE
    return ROOT/'settings-candidate.xml'


def _recovery_envelope():
    envelope=json.loads(RECOVERY_STATE.read_text())
    primary=ROOT/'state.json'
    assert envelope['primaryPath']==str(primary)
    actual=hashlib.sha256(primary.read_bytes()).hexdigest()
    consolidated=hashlib.sha256(json.dumps(envelope['state'],indent=2).encode('utf-8')).hexdigest()
    assert actual in (envelope['primarySha256'],consolidated), \
        'Primary control changed after fallback publication; never guess authority'
    return envelope


def consolidate_recovery():
    """After space returns, finish the exact journal without losing its audit."""
    assert RECOVERY_STATE.is_file()
    envelope=_recovery_envelope();value=envelope['state']
    assert value['status']=='restored'
    idle()
    assert existing.prefs()==(ROOT/'settings-before.xml').read_bytes()
    archived=RECOVERY_STATE.with_name('primary-control-recovery-completed-'+str(value['pid'])+'.json')
    archived_candidate=RECOVERY_CANDIDATE.with_name('settings-candidate-recovered-'+str(value['pid'])+'.xml')
    assert not archived.exists() and not archived_candidate.exists()
    if RECOVERY_CANDIDATE.exists():
        candidate=RECOVERY_CANDIDATE.read_bytes()
        _atomic_bytes(ROOT/'settings-candidate.xml',candidate)
        assert (ROOT/'settings-candidate.xml').read_bytes()==candidate
    _atomic_json(ROOT/'state.json',value)
    assert json.loads((ROOT/'state.json').read_text())==value
    if RECOVERY_CANDIDATE.exists():os.replace(RECOVERY_CANDIDATE,archived_candidate)
    os.replace(RECOVERY_STATE,archived)
    assert state()==value
    print('Recovery consolidated atomically; completed independent journal retained',flush=True)


def save(value):


    primary=ROOT/'state.json'
    if RECOVERY_STATE.exists():
        envelope=_recovery_envelope()
        envelope['state']=value
        _atomic_json(RECOVERY_STATE,envelope)
        return
    try:
        _atomic_json(primary,value)
    except OSError as error:
        if error.errno!=errno.ENOSPC or not primary.is_file():raise



        envelope=dict(primaryPath=str(primary),primarySha256=hashlib.sha256(primary.read_bytes()).hexdigest(),
                      reason='System-volume ENOSPC during exact-owner restoration',state=value)
        _atomic_json(RECOVERY_STATE,envelope)
        print('Control recovery journal published on D; original receipt preserved',flush=True)


def state():
    if RECOVERY_STATE.exists():return _recovery_envelope()['state']
    return json.loads((ROOT / 'state.json').read_text())


def pins():
    D.apk(existing.APK)
    assert D.digest('files/runtime/liblsx4_executor_android.so') == '7ab6c0ff222ece0635da6705e6faf8748cef6dcf40e277456fb8333a919c0288'
    expected = state()['primaryCore'] if (ROOT / 'state.json').exists() else SHA
    assert D.digest(RUNTIME) == expected


def idle():
    pins()
    assert_device_games_idle(D)
    for process in (PROCESS, existing.PROCESS):
        assert not D.call('shell', 'pidof', process, check=False).stdout.strip(), process
    assert existing.state()['status'] == 'restored'


def access(mode):
    assert mode in ('default', 'allow')
    for flags in (('--user', '0'), ('--uid',)):
        D.call('shell', 'cmd', 'appops', 'set', *flags,
               'app.lsx4.android', 'MANAGE_EXTERNAL_STORAGE', mode)
    for flags in ((), ('--uid',)):
        result = D.text('shell', 'cmd', 'appops', 'get', *flags,
                        'app.lsx4.android', 'MANAGE_EXTERNAL_STORAGE')
        actual = re.search(r'^MANAGE_EXTERNAL_STORAGE: (\w+)(?:;|$)', result, re.M)
        assert actual and actual[1] == mode, result


def publish(expected, replacement):
    idle()
    assert existing.prefs() == expected
    temporary = PREFS + '.primary-parity-20261029'
    assert D.digest(temporary) is None
    D.script('umask 077; set -C; toybox base64 -d > ' + temporary,
             data=base64.b64encode(replacement))
    assert D.digest(temporary) == hashlib.sha256(replacement).hexdigest()
    assert existing.prefs() == expected
    D.app('mv', temporary, PREFS)
    assert existing.prefs() == replacement


def prepare():
    idle()
    assert not ROOT.exists()
    assert D.app('test', '-e', REMOTE, check=False).returncode == 1
    assert existing.prefs() == (existing.ROOT / 'settings-before.xml').read_bytes()
    for flags in ((), ('--uid',)):
        assert D.text('shell', 'cmd', 'appops', 'get', *flags,
                      'app.lsx4.android', 'MANAGE_EXTERNAL_STORAGE').startswith(
                          'MANAGE_EXTERNAL_STORAGE: default;')
    D.call('shell', 'am', 'force-stop', 'app.lsx4.android')
    before = existing.prefs()
    ROOT.mkdir()
    (ROOT / 'settings-before.xml').write_bytes(before)
    tree = ET.fromstring(before)
    changes = {
        'ps5_implementation_v1': ('int', '0'),
        'res_mode': ('int', '0'),
        'upscaled_output_res_mode': ('int', '0'),
        'upscaler_mode': ('int', '0'),
        'fsr_enabled': ('boolean', 'false'),
        'managed_vulkan_driver_selection_v2': ('string', 'system'),
    }
    for key, (kind, value) in changes.items():
        name = 'game.profile.PPSA28997.' + key
        for node in list(tree):
            if node.get('name') == name:
                tree.remove(node)
        node = ET.SubElement(tree, kind, {'name': name})
        if kind == 'string':
            node.text = value
        else:
            node.set('value', value)
    candidate = ET.tostring(tree, encoding='utf-8', xml_declaration=True)
    (ROOT / 'settings-candidate.xml').write_bytes(candidate)
    save(dict(status='preparing', apk=existing.APK, primaryCore=SHA,
              accessBefore='default', accessLease='preparing',
              changedTitleKeys=list(changes), gamePath=GAME,
              sourcePath=SOURCE, fixture=REMOTE,
              nativeGlobalProfileSha256='83ef941abbb63c4545da658be2dee2c9ebcf69210ea04f9ea6b7a7fc620f5ac1',
              gameSaveSha256='a85fca83879d98d8eead54092816c71c25d85e9bd0bfa45be0981eb87a07881c',
              authorization='Previously authorized temporary private test-app access; restore both modes'))
    access('allow')
    s = state(); s['accessLease'] = 'active'; save(s)
    populate_fixture()


def populate_fixture():
    idle(); s = state()
    assert s['status'] == 'preparing' and s['accessLease'] == 'active'
    before = (ROOT / 'settings-before.xml').read_bytes()
    candidate = candidate_preferences_path().read_bytes()
    assert existing.prefs() == before
    assert D.app('test', '-e', REMOTE, check=False).returncode == 1
    D.app('mkdir', '-p', REMOTE)

    for name in ('eboot.bin', 'ampr_emu.index', 'fakelib', 'sce_module', 'sce_sys'):



        D.app('cp', '-R', existing.GAME + '/' + name, REMOTE + '/' + name)
    verified = {}
    prefix = SOURCE + '/'
    for line in (existing.ROOT / 'inventory-original.txt').read_text().splitlines():
        _, path = line.split(' ', 1)
        relative = path.removeprefix(prefix)
        if relative.split('/')[0] not in ('eboot.bin', 'ampr_emu.index', 'fakelib', 'sce_module', 'sce_sys'):
            continue
        original = D.text('shell', 'sha256sum', path).split()[0]
        assert D.digest(REMOTE + '/' + relative) == original
        verified[relative] = original
    assert 'eboot.bin' in verified and len(verified) >= 5
    (ROOT / 'copied-small-file-hashes.json').write_text(json.dumps(verified, indent=2), encoding='utf-8')
    D.app('ln', '-s', SOURCE + '/Media', REMOTE + '/Media')
    assert D.app('readlink', REMOTE + '/Media').stdout.decode().strip() == SOURCE + '/Media'
    assert D.digest(REMOTE + '/eboot.bin') == existing.state()['sameExecutableSha256']
    saves = REMOTE + '/.lsx4-savedata'
    D.app('mkdir', saves)
    sources = {
        'GoW_SoS0.dat': existing.GAME + '/.lsx4-savedata/GoW_SoS0.dat',
        'GoW_SoS999.dat': 'files/ps5-reference/v003/user/_SaveData/PPSA28997/GOWSOSSAVE999/GoW_SoS999.dat.before-source-state-control',
    }
    hashes = {'GoW_SoS0.dat': s['gameSaveSha256'], 'GoW_SoS999.dat': s['nativeGlobalProfileSha256']}
    for name, source in sources.items():
        assert D.digest(source) == hashes[name]
        D.app('cp', source, saves + '/' + name)
        assert D.digest(saves + '/' + name) == hashes[name]


    assert D.digest(RUNTIME) == s['primaryCore']
    D.app('touch', RUNTIME)
    publish(before, candidate)
    s['status'] = 'prepared'; save(s)
    print('Own LSX4 full-resource/native-quality fixture prepared, original saves untouched')


def launch():
    idle(); s = state(); assert s['status'] == 'prepared'
    assert existing.prefs() == candidate_preferences_path().read_bytes()
    assert D.digest(RUNTIME) == s['primaryCore']
    s['logStart'] = D.script("date '+%m-%d %H:%M:%S.000'").stdout.decode().strip()
    result = D.call('shell', 'am', 'start', '-f', '0x34000000', '-n',
                    'app.lsx4.android/.MainActivity', '--ez', 'autoload_existing_runtime', 'true',
                    '--ez', 'autoinit_runtime', 'true', '--es', 'game_platform', 'ps5',
                    '--es', 'settings_game_title_id', 'PPSA28997', '--es', 'launch_game_path', GAME,
                    '--es', 'scan_game_path', GAME, '--ez', 'fullscreen_render', 'true',
                    '--ez', 'embedded_aarch64_jit_backend', 'true', '--ei', 'ps5_guest_cpu_backend', str(s.get('cpuBackend', 1)),
                    '--ei', 'render_resolution_mode', '0', '--ei', 'upscaler_mode', '0',
                    '--ei', 'scene_render_scale', '0')
    with (ROOT / ('launch-' + str(time.time_ns()) + '.txt')).open('xb') as output:
        output.write(result.stdout + result.stderr)
    for _ in range(40):
        pid = D.call('shell', 'pidof', PROCESS, check=False).stdout.decode().strip()
        if pid:
            break
        time.sleep(.25)
    assert pid.isdigit(), 'Inspect normal focused UI; no fallback or security bypass'
    s.update(pid=int(pid), start=D.app('cat', f'/proc/{pid}/stat').stdout.decode().rsplit(') ', 1)[1].split()[19],
             inode=D.app('stat', '-c', '%i', RUNTIME).stdout.decode().strip(), status='launched')
    save(s)
    print(json.dumps({key: s[key] for key in ('status', 'pid', 'start', 'logStart')}))


def owned():
    pins(); s = state(); pid = str(s['pid'])
    assert D.text('shell', 'pidof', PROCESS) == pid
    assert D.app('cat', f'/proc/{pid}/stat').stdout.decode().rsplit(') ', 1)[1].split()[19] == s['start']
    assert D.app('cat', f'/proc/{pid}/cmdline').stdout.split(b'\0')[0] == PROCESS.encode()
    maps = D.app('cat', f'/proc/{pid}/maps').stdout.decode()
    assert any('r-xp' in row and row.split()[4] == s['inode'] and RUNTIME in row for row in maps.splitlines())
    assert existing.REFERENCE_CORE not in maps
    return s, maps


def activate(tag='r64'):
    previous = {
        'r64': SHA,
        'r65': 'a5f9df5d943af6770c67c43bcac34c37382a956c243cc1c4346415f46b29bc22',
        'r66': 'c8699d0ce4eeaad3f1db499156f50bfc05ef133cb1532cf3881a2d467abd5574',
        'r67': 'cf9e7ffb4d1ce8f7f9ed2031cda31b244df292bbbc7592d1752a12e6b7842a5d',
        'r68': '84d6a96f652432edc25f0b5e266a502a1abc90198371aa3168ae19c137956ead',
        'r69': '3773b6d589d5b151b0d8a483b9113974f18d6e165eef72dfdf4009150703314b',
        'r70': '1d1bff6fbb2b60b66578dc97c06fee418a70807f158cf81d2cff3e00242671a1',
        'r71': '802eb5545b074540a520893e9bcc4dbf5d5681c70c00954c74bf292400d9a6c5',
        'r72': '65fc33b0b1b2d0c10098dbe496d9788f6cdaededcde2731433374eaf88e69206',
        'r73': 'c30bf7b4eb92e214e02ef683538b2c3f3c37cfc953692bd621e774161e954be3',
        'r74': '87057c3234931beb1511f33aeb870dc1e38e59244ed9f0ad2620e2a1ea3cf583',

        'r75': '87057c3234931beb1511f33aeb870dc1e38e59244ed9f0ad2620e2a1ea3cf583',
        'r76': '5bcb4051b8a696075c35218d56bf8cb2b8c709c95b7de2cd6aa86bc218020494',
        'r77': '94c7c0145493c40434cca6bd7191405361dab42be435094dc35f6d569321315d',
        'r78': '4b0f89832fc853f09b32b5fbcc044dc4d460e3499434d6736115df2cb43737ee',
        'r79': '4e1d4ae6f5f2069176e99db662d5a85f63bd5759ede2c30370ce052d875ec6ff',
        'r80': 'f1adffc86a8ee8b21a972ea506bf2cabfafc8aa3d5f23a784a5941c842c9f724',
        'r81': 'c03bfa76d7aa221a080e0986ea8cf5b9ca06bcf26c1b010b6f4382451b4d680a',
        'r82': '45d789b64e224bc35df41c06b491b08f3f06f2bcff48784aa2b953158dfe15bf',
        'r83': '83e0039dad38e66cee6cc7aa0807e046cd5d01e3b0c3f1b705aabc7d93c93eb0',
        'r84': '3910dcdd97516b4bb59542541c0f6bec9b0999042adfdb9ce58a0eeabe7025f0',
        'r85': 'd5cd63ba4e15715e9f0c1c9f9d7a031d649d4f9dec0b0e1cffcc21c2080e4976',
        'r86': 'da2ee9225aadbb0e1170ef81d8e7e7150f9ff7027225023114f83dc94e5dce9c',
        'r87': '2116b7c03b62b7bf221142ca2246d57583850927eec3c5382c2b100d3746a5d9',


        'r88': '2116b7c03b62b7bf221142ca2246d57583850927eec3c5382c2b100d3746a5d9',
        'r89': 'c4e9f4f848058209ae056f017e4f00aa199e83c828dbb6eb8b092c485a2ef29f',
        'r90': 'bfd628af4de412d38a4f7b330342b680f4a23dc6fa2c11ef0d172e26ca7765bf',
        'r91': '1d1c79575972406fa9ad24e659fc1ee72a5c71e7c134e16d1351c2e680058d23',
        'r92': 'fad888abf02b4566e9635403b84391f082e4d230188e43f5f4555a6e50a3a5fe',
        'r93': '6a24f518fd38b82602ab363382ad56f565a1f2db68c7922916297626bcbfb42a',
        'r94': 'e2e7fc20c88d874a1af9149037c65cba39dc807cff03223265b9d93df6b688d9',
        'r95': '4b1a68ab3c65902ea5f50c6d0bab73fc404da2321cd0f873af778d19599c71ca',
        'r96': 'dfd9007cdd921918a8ed2f39532194c22e05e784c27c0f794040acfdf2feeadb',
        'r97': '67e51f8b6509955275086c7bf8470ae79cad40885f564693bbc829dc3352a583',
        'r98': '6a8025d56cff7588f2a9b6e5363d51e60630b0e113fc6a3bd8a2ba9d575cf229',
        'r99': '7cd3af485993d551c15c5fc9ae4c71cf24557927f680549f9f521647ce8bcb80',
        'r100': 'd20793a45fe19b45b45d884a6403f7eb3c718592bdfc0dc551a05a4c42e67570',
        'r101': 'd0cc519b51dd301dd72e251e00b281e9b0b7e429a6ef3ad72c246585aaff2f50',
        'r102': 'd99985dbabb8c5a3be9d098d51b2301fffb6e32a0fa8cf41e011b5ea2242b800',
        'r103': 'd359d797e949558fdbd59606f0033318ff60394df8e1b7e2c85204619863c357',
        'r104': '75b9640bce3b23031a4b265ec3c434400743a7bcd2c1b21ece9de486dce6704c',
        'r105': '6b6e4893afc02d66098dd70cf9f0b678d4e2f12020d4a31112fd1a838a628a63',
        'r106': '6c988abc6d05b5423126be360fed546000d9fa2cc895c6dccc5c7c5e4f567551',
        'r107': 'c79906b53895a0c07d5a9551657c2bc670b81b62a134e4d56fb5945425342e6c',
        'r108': '5330a60bd8ab2d984b282a100f49a46995aa4edf4d1bd96bda557b7fc44e1ab8',
        'r109': '8b05e37ed7ffa53d87e713fdecac9b6e6cec052005eb37c06d976fabe352557f',
        'r110': '77e74c94750a4a55a299500c95a0fde6448ab8889ff4a87883a4a929c1581818',
        'r111': '50efa085abe29717c93f5c3b7121f9f4a82c8f8a02acd320a7a10ec6f4838c03',
        'r112': '0fe3e75f4e5cfd248ad127c0e2c2af59d4c18ac6647f4842f5e7b452317e63b4',
        'r113': '624eac9dbca9668898317af7f306ad39ac11debfcfaac773e0cf9348b8241208',
        'r114': '43bdfe6ca2c2c1c6a5566bb54f38801280abb10a6278734e9f85fe057405528e',
        'r115': 'f2ef4799938b1c7e93818f47a2f2ba81c0a1f956bb5de33cedd95f6b2b873c04',
        'r116': '00fbac8e6ec93832dffa6da9ffff0f9a7f44850c8e84b8ecdc89c6c7a3c2f96f',
        'r117': 'ce4a5cc28f259b54c7c1a832954e620000409ec97cec02621cd9c86f0b662d45',
        'r118': 'f945867a89bd5bc893030d87d4fb4a8306ca68741008359c07acb8b0617638a8',
        'r119': '35a799167591378769c18694de1575ed033f8317e2a7512c3c00c36d03a181a4',
        'r120': '8e22251b0d12b2bcdda24c94389d382075429b596021538562362146a72b43b0',
        'r121': '366fbda5cd2032dc7d8c909fb7e221d2b90d23b6f841ded1a5d2474becd76c8c',
        'r122': 'fb4b0d2f1e46fe8af9d6d5f2e8588213866b47b1e4b4b1d250d76b36b8f7d953',
        'r123': 'fb4b0d2f1e46fe8af9d6d5f2e8588213866b47b1e4b4b1d250d76b36b8f7d953',
        'r124': '7c05bd532e5bb1c29c03a904d3e012fcb4abaf59fc19a9a45ccdc8f0a23152e4',
        'r125': '89abe87d2fd1c3d7cf5b6f8e82747d25b2f432d090a5049f4799fb7cd2543519',
        'r126': '5cb0da81f47bc1223a3e4c35d43492b8aa88eb1c3f9d9d1e6e47e184818db407',
        'r127': '58e59e07fdab93356d57d2404bbb93dbab34e97b9155d609d559e7a41d589463',
        'r128': 'd792b7bd434ccc46a4a99dd69eead976110d9dd48e4a981ca866a3d7ecb4db14',
        'r129': '7e9cfa4ff7b474861a66f1e524d2d167551cada819c4ca2df5fabaa3116bdc3d',
        'r130': 'c582ab968a8a32ca3fcdc4b234d59394759068888fc15191759088acf861966b',
        'r131': 'c582ab968a8a32ca3fcdc4b234d59394759068888fc15191759088acf861966b',
        'r132': '7064c68335729bb9a530df0a0554e1aae086897858194c6dde5c783446ff765c',
        'r133': '2b3c7272c92758def401a18c1c4cd3215cab56db600d70b04237e1bfb24af3be',
        'r134': '2b3c7272c92758def401a18c1c4cd3215cab56db600d70b04237e1bfb24af3be',
        'r135': '4fdcf1cdb8f29087f513adab0b579549562787e858f692be91ec3a860385ac61',
        'r136': '94151178e6f93b903320a98dc703e4be97ba422030c29f19ebc1bf4cd1d16fa2',
        'r137': 'bf69d4b332c7f5d153405470bdc6c69c99b9c170d7ce721b873a6413c59e57a5',
        'r138': 'd6326d3b192c7e383d38b4957988932929fc1ea4db37e08a5a08770459b60046',
        'r139': 'cb21bbdba7b9cd1bd083c8ec5f178f1d4039ca3de0f6aff5ffe6ab22b6c2f64d',
        'r140': '94fe02d1ce485e6a6d01aefc98e4c8269026be8bcc7637259d21f51a58a91562',
        'r141': '5dbf32b3f01abad86398a163bd03416ff2c6408bde48abfefb4e8b77339dddd6',
        'r142': 'bb9d0d2b71d9bf0e3598454e856ed8e80bb22521e7a1eeb64fbd4aecfdfe7764',
        'r143': 'ecfe2d00df6248a1b31afe49728247c1c812673102c1b9ccbb7673ac45a2100b',
        'r144': 'c48faee559d3e86c4a28d3993cc480eacc460bd200757b950438181196447338',
    }[tag]
    candidate = CANDIDATE.with_name('lsx4-sons-' + tag + '-20261028')
    if tag=='r92':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r92-20261028')
    if tag=='r105':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r105-20261028')
    if tag=='r106':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r106-20261028')
    if tag=='r107':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r107-20261028')
    if tag=='r108':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r108-20261028')
    if tag=='r109':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r109-20261028')
    if tag=='r110':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r110-20261028')
    if tag=='r111':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r111-20261028')
    if tag=='r142':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r142-20261028')
    if tag=='r143':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r143-20261028')
    if tag=='r144':candidate=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/lsx4-sons-r144-20261028')
    idle(); s = state(); assert s['status'] == 'restored' and s['primaryCore'] == previous
    D.call('shell', 'am', 'force-stop', 'app.lsx4.android')
    assert not D.call('shell', 'pidof', 'app.lsx4.android', check=False).stdout.strip()
    receipt = json.loads((candidate / 'verification.json').read_text())
    data = (candidate / 'liblsx4_executor_ps5_android.so').read_bytes()
    assert receipt['sourceFreeze'] and not receipt['apkBuilt'] and not receipt['ps4BuiltOrReplaced']
    assert hashlib.sha256(data).hexdigest() == receipt['ps5']
    assert data[:6] == b'\x7fELF\x02\x01' and int.from_bytes(data[18:20], 'little') == 183
    inputs = json.loads((candidate / 'source-inputs-after.json').read_text())
    repo = Path(__file__).resolve().parents[1]
    assert all(hashlib.sha256((repo / name).read_bytes()).hexdigest() == expected
               for name, expected in inputs.items())
    stage = RUNTIME + '.parity-' + tag + '-staged'
    backup = RUNTIME + '.before-parity-' + tag
    lock = 'files/runtime/ps5-parity-update-20261029.lock'
    assert D.digest(stage) is None and D.digest(backup) is None
    D.app('mkdir', lock)
    try:
        D.script('umask 077; set -C; toybox base64 -d > ' + stage,
                 data=base64.b64encode(data))
        assert D.digest(stage) == receipt['ps5']
        D.app('chmod', '500', stage)
        idle()
        D.app('mv', RUNTIME, backup)
        try:
            D.app('mv', stage, RUNTIME)
        except BaseException:
            D.app('mv', backup, RUNTIME)
            raise
        if 'nativeUpdate' in s:
            s.setdefault('nativeUpdateHistory', []).append(s['nativeUpdate'])
        s['nativeUpdate'] = dict(previous=previous, current=receipt['ps5'], backup=backup,
                                  source=str(candidate), sourceInputs=len(inputs), status='activated-not-gameplay-accepted')
        s['primaryCore'] = receipt['ps5']; save(s)
        pins()
        assert D.digest(backup) == previous
    finally:
        D.app('rmdir', lock)
    print('Own', tag, 'core activated in fresh inode; previous backup retained, APK and PS4 unchanged')


def resume():
    idle(); s = state(); assert s['status'] == 'restored'

    validate_render_scale(s)
    assert existing.prefs() == (ROOT / 'settings-before.xml').read_bytes()
    D.call('shell', 'am', 'force-stop', 'app.lsx4.android')
    access('allow')
    s['accessLease'] = 'active'; save(s)
    publish((ROOT / 'settings-before.xml').read_bytes(), candidate_preferences_path().read_bytes())
    for key in TRIAL_KEYS:
        if key not in s:
            continue
        trial = s[key]
        assert trial['status'] == 'parked'
        assert D.digest(trial['marker']) is None and D.digest(trial['parked']) == trial['sha256']
        if not trial.get('enabled', True):
            continue
        D.app('mv', trial['parked'], trial['marker'])
        trial['status'] = 'active'
    s['status'] = 'prepared'; save(s)
    print('Same reversible full-resource/native-quality control resumed')


def select_host_scheduler(mode, *, reference_cpu_combination=False):
    """Use the existing app OS/Emulator/Performance/Auto preference, reversibly."""
    idle();s=state();assert s['status']=='restored' and mode in range(4)
    assert 'hostSchedulerControl' not in s
    candidate=candidate_preferences_path();before=candidate.read_bytes()
    pattern=rb'(<int name="cpu.game.PPSA28997.scheduler" value=")[0-3]("\s*/>)'
    after,count=re.subn(pattern,lambda m:m[1]+str(mode).encode()+m[2],before)
    assert count==1 and after!=before
    selected_fields=['cpu.game.PPSA28997.scheduler']
    if reference_cpu_combination:
        assert mode==0


        key='cpu.game.PPSA28997.memory_exceptions'
        after,count=re.subn(rb'(<int name="'+key.encode()+rb'" value=")1("\s*/>)',rb'\g<1>0\2',after)
        assert count==1
        assert ET.fromstring(after).find("./int[@name='cpu.game.PPSA28997.icache_accuracy']").get('value')=='0'
        selected_fields.append(key)
    old_tree=ET.fromstring(before);new_tree=ET.fromstring(after)
    old_fields={e.get('name'):ET.tostring(e) for e in old_tree}
    new_fields={e.get('name'):ET.tostring(e) for e in new_tree}
    assert old_fields.keys()==new_fields.keys()
    assert set(k for k in old_fields if old_fields[k]!=new_fields[k])==set(selected_fields)
    profile='files/lsx4-home/runtime-config/android-cpu-tuning-v1.ini'
    raw=D.call('exec-out','run-as','app.lsx4.android','cat',profile).stdout
    assert hashlib.sha256(raw).hexdigest()==D.digest(profile)
    old_mode=int(ET.fromstring(before).find("./int[@name='cpu.game.PPSA28997.scheduler']").get('value'))
    expected,n=re.subn(rb'(?m)^scheduler=[0-3](?=\r?$)',b'scheduler='+str(mode).encode(),raw)
    assert n==1
    if reference_cpu_combination:
        expected,n=re.subn(rb'(?m)^memory_exceptions=1(?=\r?$)',b'memory_exceptions=0',expected)
        assert n==1 and re.search(rb'(?m)^icache_accuracy=0(?=\r?$)',expected)
    suffix = '' if not s.get('hostSchedulerHistory') else '-'+str(len(s['hostSchedulerHistory'])+1)
    backup=ROOT/('settings-before-host-scheduler'+suffix+'.xml');assert not backup.exists()
    backup.write_bytes(before)
    profile_backup=ROOT/('generated-profile-before-host-scheduler'+suffix+'.ini');assert not profile_backup.exists()
    profile_backup.write_bytes(raw)
    s['hostSchedulerControl']=dict(previous=old_mode,selected=mode,profile=profile,
        originalProfileSha256=hashlib.sha256(raw).hexdigest(),selectedProfileSha256=hashlib.sha256(expected).hexdigest(),
        candidateBeforeSha256=hashlib.sha256(before).hexdigest(),candidateSelectedSha256=hashlib.sha256(after).hexdigest(),
        preferenceBackup=str(backup),profileBackup=str(profile_backup),status='selected',
        selectedFields=selected_fields,referenceCpuCombination=reference_cpu_combination)
    save(s);candidate.write_bytes(after)
    print('Temporary selected scheduler',mode,'only; original manual preferences retained')


def prepare_reference_cpu_combination():
    """Exact-title marker, parked after every bounded run by original recovery."""
    idle();s=state();assert s['status']=='restored'
    if 'scalarTsoTrial' in s:
        trial=s['scalarTsoTrial'];assert trial['status']=='parked'
        assert D.digest(trial['marker']) is None and D.digest(trial['parked'])==trial['sha256']
        return
    marker='files/lsx4-home/diag-ps5-scalar-tso-trial-scoped'
    parked=marker+'.off-parity-20261029'
    assert D.digest(marker) is None and D.digest(parked) is None
    data=b'PPSA28997\n'
    D.script('umask 077; set -C; toybox base64 -d > '+parked,data=base64.b64encode(data))
    digest=hashlib.sha256(data).hexdigest();assert D.digest(parked)==digest
    s['scalarTsoTrial']=dict(marker=marker,parked=parked,sha256=digest,status='parked',
        before='absent',onlyTitle='PPSA28997',enabled=True)
    save(s)


def restore_host_scheduler(s):
    control=s.get('hostSchedulerControl')
    if not control:return
    original=Path(control['profileBackup']).read_bytes()
    assert hashlib.sha256(original).hexdigest()==control['originalProfileSha256']
    current=D.digest(control['profile'])
    assert current in (control['originalProfileSha256'],control['selectedProfileSha256'])
    if current!=control['originalProfileSha256']:
        stage=control['profile']+'.host-scheduler-restoration'
        assert D.digest(stage) is None
        D.script('umask 077; set -C; toybox base64 -d > '+stage,data=base64.b64encode(original))
        assert D.digest(stage)==control['originalProfileSha256']
        D.app('mv',stage,control['profile'])
    candidate=candidate_preferences_path()
    current_candidate=candidate.read_bytes()
    if current_candidate:
        assert hashlib.sha256(current_candidate).hexdigest()==control['candidateSelectedSha256']
    else:



        assert RECOVERY_STATE.exists()
        assert existing.prefs()==(ROOT/'settings-before.xml').read_bytes()
        assert D.digest(control['profile'])==control['originalProfileSha256']
    before=Path(control['preferenceBackup']).read_bytes()
    assert hashlib.sha256(before).hexdigest()==control['candidateBeforeSha256']
    try:_atomic_bytes(candidate,before)
    except OSError as error:
        if error.errno!=errno.ENOSPC:raise
        _atomic_bytes(RECOVERY_CANDIDATE,before)
        control['localCandidateRecovery']=str(RECOVERY_CANDIDATE)
    control['status']='restored'
    s.setdefault('hostSchedulerHistory',[]).append(control);del s['hostSchedulerControl']


def native_1080_profile():
    idle(); s = state(); assert s['status'] == 'restored'
    path = REMOTE + '/.lsx4-savedata/GoW_SoS999.dat'
    backup = path + '.before-explicit-1080-control'
    stage = path + '.explicit-1080-staged'
    assert D.digest(path) == s['nativeGlobalProfileSha256']
    assert D.digest(backup) is None and D.digest(stage) is None
    raw = D.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', path).stdout
    old = '"resolutionIndex":0'.encode('utf-32le')
    new = '"resolutionIndex":8'.encode('utf-32le')
    assert raw.count(old) == 1 and old not in raw.replace(old, b'')
    replacement = raw.replace(old, new)
    assert len(replacement) == len(raw) and replacement.replace(new, old) == raw
    D.script('umask 077; set -C; toybox base64 -d > ' + stage,
             data=base64.b64encode(replacement))
    expected = hashlib.sha256(replacement).hexdigest()
    assert D.digest(stage) == expected
    D.app('mv', path, backup)
    try:
        D.app('mv', stage, path)
    except BaseException:
        D.app('mv', backup, path)
        raise
    s['explicit1080FixtureProfile'] = dict(previous=s['nativeGlobalProfileSha256'],
        current=expected, backup=backup, byteOffset=raw.index(old),
        sourceUserSavesUntouched=True, onlyField='resolutionIndex', indexBefore=0,
        indexAfter=8, actualFramebufferVerification='pending',
        reason='Own retained fullscreen patch applies the game mode; original reference actually registers1920x1080')
    save(s)
    print('Only isolated valid game config changed0->8 at equal byte length; actual1920x1080 must be verified')


def select_cpu(backend):
    assert backend in (0, 1)
    idle(); s = state(); assert s['status'] == 'restored'
    assert existing.prefs() == (ROOT / 'settings-before.xml').read_bytes()
    s['cpuBackend'] = backend
    save(s)
    print('Only next launch intent CPU backend:', backend, '(0 Current,1 own FEX); no preferences changed')


def prepare_geometry():
    idle(); s = state(); assert s['status'] == 'restored' and 'geometryTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-fex-exact-geometry-scoped'
    parked = marker + '.off-parity-20261029'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'
    D.script('umask 077; set -C; toybox base64 -d > ' + parked,
             data=base64.b64encode(data))
    digest = hashlib.sha256(data).hexdigest()
    assert D.digest(parked) == digest
    s['geometryTrial'] = dict(marker=marker, parked=parked, sha256=digest,
                             status='parked', before='absent', onlyTitle='PPSA28997')
    save(s)
    print('Own exact-geometry control prepared OFF; next resume activates it only for Sons')


def prepare_pattern():
    idle(); s = state(); assert s['status'] == 'restored' and 'patternTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-fresh-pattern-input-scoped'
    parked = marker + '.off-parity-20261029'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'
    D.script('umask 077; set -C; toybox base64 -d > ' + parked,
             data=base64.b64encode(data))
    digest = hashlib.sha256(data).hexdigest()
    assert D.digest(parked) == digest
    s['patternTrial'] = dict(marker=marker, parked=parked, sha256=digest,
                            status='parked', before='absent', onlyTitle='PPSA28997')
    save(s)
    print('Own pattern detile control prepared OFF; next resume selects it only for Sons')


def select_pattern(enabled):
    idle(); s = state(); assert s['status'] == 'restored'
    trial = s['patternTrial']; assert trial['status'] == 'parked'
    assert D.digest(trial['marker']) is None and D.digest(trial['parked']) == trial['sha256']
    trial['enabled'] = enabled; save(s)
    print('Only next own pattern-conversion trial selection:', enabled)


def prepare_deferred_watch():
    idle(); s = state(); assert s['status'] == 'restored'
    assert 'deferredWatchTrial' not in s and 'beginWatchTrial' not in s
    for key, name, enabled in [('deferredWatchTrial', 'defer', True),
                               ('beginWatchTrial', 'begin', False)]:
        marker = 'files/lsx4-home/diag-ps5-input-watch-' + name + '-scoped'
        parked = marker + '.off-parity-20261029'
        assert D.digest(marker) is None and D.digest(parked) is None
        data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
        D.script('umask 077; set -C; toybox base64 -d > ' + parked,
                 data=base64.b64encode(data))
        assert D.digest(parked) == digest
        s[key] = dict(marker=marker, parked=parked, sha256=digest,
                      status='parked', before='absent', onlyTitle='PPSA28997', enabled=enabled)
    save(s)
    print('Deferred initial protection prepared; begin stays OFF until live combat is reviewed')


def begin_input_watch():
    s, _ = owned(); trial = s['beginWatchTrial']
    assert s['deferredWatchTrial']['status'] == 'active' and trial['status'] == 'parked'
    assert D.digest(trial['marker']) is None and D.digest(trial['parked']) == trial['sha256']
    D.app('mv', trial['parked'], trial['marker'])
    trial['status'] = 'active'; save(s)
    print('Only first protection of previously unseen pages allowed; no dirty/escaped page rearm')


def prepare_apr_local_read():
    idle(); s = state(); assert s['status'] == 'restored' and 'aprLocalReadTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-apr-local-read-scoped'
    parked = marker + '.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > ' + parked, data=base64.b64encode(data))
    assert D.digest(parked) == digest
    s['aprLocalReadTrial'] = dict(marker=marker, parked=parked, sha256=digest,
        status='parked', before='absent', onlyTitle='PPSA28997', enabled=True)
    save(s)
    print('Bounded legacy APR local-copy experiment prepared OFF; next resume activates only for Sons')


def prepare_allocation_capacity():
    idle(); s = state(); assert s['status'] == 'restored' and 'allocationCapacityTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-reference-allocation-capacity-scoped'
    parked = marker + '.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > ' + parked, data=base64.b64encode(data))
    assert D.digest(parked) == digest
    s['allocationCapacityTrial'] = dict(marker=marker, parked=parked, sha256=digest,
        status='parked', before='absent', onlyTitle='PPSA28997', enabled=True,
        priorVisualFailure='R61 waterfall artifacts; new combination requires fresh full visual review')
    save(s)
    print('Separate controlled larger idle recycler prepared OFF; no previous failure is accepted or erased')


def prepare_image_backing():
    idle(); s = state(); assert s['status'] == 'restored' and 'imageBackingTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-retired-image-memory-scoped'
    parked = marker + '.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > ' + parked, data=base64.b64encode(data))
    assert D.digest(parked) == digest
    s['imageBackingTrial'] = dict(marker=marker, parked=parked, sha256=digest,
        status='parked', before='absent', onlyTitle='PPSA28997', enabled=True,
        semantics='128MiB idle-only exact-size-type non-dedicated image memory; original final-owner retirement')
    save(s)
    print('Separate retired image memory experiment prepared OFF; no APK or manual settings change')


def prepare_direct_depth_staging():
    idle(); s = state(); assert s['status'] == 'restored' and 'directDepthStagingTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-direct-depth-staging-scoped'
    parked = marker + '.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > ' + parked, data=base64.b64encode(data))
    assert D.digest(parked) == digest
    s['directDepthStagingTrial'] = dict(marker=marker, parked=parked, sha256=digest,
        status='parked', before='absent', onlyTitle='PPSA28997', enabled=True,
        semantics='Only proved read-only direct-depth GPU binding without a CPU observer; original pin/dependency')
    save(s)
    print('Separate direct-depth unused staging experiment prepared OFF')


def prepare_stage_accounting():
    idle(); s = state(); assert s['status'] == 'restored' and 'stageAccountingTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-stage-accounting-scoped'
    parked = marker + '.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > ' + parked, data=base64.b64encode(data))
    assert D.digest(parked) == digest
    s['stageAccountingTrial'] = dict(marker=marker, parked=parked, sha256=digest,
        status='parked', before='absent', onlyTitle='PPSA28997', enabled=False,
        semantics='Existing bounded8s inclusive CPU/wall timing; opens only after reviewed combat; not FPS')
    save(s)
    print('Bounded stage timing prepared OFF; startup cannot consume the diagnostic window')


def begin_stage_accounting():
    s, _ = owned(); trial = s['stageAccountingTrial']
    assert s['beginWatchTrial']['status'] == 'active' and trial['status'] == 'parked'
    assert not trial['enabled']
    assert D.digest(trial['marker']) is None and D.digest(trial['parked']) == trial['sha256']
    D.app('mv', trial['parked'], trial['marker'])
    trial['status'] = 'active'; save(s)
    print('Existing one-shot8s CPU/wall timing opened; not a performance acceptance window')


def prepare_frame_queue():
    idle(); s = state(); assert s['status'] == 'restored' and 'frameQueueTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-frame-queue-budget-scoped'
    parked = marker + '.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > ' + parked, data=base64.b64encode(data))
    assert D.digest(parked) == digest
    s['frameQueueTrial'] = dict(marker=marker, parked=parked, sha256=digest,
        status='parked', before='absent', onlyTitle='PPSA28997', enabled=True,
        semantics='Qualified aggregate512MiB/256draws, fixed64cohorts, original128MiB/64draw tail and observers;16ms native batching')
    save(s)
    print('Combined frame-wide queue budget prepared OFF; original per-tail/retirement/observer guards retained')


def prepare_address_wait():
    idle(); s = state(); assert s['status'] == 'restored' and 'addressWaitTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-address-wait-queue-scoped'
    parked = marker + '.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > ' + parked, data=base64.b64encode(data))
    assert D.digest(parked) == digest
    s['addressWaitTrial'] = dict(marker=marker, parked=parked, sha256=digest,
        status='parked', before='absent', onlyTitle='PPSA28997', enabled=True,
        semantics='Exact address/count, no heap, explicit guest-exception notification, original20ms spurious bound; graphics unchanged')
    save(s)
    print('Independent exact address/count wait queue prepared OFF for strict Sons control only')


def prepare_hle_hot_path_bundle():
    idle(); s = state(); assert s['status'] == 'restored'
    for key, filename, meaning in (
            ('agcHleDispatchTrial', 'diag-ps5-direct-agc-hle-scoped',
             'Exact17NIDs to SAMEoriginalAGCpacket handlers; no changed memory/ABI/fallback'),
            ('copyPollAmortizationTrial', 'diag-ps5-amortized-copy-poll-scoped',
             'Existing diagnostic-only2s clock polling amortized64calls, all mapping/copy leases unchanged')):
        assert key not in s
        marker = 'files/lsx4-home/' + filename
        parked = marker + '.off-parity-20261030'
        assert D.digest(marker) is None and D.digest(parked) is None
        data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
        D.script('umask 077; set -C; toybox base64 -d > ' + parked,
                 data=base64.b64encode(data))
        assert D.digest(parked) == digest
        s[key] = dict(marker=marker, parked=parked, sha256=digest,
            status='parked', before='absent', onlyTitle='PPSA28997', enabled=True, semantics=meaning)
        save(s)
    print('Coherent exact AGC dispatch/copy-poll bundle prepared OFF, no memory contract change')


def prepare_hle_counter_audit():
    idle(); s = state(); assert s['status'] == 'restored'
    for key, filename in (
            ('hleInflightAuditTrial', 'diag-ps5-hle-inflight-scoped'),
            ('hleCountsAuditTrial', 'claude-ps5-hle-counts')):
        assert key not in s
        marker = 'files/lsx4-home/' + filename
        parked = marker + '.off-parity-20261030'
        assert D.digest(marker) is None and D.digest(parked) is None
        data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
        D.script('umask 077; set -C; toybox base64 -d > ' + parked,
                 data=base64.b64encode(data))
        assert D.digest(parked) == digest
        s[key] = dict(marker=marker, parked=parked, sha256=digest,
            status='parked', before='absent', onlyTitle='PPSA28997', enabled=True,
            semantics='Existing diagnostic counters only; sole owned private process; NOT FPS acceptance')
        save(s)
    print('Existing HLE diagnostics prepared OFF; temporary diagnostic run only, not performance selection')


def select_hle_counter_audit(enabled):
    idle(); s = state(); assert s['status'] == 'restored'
    for key in ('hleInflightAuditTrial', 'hleCountsAuditTrial'):
        trial = s[key]; assert trial['status'] == 'parked'
        assert D.digest(trial['marker']) is None and D.digest(trial['parked']) == trial['sha256']
        trial['enabled'] = enabled
    save(s)
    print('Next run HLE diagnostic counters', enabled)


def prepare_shader_reuse_audit():
    idle(); s = state(); assert s['status'] == 'restored' and 'shaderReuseAuditTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-shader-reuse-audit-scoped'
    parked = marker + '.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > ' + parked, data=base64.b64encode(data))
    assert D.digest(parked) == digest
    s['shaderReuseAuditTrial'] = dict(marker=marker, parked=parked, sha256=digest,
        status='parked', before='absent', onlyTitle='PPSA28997', enabled=True,
        semantics='Bounded32 cold compile/cache records for one VS; exact byte equality diagnostics, NO cache/renderer acceptance changes')
    save(s)
    print('Read-only shader reuse audit prepared OFF; bounded and strict Sons only')


def prepare_immutable_shader_artifacts():
    idle(); s=state(); assert s['status']=='restored' and 'immutableShaderArtifactTrial' not in s
    marker='files/lsx4-home/diag-ps5-immutable-shader-artifacts-scoped'
    parked=marker+'.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data=b'PPSA28997\n';digest=hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > '+parked,data=base64.b64encode(data))
    assert D.digest(parked)==digest
    s['immutableShaderArtifactTrial']=dict(marker=marker,parked=parked,sha256=digest,
        status='parked',before='absent',onlyTitle='PPSA28997',enabled=True,
        semantics='Immutable SPIRV/full-code pins; every fresh SRT proof retained; aggregate1024/96MiB credits until last owner')
    save(s)
    print('Immutable shader artifact trial prepared OFF, strict Sons only')


def prepare_host_input_read_dependencies():
    idle(); s=state(); assert s['status']=='restored' and 'hostInputReadDependenciesTrial' not in s
    marker='files/lsx4-home/diag-ps5-host-input-read-dependencies-scoped'
    parked=marker+'.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data=b'PPSA28997\n';digest=hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > '+parked,data=base64.b64encode(data))
    assert D.digest(parked)==digest
    s['hostInputReadDependenciesTrial']=dict(marker=marker,parked=parked,sha256=digest,
        status='parked',before='absent',onlyTitle='PPSA28997',enabled=True,
        semantics='Only admitted immutable HOST_COHERENT CPU input pins omit redundant device-write barriers; GPU/unknown owners and all lifetimes unchanged')
    save(s)
    print('Immutable host input dependency trial prepared OFF, strict Sons only')


def select_host_input_read_dependencies(enabled):
    idle();s=state();assert s['status']=='restored' and isinstance(enabled,bool)
    trial=s['hostInputReadDependenciesTrial']
    assert trial['status']=='parked' and D.digest(trial['marker']) is None
    assert D.digest(trial['parked'])==trial['sha256'] and trial['onlyTitle']=='PPSA28997'
    trial['enabled']=enabled;save(s)
    print('Selected host-input dependency trial for next controlled run:',enabled)


def select_allocation_capacity(enabled):
    idle();s=state();assert s['status']=='restored' and isinstance(enabled,bool)
    trial=s['allocationCapacityTrial']
    assert trial['status']=='parked' and D.digest(trial['marker']) is None
    assert D.digest(trial['parked'])==trial['sha256'] and trial['onlyTitle']=='PPSA28997'
    trial['enabled']=enabled;save(s)
    print('Selected allocation-capacity trial for next controlled run:',enabled)


def prepare_cached_host_read():
    idle();s=state();assert s['status']=='restored' and 'cachedHostReadTrial' not in s
    marker='files/lsx4-home/diag-ps5-cached-host-read-scoped'
    parked=marker+'.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data=b'PPSA28997\n';digest=hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > '+parked,data=base64.b64encode(data))
    assert D.digest(parked)==digest
    s['cachedHostReadTrial']=dict(marker=marker,parked=parked,sha256=digest,
        status='parked',before='absent',onlyTitle='PPSA28997',enabled=True,
        semantics='Announced fresh reads with full-generation rights and context owner admission; GPU-only and misses keep original locked path')
    save(s)
    print('Cached metadata / fresh host read prepared OFF, strict Sons only')


def prepare_frame_buffer_recycler():
    idle();s=state();assert s['status']=='restored' and 'frameBufferRecyclerTrial' not in s
    marker='files/lsx4-home/diag-ps5-frame-buffer-recycler-scoped'
    parked=marker+'.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data=b'PPSA28997\n';digest=hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > '+parked,data=base64.b64encode(data))
    assert D.digest(parked)==digest
    s['frameBufferRecyclerTrial']=dict(marker=marker,parked=parked,sha256=digest,
        status='parked',before='absent',onlyTitle='PPSA28997',enabled=True,
        semantics='Startup-only1024 retired-buffer entries, unchanged512MiB, full initialization and actual retirement; qualified high-memory devices only')
    save(s)
    print('Frame buffer recycler prepared OFF, strict Sons and high-memory qualification')


def prepare_readonly_allocation_recycler():
    idle();s=state();assert s['status']=='restored' and 'readonlyAllocationTrial' not in s
    marker='files/lsx4-home/diag-ps5-readonly-allocation-recycler-scoped'
    parked=marker+'.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data=b'PPSA28997\n';digest=hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > '+parked,data=base64.b64encode(data))
    assert D.digest(parked)==digest
    s['readonlyAllocationTrial']=dict(marker=marker,parked=parked,sha256=digest,
        status='parked',before='absent',onlyTitle='PPSA28997',enabled=True,
        semantics='Final-owner allocation-only recycler64entries64MiB; exact creation key/device/generation, original retirement and full fresh reads remain')
    save(s)
    print('Readonly allocation recycler prepared OFF, strict Sons high-memory startup qualification')


def prepare_inactive_color_continuity():
    idle();s=state();assert s['status']=='restored' and 'inactiveColorContinuityTrial' not in s
    marker='files/lsx4-home/diag-ps5-inactive-color-continuity-scoped'
    parked=marker+'.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data=b'PPSA28997\n';digest=hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > '+parked,data=base64.b64encode(data))
    assert D.digest(parked)==digest
    s['inactiveColorContinuityTrial']=dict(marker=marker,parked=parked,sha256=digest,
        status='parked',before='absent',onlyTitle='PPSA28997',enabled=True,
        semantics='Keep exact existing mutable color with no MRT exports and zero writes; original snapshot/alias/retirement, no sampled/storage outputs')
    save(s)
    print('Inactive color continuity prepared OFF, exact existing owner only')


def prepare_inert_depth_continuity():
    idle();s=state();assert s['status']=='restored' and 'inertDepthContinuityTrial' not in s
    marker='files/lsx4-home/diag-ps5-inert-depth-continuity-scoped'
    parked=marker+'.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data=b'PPSA28997\n';digest=hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > '+parked,data=base64.b64encode(data))
    assert D.digest(parked)==digest
    s['inertDepthContinuityTrial']=dict(marker=marker,parked=parked,sha256=digest,
        status='parked',before='absent',onlyTitle='PPSA28997',enabled=True,
        semantics='Keep only fully validated matching-size ALWAYS/read-only inert depth; all original alias/snapshot/retirement checks')
    save(s)
    print('Separate inert-depth continuity prepared OFF, title-specific and restart-only')


def prepare_mutex_lookup_cache():
    idle();s=state();assert s['status']=='restored' and 'mutexLookupCacheTrial' not in s
    marker='files/lsx4-home/diag-ps5-mutex-lookup-cache-scoped'
    parked=marker+'.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data=b'PPSA28997\n';digest=hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > '+parked,data=base64.b64encode(data))
    assert D.digest(parked)==digest
    s['mutexLookupCacheTrial']=dict(marker=marker,parked=parked,sha256=digest,
        status='parked',before='absent',onlyTitle='PPSA28997',enabled=True,
        semantics='Thread-local weak registry owners; fresh atomic aligned handle with original mapping/copy lease; every alias mutation invalidates epoch before publication')
    save(s)
    print('Mutex metadata lookup cache prepared OFF, strict Sons only; original object/lock semantics retained')


def select_mutex_lookup_cache(enabled):
    idle();s=state();assert s['status']=='restored' and isinstance(enabled,bool)
    trial=s['mutexLookupCacheTrial'];assert trial['status']=='parked'
    assert D.digest(trial['marker']) is None and D.digest(trial['parked'])==trial['sha256']
    trial['enabled']=enabled;save(s)
    print('Next same-core mutex lookup control:',enabled,'; all other trial choices preserved')


def prepare_vertex_program_identity():
    idle(); s = state(); assert s['status'] == 'restored' and 'vertexProgramIdentityTrial' not in s
    marker = 'files/lsx4-home/diag-ps5-vertex-program-identity-scoped'
    parked = marker + '.off-parity-20261030'
    assert D.digest(marker) is None and D.digest(parked) is None
    data = b'PPSA28997\n'; digest = hashlib.sha256(data).hexdigest()
    D.script('umask 077; set -C; toybox base64 -d > ' + parked, data=base64.b64encode(data))
    assert D.digest(parked) == digest
    s['vertexProgramIdentityTrial'] = dict(marker=marker, parked=parked, sha256=digest,
        status='parked', before='absent', onlyTitle='PPSA28997', enabled=True,
        semantics='Embedded fetch count stays fresh/bounds checked; exact production-decoder byte certificate, full indirect fallback; every SRT specialization checked')
    save(s)
    print('Proved vertex program identity trial prepared OFF; all instruction/resource/ownership guards retained')


def validate_render_scale(s):
    assert sum(bool(s.get(key, {}).get('enabled', False))
               for key in SCALE_TRIALS.values()) <= 1, 'Ambiguous internal scale'
    for divisor, name in ((2, 'half'), (3, 'third'), (6, 'sixth')):
        marker = 'files/lsx4-home/diag-ps5-render-scale-' + name + '-scoped'
        trial = s.get(SCALE_TRIALS[divisor])
        assert D.digest(marker) is None, 'Unowned/active internal-scale marker'
        if trial:
            assert trial['marker'] == marker and trial['status'] == 'parked'
            assert D.digest(trial['parked']) == trial['sha256']


def select_render_scale(divisor):
    """Private pre-JIT URP scale only; never game files, saves or display mode."""
    assert divisor in (1, 2, 3, 6)
    idle(); s = state(); assert s['status'] == 'restored'
    validate_render_scale(s)
    for value, name in ((2, 'half'), (3, 'third'), (6, 'sixth')):
        key = SCALE_TRIALS[value]
        if key not in s:
            marker = 'files/lsx4-home/diag-ps5-render-scale-' + name + '-scoped'
            parked = marker + '.off-parity-20261030'
            assert D.digest(parked) is None, 'Never overwrite another trial'
            data = b'PPSA28997\n'
            digest = hashlib.sha256(data).hexdigest()
            D.script('umask 077; set -C; toybox base64 -d > ' + parked,
                     data=base64.b64encode(data))
            assert D.digest(parked) == digest
            s[key] = dict(marker=marker, parked=parked, sha256=digest,
                status='parked', before='absent', onlyTitle='PPSA28997',
                enabled=False, divisor=value,
                semantics='Guarded NEW private-module URP CameraData scale; output1080 unchanged')
            save(s)
        s[key]['enabled'] = value == divisor
    s['internalRenderScaleDivisor'] = divisor
    save(s)
    print('Next own run internal URP divisor', divisor,
          '; unchanged output/game files/native core; all selectors currently parked')


def prepare_native_profile_ui():
    """Back up the isolated fixture, before ordinary in-game display settings."""
    s, _ = owned()
    assert s.get('internalRenderScaleDivisor', 1) == 1
    assert s.get('nativeProfileUiTrial', {}).get('status', 'restored') == 'restored'
    path = REMOTE + '/.lsx4-savedata/GoW_SoS999.dat'
    expected = s['explicit1080FixtureProfile']['current']
    assert D.digest(path) == expected
    backup = path + '.before-ui-' + str(s['pid'])
    assert D.digest(backup) is None
    D.app('cp', path, backup)
    assert D.digest(backup) == expected and D.digest(path) == expected
    s['nativeProfileUiTrial'] = dict(status='active', path=path, backup=backup,
        beforeSha256=expected, pid=s['pid'], start=s['start'],
        scope='Only isolated fixture global display settings, never source/user saves')
    save(s)
    print('Isolated native display profile backed up byte-for-byte before game UI')


def restore_native_profile_ui(s):
    trial = s.get('nativeProfileUiTrial')
    if not trial or trial['status'] != 'active':
        return
    assert trial['path'] == REMOTE + '/.lsx4-savedata/GoW_SoS999.dat'
    assert D.digest(trial['backup']) == trial['beforeSha256']
    current = D.digest(trial['path']); assert current is not None
    if current != trial['beforeSha256']:
        after = trial['path'] + '.after-ui-' + str(trial['pid'])
        stage = trial['path'] + '.restore-ui-' + str(trial['pid'])
        assert D.digest(after) is None and D.digest(stage) is None
        D.app('cp', trial['backup'], stage)
        assert D.digest(stage) == trial['beforeSha256']
        assert D.digest(trial['path']) == current
        D.app('mv', trial['path'], after)
        try:
            D.app('mv', stage, trial['path'])
        except BaseException:
            D.app('mv', after, trial['path'])
            raise
        assert D.digest(after) == current
        trial.update(after=after, afterSha256=current)
    assert D.digest(trial['path']) == trial['beforeSha256']
    trial['status'] = 'restored'
    save(s)
    print('Isolated native display profile restored;',
          'changed candidate retained separately' if 'after' in trial else 'already byte-identical')


def snapshot(label, output_root=None):
    assert label.isalnum()
    s, maps = owned()
    assert any('mCurrentFocus=' in line and 'app.lsx4.android' in line
               for line in D.text('shell', 'dumpsys', 'window').splitlines())
    target = Path(output_root) if output_root is not None else Path(r'D:/LProj/PetProj/artifacts/ps5-live-profiles-20261031')
    target.mkdir(parents=True,exist_ok=True)
    for name, data in [('screen.png', D.call('exec-out', 'screencap', '-p').stdout),
                       ('maps.txt', maps.encode()),
                       ('logcat.txt', D.call('logcat', '-d', '--pid', str(s['pid']), '-T', s['logStart']).stdout)]:
        with (target / (label + '-' + name)).open('xb') as output:
            output.write(data)
    print('Own primary snapshot', label)


def close():
    previous = state()
    if previous['status'] == 'closed':


        assert previous.get('closureProof') == dict(pid=previous['pid'], start=previous['start'])
        assert not D.call('shell', 'pidof', PROCESS, check=False).stdout.strip()
        assert D.app('test', '-d', '/proc/' + str(previous['pid']), check=False).returncode == 1
        print('Exact owned run already closed by this controller'); return
    s, _ = owned()
    D.app('kill', '-15', str(s['pid']))
    for _ in range(40):
        if not D.call('shell', 'pidof', PROCESS, check=False).stdout.strip():
            s['status'] = 'closed'
            s['closureProof'] = dict(pid=s['pid'], start=s['start'])
            save(s); print('Exact own primary game closed'); return
        time.sleep(.25)
    raise RuntimeError('Own primary did not close after normal signal; inspect exact ownership')


def recover():
    """Reconcile an interrupted private trial, never an unknown replacement run."""
    pins()
    s = state()
    assert s['status'] in ('prepared', 'launched', 'closed', 'restored')
    before = (ROOT / 'settings-before.xml').read_bytes()
    if s['status'] == 'restored':
        idle()
        assert existing.prefs() == before
        print('Already restored; no device mutation')
        return


    assert existing.state()['status'] == 'restored'
    current_preferences=existing.prefs()
    assert current_preferences==candidate_preferences_path().read_bytes() or (
        s['status']=='closed' and RECOVERY_STATE.exists() and
        s.get('closureProof')==dict(pid=s['pid'],start=s['start']) and
        current_preferences==before), 'Only exact closed-run restoration may already have original preferences'
    assert_device_games_idle(D, allowed=(PROCESS,))
    for other in (existing.PROCESS,):
        result = D.call('shell', 'pidof', other, check=False)
        assert result.returncode == 1 and not result.stdout.strip(), other
    result = D.call('shell', 'pidof', PROCESS, check=False)
    assert result.returncode in (0, 1)
    live = result.stdout.decode().strip()
    if live:
        assert s['status'] == 'launched' and live == str(s['pid'])
        owned()
        close()
    else:
        assert result.returncode == 1
        if s['status'] == 'launched':
            gone = D.app('test', '-d', '/proc/' + str(s['pid']), check=False)
            assert gone.returncode == 1, 'Recorded PID reused; inspect before recovery'
            s['status'] = 'closed'
            save(s)
    restore()


def deadline(seconds):
    assert 1 <= seconds <= 600
    initial, _ = owned(); end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:


            current = state()
            assert (current['pid'], current['start']) == (initial['pid'], initial['start'])
            pid = str(initial['pid'])
            assert D.text('shell', 'pidof', PROCESS) == pid
            assert D.app('cat', f'/proc/{pid}/stat').stdout.decode().rsplit(') ', 1)[1].split()[19] == initial['start']
            assert D.app('cat', f'/proc/{pid}/cmdline').stdout.split(b'\0')[0] == PROCESS.encode()
        except (AssertionError, subprocess.CalledProcessError):
            return
        time.sleep(min(4, max(0, end - time.monotonic())))
    close()


def restore():
    idle(); s = state(); assert s['status'] in ('prepared', 'closed')
    D.call('shell', 'am', 'force-stop', 'app.lsx4.android')
    restore_native_profile_ui(s)
    current_preferences=existing.prefs()
    if current_preferences!=(ROOT/'settings-before.xml').read_bytes():
        publish(candidate_preferences_path().read_bytes(), (ROOT / 'settings-before.xml').read_bytes())
    restore_host_scheduler(s)
    for key in TRIAL_KEYS:
        if key not in s or s[key]['status'] != 'active':
            continue
        trial = s[key]
        assert D.digest(trial['marker']) == trial['sha256'] and D.digest(trial['parked']) is None
        D.app('mv', trial['marker'], trial['parked'])
        trial['status'] = 'parked'
    access(s['accessBefore'])
    for name, info in existing.state()['saves'].items():
        assert D.digest(name) == info['sha256']
    s['status'] = 'restored'; s['accessLease'] = 'restored'; save(s)
    print('Original settings, both storage app-ops and original save hashes restored/verified')


if __name__ == '__main__':
    command = sys.argv[1]
    if command == 'snapshot':
        snapshot(sys.argv[2])
    elif command == 'deadline':
        deadline(int(sys.argv[2]))
    elif command == 'select-cpu':
        select_cpu(int(sys.argv[2]))
    elif command == 'activate':
        activate(sys.argv[2] if len(sys.argv) > 2 else 'r64')
    elif command == 'select-pattern':
        assert sys.argv[2] in ('on', 'off')
        select_pattern(sys.argv[2] == 'on')
    elif command == 'select-render-scale':
        select_render_scale(int(sys.argv[2]))
    elif command == 'select-hle-audit':
        assert sys.argv[2] in ('on', 'off')
        select_hle_counter_audit(sys.argv[2] == 'on')
    else:
        {'prepare': prepare, 'launch': launch, 'close': close, 'restore': restore,
         'recover': recover,
         'resume': resume, 'prepare-geometry': prepare_geometry,
         'prepare-pattern': prepare_pattern,
         'prepare-deferred-watch': prepare_deferred_watch, 'begin-input-watch': begin_input_watch,
         'prepare-apr-local-read': prepare_apr_local_read,
         'prepare-allocation-capacity': prepare_allocation_capacity,
         'prepare-image-backing': prepare_image_backing,
         'prepare-direct-depth-staging': prepare_direct_depth_staging,
         'prepare-stage-accounting': prepare_stage_accounting,
         'begin-stage-accounting': begin_stage_accounting,
         'prepare-frame-queue': prepare_frame_queue,
         'prepare-address-wait': prepare_address_wait,
         'prepare-hle-audit': prepare_hle_counter_audit,
         'prepare-hle-hot-path': prepare_hle_hot_path_bundle,
         'prepare-shader-audit': prepare_shader_reuse_audit,
         'prepare-vertex-identity': prepare_vertex_program_identity,
         'prepare-native-profile-ui': prepare_native_profile_ui,
         'native-1080-profile': native_1080_profile,
         'owned': lambda: print(owned()[0])}[command]()

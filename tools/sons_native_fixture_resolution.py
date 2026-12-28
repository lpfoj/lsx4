"""Inspect the private fixture's native settings container, never source saves."""
import base64
import copy
import hashlib
import json
import sys
import time
import sons_primary_parity_control as p


def decode_settings(raw):



    assert raw[:10] == bytes(range(10)) and len(raw) % 4 == 0
    text = '{"v' + raw[12:].decode('utf-32le')
    assert text.encode('utf-32le')[10:] == raw[10:]
    obj = json.loads(text)
    assert set(obj) == {'version', 'globalSaveDataV1ref'} and obj['version'] == '0.1'
    return obj


def resolution_paths(obj, prefix=()):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == 'resolutionIndex':
                yield prefix + (key,)
            else:
                yield from resolution_paths(value, prefix + (key,))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            yield from resolution_paths(value, prefix + (i,))


def selected_profile(raw, index):
    assert index in (10, 11, 12)
    original = decode_settings(raw)
    paths = list(resolution_paths(original)); assert len(paths) == 1
    expected = copy.deepcopy(original); node = expected
    for key in paths[0][:-1]:
        node = node[key]
    assert type(node[paths[0][-1]]) is int and node[paths[0][-1]] == 8
    node[paths[0][-1]] = index
    before = '"resolutionIndex":8'.encode('utf-32le')
    after = ('"resolutionIndex":' + str(index)).encode('utf-32le')
    assert raw.count(before) == 1
    replacement = raw.replace(before, after)
    assert len(replacement) == len(raw) + 4
    assert replacement.replace(after, before) == raw
    assert replacement[:10] == raw[:10] and decode_settings(replacement) == expected
    return replacement


def select(index):
    p.idle(); s = p.state(); assert s['status'] == 'prepared'
    assert s.get('internalRenderScaleDivisor', 1) == 1
    assert s.get('nativeProfileUiTrial', {}).get('status', 'restored') == 'restored'
    path = p.REMOTE + '/.lsx4-savedata/GoW_SoS999.dat'
    before = s['explicit1080FixtureProfile']['current']
    assert p.D.digest(path) == before
    raw = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', path).stdout
    assert hashlib.sha256(raw).hexdigest() == before
    replacement = selected_profile(raw, index)
    identity = 'native-' + str(index) + '-' + str(time.time_ns())
    backup = path + '.before-' + identity
    stage = path + '.stage-' + identity
    assert p.D.digest(backup) is None and p.D.digest(stage) is None
    p.D.app('cp', path, backup)
    assert p.D.digest(backup) == before
    expected = hashlib.sha256(replacement).hexdigest()
    s['nativeProfileUiTrial'] = dict(status='active', path=path, backup=backup,
        beforeSha256=before, pid=identity, start=None, candidateSha256=expected,
        index=index, actualFramebufferVerified=False,
        scope='Fully parsed isolated native display config; only resolutionIndex8 changed; source saves untouched')
    p.save(s)
    p.D.script('umask 077; set -C; toybox base64 -d > ' + stage,
               data=base64.b64encode(replacement))
    assert p.D.digest(stage) == expected and p.D.digest(path) == before
    p.D.app('mv', stage, path)
    assert p.D.digest(path) == expected
    print('Isolated parsed native configuration index', index,
          'selected; actual buffer extent/full image still require live verification')


def inspect():
    p.idle()
    s = p.state()
    base = p.REMOTE + '/.lsx4-savedata/GoW_SoS999.dat'
    paths = [base]
    ui = s.get('nativeProfileUiTrial', {})
    if ui.get('after'):
        paths.append(ui['after'])
    for path in paths:
        raw = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', path).stdout
        record = dict(path=path, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                      first16=raw[:16].hex(), last16=raw[-16:].hex())
        for offset in (0, 8, 10, 12, 16):
            try:
                text = raw[offset:].decode('utf-32le')
                record['prefixFrom' + str(offset)] = text[:24]
            except UnicodeError:
                continue


        try:
            text = '{"v' + raw[12:].decode('utf-32le')
            obj = json.loads(text)
            assert text.encode('utf-32le')[10:] == raw[10:]
            record.update(reconstructedJson=True, rootKeys=list(obj),
                          fieldContext=text[text.index('resolutionIndex') - 20:
                                            text.index('resolutionIndex') + 35])
        except (ValueError, UnicodeError, AssertionError):
            record['reconstructedJson'] = False
        print(json.dumps(record))


if __name__ == '__main__':
    if sys.argv[1:] == ['inspect']:
        inspect()
    else:
        assert len(sys.argv) == 3 and sys.argv[1] == 'select'
        select(int(sys.argv[2]))

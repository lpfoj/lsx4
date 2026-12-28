"""Read-only comparison of isolated native and original test global save data.

The first 12 bytes are not decoded here. Reconstructing the apparent JSON
prefix is for diagnosis only, NEVER a repair or mutation of a game's save.
"""
import json
from pathlib import Path

ROOT = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-full-reference-device-20261029')


def decode(path):
    data = path.read_bytes()
    payload = data[12:].decode('utf-32-le').rstrip('\0')
    print(path.name, len(data), 'prefix', repr(payload[:32]), 'suffix', repr(payload[-32:]))
    text = '{"v' + payload
    value, consumed = json.JSONDecoder().raw_decode(text)
    print('diagnostic JSON parse consumed', consumed, 'tail', repr(text[consumed:]))
    return {'decoded': value, 'unconsumedTail': text[consumed:]}


def differences(a, b, path=''):
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            yield from differences(a.get(key), b.get(key), path + '/' + key)
    elif a != b:
        yield dict(path=path, original=a, native=b)


if __name__ == '__main__':
    original = decode(ROOT/'source-save-999.dat')
    native = decode(ROOT/'reference-native-999.dat')
    diff = list(differences(original, native))
    report = ROOT/'save-global-differences.json'
    with report.open('x', encoding='utf-8') as output: json.dump(diff, output, indent=2)
    print(json.dumps(diff)[:6000])

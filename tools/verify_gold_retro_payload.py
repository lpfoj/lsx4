"""Fail closed for the optional Gold-only, build-time bundled retro payload."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

NAMES = {'liblibretrodroid.so', 'libpcsx_rearmed_libretro_android.so', 'libppsspp_libretro_android.so'}

def verify(root):
    root = Path(root).resolve(strict=True)
    document = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
    assert document['schemaVersion'] == 1
    assert document['package'] == 'com.jetcalls.lsx4.gold'
    assert set(document['libraries']) == NAMES
    directory = root / 'lib' / 'arm64-v8a'
    assert {p.name for p in directory.iterdir() if p.is_file()} == NAMES
    for name, proof in document['libraries'].items():
        library = directory / name
        assert not library.is_symlink()
        data = library.read_bytes()
        assert hashlib.sha256(data).hexdigest() == proof['sha256'], name + ' changed'
        assert data[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<H', data, 18)[0] == 183, name + ' ABI'
        offset = struct.unpack_from('<Q', data, 32)[0]
        size, count = struct.unpack_from('<HH', data, 54)
        assert size >= 56 and 0 < count < 100
        for i in range(count):
            header = struct.unpack_from('<IIQQQQQQ', data, offset + size * i)
            if header[0] == 1:
                assert header[7] >= 16384, name + ' needs 16 KB ELF alignment'
        assert proof['sourceRevision'] and proof['license'] and proof['sourceUrl']
    assert (root / 'assets/retro/PPSSPP/flash0/font/ltn0.pgf').is_file(), 'PSP replacement fonts missing'
    for name in ('PCSX-ReARMed-COPYING.txt', 'PPSSPP-LICENSE.txt', 'LibretroDroid-GPL-3.0.txt', 'NOTICE.txt'):
        assert (root / 'assets/licenses/gold-retro' / name).stat().st_size > 0, name
    return document

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', required=True)
    args = parser.parse_args()
    result = verify(args.root)
    print(json.dumps({'verified': sorted(result['libraries']), 'package': result['package']}))

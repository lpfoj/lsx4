#!/usr/bin/env python3
"""Fail closed on missing/changed built-in driver payloads and license texts."""
from pathlib import Path
import hashlib
import json
import struct
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'android-app/app/src/main/assets'
PACKAGES = {
    'panvk-rc4.zip': ('03a151f798efcbfe7bee2b44ac5a274186e3cfe4f70caf4f9480c468c1af7efa',
                      '977c0c4c0803b9940c453d691f50f14c9f8f732fe945d93bdde637880befd791', 29),
    'radv-xclipse-1.8.zip': ('0545b1b24817cc0ed4a9e4fc440a7080cbaf69a9ce5d1e4bb22b0e697129c223',
                            '286aacb0dece09fc8e33c616b8a8a7e4ef5c827feb1d1bfc2bf12cc8b9e19f56', 34)
}

def main():
    digest = lambda value: hashlib.sha256(value).hexdigest()
    source = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/BuiltInDriverCatalog.java').read_text()
    additions = json.loads((ASSETS / 'drivers/builtin/catalog-20261027.json').read_text())
    assert additions['autoChanged'] is False
    assert len(additions['entries']) == 9
    assert len({entry['payloadSha256'] for entry in additions['entries']}) == 9
    packages = dict(PACKAGES)
    for family in ('turnip', 'panvk', 'radv'):
        assert sum(entry['family'] == family for entry in additions['entries']) == 3
    for entry in additions['entries']:
        assert entry['manualOnly'] and entry['experimental'] and not entry['lsx4GameplayVerified']
        assert entry['release'].startswith('https://github.com/')
        assert entry['gpuModelsRegex'] in source
        packages[entry['archive']] = (entry['archiveSha256'], entry['payloadSha256'], entry['minApi'])
    assert len(packages) == 11
    assert {p.name for p in (ASSETS / 'drivers/builtin').glob('*.zip')} == set(packages)
    for name, (archive_sha, driver_sha, api) in packages.items():
        path = ASSETS / 'drivers/builtin' / name
        assert path.stat().st_size <= 16 * 1024 * 1024
        assert digest(path.read_bytes()) == archive_sha, name
        assert archive_sha in source and driver_sha in source, 'Java/asset pin mismatch'
        with zipfile.ZipFile(path) as archive:
            assert len(archive.namelist()) == len(set(archive.namelist()))
            assert sum(item.file_size for item in archive.infolist()) <= 128 * 1024 * 1024
            assert all(not item.flag_bits & 1 for item in archive.infolist())
            assert all('/' not in item for item in archive.namelist())
            assert all(item.filename.endswith('.so')
                       or item.filename.lower().endswith(('.json', '.txt'))
                       and item.file_size <= (64 * 1024 if item.filename == 'meta.json' else 256 * 1024)
                       for item in archive.infolist()), (name, [(item.filename, item.file_size) for item in archive.infolist()])
            names = [item for item in archive.namelist() if item.endswith('.so')]
            assert len(names) == 1
            library = archive.read(names[0])
            assert digest(library) == driver_sha and library[:6] == b'\x7fELF\x02\x01'
            assert struct.unpack_from('<H', library, 18)[0] == 183
            if name not in PACKAGES:
                item = next(item for item in additions['entries'] if item['archive'] == name)
                offset = struct.unpack_from('<Q', library, 32)[0]
                stride, count = struct.unpack_from('<HH', library, 54)
                loads = [struct.unpack_from('<IIQQQQQQ', library, offset + index * stride)
                         for index in range(count)
                         if struct.unpack_from('<I', library, offset + index * stride)[0] == 1]
                assert loads
                expected_page = 16384 if all(load[2] % 16384 == load[3] % 16384
                                             and load[7] >= 16384 for load in loads) else 4096
                assert item['maxPageSize'] == expected_page
            metadata = json.loads(archive.read('meta.json'))
            assert metadata['minApi'] == api and metadata['libraryName'] == names[0]
    notices = ASSETS / 'licenses/drivers'
    manifest = json.loads((notices / 'manifest.json').read_text())
    assert set(manifest['files']) == {'turnip-NOTICE.txt', 'panvk-NOTICE.txt', 'radv-NOTICE.txt'}
    for name, sha in manifest['files'].items():
        data = (notices / name).read_bytes()
        assert 1000 < len(data) <= 4 * 1024 * 1024
        assert digest(data) == sha, name
        assert b'Permission is hereby granted' in data
    assert b'Linux-syscall-note' in (notices / 'panvk-NOTICE.txt').read_bytes()
    print('11 built-in archives (9 additions / 3 per family), payloads, metadata and offline notices: OK')

if __name__ == '__main__': main()

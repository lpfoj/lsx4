#!/usr/bin/env python3
"""Generate offline driver notices from pinned sources without modifying native binaries."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tarfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'android-app/app/src/main/assets'
PAN = '5b87b74d3e2580d5816e7f2c629f6f016a462f28'
RADV = '269238e8538c971cbe5195ed3e0013dea59f3bf5'

def fetch(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'LSX4-driver-notices'})
    return urllib.request.urlopen(request, timeout=40).read().decode('utf-8')

def source_notices(files):
    blocks = {}
    for name, data in files:
        text = data[:16384].decode('utf-8', errors='replace')
        for match in re.finditer(r'/\*.*?\*/', text, flags=re.S):
            block = match.group()
            if not re.search(r'copyright|SPDX-License|permission is|redistribution and use', block, re.I):
                continue
            blocks.setdefault(block, []).append(name)
    return '\n\n'.join('Files: ' + ', '.join(sorted(names)) + '\n' + text
                        for text, names in sorted(blocks.items()))

def local_files(root):
    for folder in ('src', 'include'):
        for path in sorted((root / folder).rglob('*')):
            if path.is_file() and path.suffix.lower() in ('.c', '.cc', '.cpp', '.h', '.hpp', '.rs', '.cl'):
                yield path.relative_to(root).as_posix(), path.read_bytes()[:16384]

def tar_files(path):
    with tarfile.open(path, 'r:gz') as archive:
        for member in archive:
            if not member.isfile(): continue
            name = member.name.split('/', 1)[-1]
            if not name.startswith(('src/', 'include/')): continue
            if Path(name).suffix.lower() not in ('.c', '.cc', '.cpp', '.h', '.hpp', '.rs', '.cl'): continue
            with archive.extractfile(member) as entry:
                yield name, entry.read(16384)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mesa-2621', type=Path, required=True)
    parser.add_argument('--mesa-263-source', type=Path, required=True)
    args = parser.parse_args()
    out = ASSETS / 'licenses/drivers'
    out.mkdir(parents=True, exist_ok=True)
    common = '\n\n'.join(path.name + '\n' + path.read_text(encoding='utf-8')
                          for path in sorted((args.mesa_2621 / 'licenses').rglob('*')) if path.is_file())
    dependencies = []
    for relative in ('subprojects/expat-2.5.0/COPYING', 'subprojects/zlib-1.3.1/LICENSE'):
        path = args.mesa_2621 / relative
        if path.is_file(): dependencies.append(relative + '\n' + path.read_text(encoding='utf-8'))
    preamble = ('LSX4 bundled Mesa driver notices\n\n'
                'The source-wide inventory below deliberately includes notices for more Mesa\n'
                'components than a single driver links. Their presence does not assert those\n'
                'components are linked or relicense LSX4 or the driver under every listed license.\n'
                'Original file notices and license texts are retained. No proprietary vendor\n'
                'driver is redistributed by these packages.\n\n')
    helper = ('\n\nAndroid driver loading support\n'
              'https://github.com/bylaws/libadrenotools\n'
              'https://github.com/bylaws/liblinkernsbypass\n\n'
              + (ROOT / 'externals/libadrenotools/LICENSE').read_text(encoding='utf-8')
              + '\n\nliblinkernsbypass\n'
              + (ROOT / 'externals/libadrenotools/lib/linkernsbypass/LICENSE').read_text(encoding='utf-8'))
    turnip = (preamble + 'Mesa 26.2.1 source: da14d65e4499e66468094be52bff9ea0915a695e\n'
              'https://gitlab.freedesktop.org/mesa/mesa/-/tree/da14d65e4499e66468094be52bff9ea0915a695e\n'
              'Bundled payload SHA256: b56a4cec9af33af61ec068efb1d8673b54bb325635ca7a2300db77df82d752cd\n'
              'Existing LSX4 Android/KGSL build; native payload unchanged in this feature.\n\n'
              + common + '\n\n' + '\n\n'.join(dependencies) + '\n\n' + source_notices(local_files(args.mesa_2621)))
    (out / 'turnip-NOTICE.txt').write_text(turnip + helper, encoding='utf-8')
    pan_url = f'https://raw.githubusercontent.com/zenithblue-oss/panvk-kbase-android/{PAN}/'
    pan_licenses = '\n\n'.join(name + '\n' + fetch(pan_url + name) for name in
                              ('NOTICE.md', 'LICENSES/README.md', 'LICENSES/MIT.txt',
                               'LICENSES/GPL-2.0.txt', 'LICENSES/Linux-syscall-note.txt'))
    pan = (preamble + f'PanVK kbase RC4 source: {PAN}\n'
           'Mesa base: 5a07217f034b3e50d8c7c7794f97a2df1742613b\n'
           'https://github.com/zenithblue-oss/panvk-kbase-android/releases/tag/panvk-kbase-v0.1.0-rc4\n'
           'Only the Android driver DSO is used. No PanPlay/Winlator launcher or X server\n'
           'code is included in LSX4 by this package.\n\n' + pan_licenses + '\n\n'
           + common + '\n\n' + '\n\n'.join(dependencies) + '\n\n' + source_notices(tar_files(args.mesa_263_source)))
    # Preserve the exact upstream copyright notices on the vendored UAPI/backend files.
    for relative in ('patches/kbase-common/files/include/drm-uapi/mali_kbase_ioctl.h',
                     'patches/kbase-common/files/src/panfrost/lib/kmod/kbase_uapi.h',
                     'patches/kbase-common/files/src/panfrost/lib/kmod/kbase_csf_uapi.h',
                     'patches/kbase-common/files/src/panfrost/lib/kmod/mali_kbase_csf_registers.h',
                     'patches/kbase-common/files/src/panfrost/lib/kmod/mali_base_kernel.h',
                     'patches/kbase-common/files/src/panfrost/lib/kmod/kbase_kmod.c',
                     'patches/kbase-common/files/src/panfrost/lib/kmod/kbase_kmod.h'):
        content = fetch(pan_url + relative)

        pan += '\n\n' + relative + '\n' + content[:content.index('*/') + 2]
    (out / 'panvk-NOTICE.txt').write_text(pan + helper, encoding='utf-8')
    with zipfile.ZipFile(ASSETS / 'drivers/builtin/radv-xclipse-1.8.zip') as archive:
        radv_notice = archive.read('NOTICE.txt').decode('utf-8').replace('\r\r\n', '\n')
    radv_license = fetch(f'https://raw.githubusercontent.com/JimVulkan/radv-xclipse/{RADV}/LICENSE')
    (out / 'radv-NOTICE.txt').write_text(f'RADV Xclipse 1.8\nSource: {RADV}\n'
        'https://github.com/JimVulkan/radv-xclipse/releases/tag/v1.8.0\n\n'
        + radv_license + '\n\n' + radv_notice + helper, encoding='utf-8')

    for family in ('turnip', 'panvk', 'radv'):
        addition = ROOT / 'tools/driver-notices' / (family + '-catalog-20261027.txt')
        if addition.is_file():
            notice = out / (family + '-NOTICE.txt')
            notice.write_text(notice.read_text(encoding='utf-8') + '\n\n'
                              + addition.read_text(encoding='utf-8'), encoding='utf-8')
            if notice.stat().st_size > 4 * 1024 * 1024:
                raise ValueError('Offline notice exceeds the reader limit: ' + family)
    manifest = {'schema': 'lsx4.bundled-driver-notices.v1', 'offline': True,
                'sourceWideMesaNoticeInventory': True, 'notAnExactLinkerSBOM': True,
                'files': {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in sorted(out.glob('*-NOTICE.txt'))}}
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({path.name: path.stat().st_size for path in out.iterdir()}, indent=2))

if __name__ == '__main__': main()

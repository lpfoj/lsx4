"""Generate build data, never edit runtime/source files."""
import hashlib
import json
from pathlib import Path

repo = Path(__file__).resolve().parents[2]
root = repo / 'artifacts/gold-retro-runtime'
host = repo / 'third_party/libretrodroid'
digest = hashlib.sha256()
for path in sorted(p for p in host.rglob('*') if p.is_file()):
    digest.update(path.relative_to(host).as_posix().encode())
    digest.update(hashlib.sha256(path.read_bytes()).digest())
libraries = {
    'liblibretrodroid.so': ('sha256:' + digest.hexdigest(), 'GPL-3.0-or-later', 'source:third_party/libretrodroid'),
    'libpcsx_rearmed_libretro_android.so': ('7b0e8f8fadfbce3d170d195b9d9eecaabfa08c8e', 'GPL-2.0-or-later',
        'https://github.com/libretro/pcsx_rearmed/tree/7b0e8f8fadfbce3d170d195b9d9eecaabfa08c8e'),
    'libppsspp_libretro_android.so': ('8e93f9ad71c645cb77047fe1bd75bfb925f83580', 'GPL-2.0-or-later',
        'https://github.com/hrydgard/ppsspp/tree/8e93f9ad71c645cb77047fe1bd75bfb925f83580'),
}
manifest = {'schemaVersion': 1, 'package': 'com.jetcalls.lsx4.gold', 'libraries': {}}
for name, (revision, license_name, url) in libraries.items():
    manifest['libraries'][name] = {
        'sha256': hashlib.sha256((root / 'lib/arm64-v8a' / name).read_bytes()).hexdigest(),
        'sourceRevision': revision, 'license': license_name, 'sourceUrl': url,
    }
(root / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf8')
(root / 'assets/licenses/gold-retro/core-sources.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf8')
print(json.dumps(manifest, separators=(',', ':')))

"""Reject older/mixed native cores even if someone refreshed their timestamps."""
import argparse
import json
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build_android_crash_candidate import inputs, sha
from tools.check_ps5_resident_build_profile import verify as verify_ps5_profile
from tools.android_native_media_profile import load_reference, verify_target as verify_media_target

TARGETS = (('android-arm64-release', 'liblsx4_executor_android.so'),
           ('android-arm64-ps5both', 'liblsx4_executor_ps5_android.so'))


def verify(directory, root=ROOT):
    frozen = json.loads((directory / 'source-before.json').read_text(encoding='utf-8'))
    current = inputs(root)
    if not frozen or frozen != current:
        changed = sorted(set(frozen) ^ set(current) | {
            name for name in frozen.keys() & current.keys() if frozen[name] != current[name]})
        raise RuntimeError('Native sources changed since both cores were built: ' + ', '.join(changed))
    media = load_reference(directory)
    verified = {}
    for build, name in TARGETS:
        receipt = json.loads((directory / (build + '-verification.json')).read_text(encoding='utf-8'))
        artifact = directory / name
        if (Path(receipt['artifact']).resolve() != artifact.resolve()
                or receipt.get('sourceFreeze') is not True
                or receipt.get('originalUnchanged') is not True
                or receipt['sourceFiles'] != len(current)
                or receipt['sha256'] != sha(artifact)):
            raise RuntimeError('Native artifact does not match its frozen build receipt: ' + name)
        target = name.removeprefix('lib').removesuffix('.so')
        recipe = (directory / (build + '.ninja')).read_text(encoding='utf-8')
        block = re.search(r'^build [^\n]+: CXX_SHARED_LIBRARY_LINKER__' + re.escape(target)
                          + r'_.*?(?=\n\n|\Z)', recipe, re.M | re.S)
        flags = re.search(r'^  LINK_FLAGS = (.*)$', block[0], re.M) if block else None
        if flags is None or '-static-libstdc++' not in flags[1].split():
            raise RuntimeError('Native C++ runtime linkage differs from accepted profile: ' + name)
        verify_media_target(directory,name,receipt,media)
        verified[name] = receipt['sha256']
    verify_ps5_profile((directory / 'android-arm64-ps5both.ninja').read_text(encoding='utf-8'), root)

    if current != inputs(root):
        raise RuntimeError('Native sources changed during verification')
    return verified


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--proof-dir', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(dict(verified=True, artifacts=verify(args.proof_dir))))

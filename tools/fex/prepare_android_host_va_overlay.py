"""Prepare a NEW, reviewable Allocator.cpp override, never modify accepted FEX."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

PATCH = Path(__file__).with_name('patches') / 'android-host-va-exact-probe.patch'
RELATIVE = Path('FEXCore/Source/Utils/Allocator.cpp')


def prepare(source_root, output):
    source = source_root / RELATIVE
    original = source.read_bytes()
    output.mkdir(parents=True, exist_ok=False)
    target = output / RELATIVE
    target.parent.mkdir(parents=True)
    target.write_bytes(original)
    for args in (['--check'], []):
        subprocess.run(['git', 'apply', *args, str(PATCH.resolve())], cwd=output,
                       check=True, capture_output=True)
    assert source.read_bytes() == original, 'Accepted source changed'
    receipt = dict(source=str(source.resolve()), sourceSha256=hashlib.sha256(original).hexdigest(),
                   patchSha256=hashlib.sha256(PATCH.read_bytes()).hexdigest(),
                   result=str(target.resolve()), resultSha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                   acceptedSourceUnchanged=True)
    (output / 'host-va-overlay.json').write_text(json.dumps(receipt, indent=2))
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(prepare(args.source_root, args.output))

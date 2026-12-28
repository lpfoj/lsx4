"""Reject universal Android runtime recipes requiring newer host CPU features."""
import argparse
import json
from pathlib import Path
import re
import struct
import sys


def check_flags(command, source):
    flags = list(re.finditer(r'(?<!\S)-(march|mcpu)=([^\s"\']+)', command))
    if not flags or flags[-1].groups() != ('march', 'armv8-a'):
        raise ValueError('Unsafe host ISA, rebuild at armv8-a: ' + source)
    if re.search(r'(?:-target-feature\s+["\']?\+|-Xclang\s+-target-feature|(?:^|\s)-Wa,)',
                 command[flags[-1].end():]):
        raise ValueError('Unreviewed later target feature: ' + source)
    if '-moutline-atomics' not in command or '-mno-outline-atomics' in command:
        raise ValueError('Missing feature-dispatched atomics: ' + source)


def check(rows):
    checked = 0
    for row in rows:
        if Path(row['file']).suffix.lower() not in ('.c', '.cc', '.cpp', '.cxx'):
            continue
        command = ' '.join(row['arguments']) if 'arguments' in row else row['command']
        if not re.search(r'(?:--target=|-target\s+)aarch64[^\s]*android', command):
            raise ValueError('Not an AArch64 Android compile: ' + row['file'])
        check_flags(command, row['file'])
        checked += 1
    if not checked:
        raise ValueError('No runtime compilation entries')
    return checked


def check_proof(directory):


    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tools.verify_android_native_candidate import verify, TARGETS
    verify(directory)
    checked = 0
    for build, name in TARGETS:
        data = (directory / name).read_bytes()
        if data[:6] != b'\x7fELF\x02\x01' or len(data) < 64 or struct.unpack_from('<H', data, 18)[0] != 183:
            raise ValueError('Not an AArch64 Android runtime: ' + name)
        recipe = (directory / (build + '.ninja')).read_text(encoding='utf-8')
        blocks = re.findall(r'^build [^\n]+: (?:CXX|C)_COMPILER__[^\n]+\n(.*?)(?=\n\n|\Z)',
                            recipe, re.M | re.S)
        if not blocks:
            raise ValueError('No frozen runtime compilation entries: ' + build)
        for block in blocks:
            flags = re.findall(r'^  FLAGS = (.*)$', block, re.M)
            if len(flags) != 1:
                raise ValueError('Missing or ambiguous frozen compile flags: ' + build)
            check_flags(flags[0], build)
            checked += 1
    verify(directory)
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--build-dir', type=Path)
    group.add_argument('--proof-dir', type=Path)
    args = parser.parse_args()
    if args.proof_dir is not None:
        print('Frozen Android arm64-v8a host ISA recipes PASS:', check_proof(args.proof_dir), 'units')
        return
    commands = args.build_dir / 'compile_commands.json'
    if not commands.is_file():
        raise ValueError('Missing compile_commands.json; reconfigure and rebuild both runtimes')
    print('Android arm64-v8a host ISA recipes PASS:', check(json.loads(commands.read_text())), 'units')


if __name__ == '__main__':
    main()

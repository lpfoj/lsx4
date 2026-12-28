"""Read-only exact-ELF / patch overlap audit. Never applies patches to a game.

--compare accepts local patch XML snapshots, not device state. A passing result
does not prove runtime behavior, graphics correctness, FPS or absence of overrides.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import xml.etree.ElementTree as ET

SHA = '1858d83724aa9bd00da3102ba50cfdd4561782dc28fb4e1dd3d35bffa8087f51'
BASE = 0x400000
MARKERS = {'lsx4-tlou-0100-standard-shadows', 'lsx4-tlou-0100-foreground-lod-08'}
ROOT = Path(__file__).resolve().parents[1]
XML = ROOT / 'android-app/app/src/main/assets/patches/lsx4-bundled/TheLastOfUsRemastered.xml'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def interval(line):
    start = int(line.get('Address'), 16)
    kind, value = line.get('Type'), line.get('Value')
    if kind == 'bytes':
        size = len(bytes.fromhex(value))
    elif kind in ('byte', 'bytes16', 'bytes32', 'bytes64'):
        size = {'byte': 1, 'bytes16': 2, 'bytes32': 4, 'bytes64': 8}[kind]
    elif kind == 'utf8':
        size = len(value.encode('utf-8')) + 1
    else:
        raise ValueError('Unknown write type: ' + str(kind))
    return set(range(start, start+size))


def audit(elf, comparisons):
    data = elf.read_bytes()
    require(hashlib.sha256(data).hexdigest() == SHA, 'Unreviewed ELF SHA256')
    require(data[:6] == b'\x7fELF\x02\x01', 'Expected little-endian ELF64')
    phoff = struct.unpack_from('<Q', data, 32)[0]
    size, count = struct.unpack_from('<HH', data, 54)
    loads = [struct.unpack_from('<IIQQQQQQ', data, phoff+i*size) for i in range(count)]
    loads = [s for s in loads if s[0] == 1]

    def read(absolute, length):
        va = absolute-BASE
        segment = next((s for s in loads if s[3] <= va and va+length <= s[3]+s[5]), None)
        require(segment is not None, 'Guard outside file-backed LOAD')
        offset = segment[2]+va-segment[3]
        return data[offset:offset+length], segment

    entries = ET.parse(XML).getroot().findall('Metadata')
    new = [m for m in entries if m.get('LSX4Marker') in MARKERS]
    require(len(new) == 2, 'Missing/duplicate new candidates')
    guards_count = 0
    for m in entries:
        for g in m.findall('Guards/Instruction'):
            original = bytes.fromhex(g.get('Original'))
            actual, _ = read(int(g.get('Address'), 16), len(original))
            require(actual == original, 'ELF guard mismatch: '+g.get('Address'))
            guards_count += 1
    literal, segment = read(0x14243fc, 4)
    require(not segment[1] & 2, 'LOD literal must be in a non-writable LOAD')
    require(literal == struct.pack('<f', 0.8), 'LOD literal mismatch')

    results = []
    for source in comparisons:
        tree = ET.parse(source).getroot()
        require('CUSA00556' in [x.text for x in tree.findall('TitleID/ID')],
                'Comparison file does not declare CUSA00556: '+str(source))
        metadata = [m for m in tree.findall('Metadata') if m.get('AppVer', '') in ('', '01.00')]
        for mine in new:
            mine_writes = set().union(*(interval(l) for l in mine.findall('PatchList/Line')))
            mine_guards = set()
            for g in mine.findall('Guards/Instruction'):
                start = int(g.get('Address'), 16)
                mine_guards.update(range(start, start+len(bytes.fromhex(g.get('Original')))))
            for other in metadata:
                other_writes = set().union(*(interval(l) for l in other.findall('PatchList/Line')))
                require(not other_writes.intersection(mine_writes | mine_guards),
                        f'Conflict: {mine.get("Name")} / {source.name} / {other.get("Name")}')
        results.append({'path': str(source), 'sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                        'appVersion': '01.00', 'metadataChecked': len(metadata),
                        'newCandidateWriteOrGuardOverlaps': 0})
    return {'status': 'PASS-static-only', 'elfSha256': SHA, 'guardsMatched': guards_count,
            'bundleSha256': hashlib.sha256(XML.read_bytes()).hexdigest(),
            'newCandidates': sorted(MARKERS), 'comparisons': results,
            'deviceAccessed': False, 'elfModified': False, 'fpsValidated': False,
            'warning': 'Local snapshots only; runtime overrides and semantic interactions require tests.'}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--elf', type=Path, required=True)
    p.add_argument('--compare', type=Path, action='append', default=[])
    p.add_argument('--report', type=Path)
    args = p.parse_args()
    result = audit(args.elf, args.compare)
    encoded = json.dumps(result, indent=2)
    if args.report:
        with args.report.open('x', encoding='utf-8') as output:
            output.write(encoded+'\n')
    print(encoded)

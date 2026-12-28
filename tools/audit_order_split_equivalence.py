"""Compare saved original/split shader bodies; not a live GPU correctness proof."""
import argparse
import hashlib
import json
from pathlib import Path
import struct


def body(path):
    data = path.read_bytes()
    words = struct.unpack('<' + 'I' * (len(data) // 4), data)
    assert words[0] == 0x07230203
    start, inside, kept, counts = 5, False, [], {}
    while start < len(words):
        size, op = words[start] >> 16, words[start] & 65535
        assert size > 0 and start + size <= len(words)
        instruction = words[start:start + size]
        inside |= op == 54
        if inside:
            counts[op] = counts.get(op, 0) + 1


            if op not in (65, 66, 83):
                kept.extend(instruction)
        start += size
    return kept, counts, hashlib.sha256(data).hexdigest()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    result = []
    for pair in ('ca23-03c', 'f418-1481'):
        for stage in ('frag', 'geom'):
            old = body(args.directory / f'{pair}.baseline.{stage}.spv')
            new = body(args.directory / f'{pair}.{stage}.spv')
            assert old[0] == new[0], (pair, stage, 'non-pointer instructions changed')
            result.append(dict(pair=pair, stage=stage, unchanged_body_words=len(old[0]),
                               old_sha256=old[2], new_sha256=new[2],
                               old_opcode_counts=old[1], new_opcode_counts=new[1]))
    report = dict(scope='host SPIR-V syntax equivalence, NOT live resource/render proof',
                  non_pointer_body_exact=True, modules=result)
    target = args.directory / 'equivalence.json'
    assert not target.exists()
    target.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))

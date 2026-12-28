"""Compare actual post-draw GPU inputs with captured ca23 clip positions.

The input copy follows the target draw. It is not a before-draw coherence proof;
CPU bytes are separately labelled and never treated as GPU authority. Arithmetic
is an independent reference for the already audited ca23 p0 skinning/transform.
"""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import re
import struct
from audit_captured_skinning import f32


def bounds(rows):
    finite = [r for r in rows if all(map(math.isfinite, r))]
    return dict(nonfinite=len(rows)-len(finite),
                minimum=[min(c) for c in zip(*finite)] if finite else [],
                maximum=[max(c) for c in zip(*finite)] if finite else [])


def analyze(folder, log, positions):
    manifest = json.loads((folder/'manifest.json').read_text())
    pid = manifest['owner']['pid']
    groups = {}
    for row in manifest['files']:
        path = folder/Path(row['remote']).name
        data = path.read_bytes()
        assert hashlib.sha256(data).hexdigest() == row['sha256']
        match = re.fullmatch(fr'character-input-{pid}-1-(\d+)-(\d+)-(cpu|gpu)\.bin', path.name)
        assert match
        groups.setdefault(int(match[2]), {})[match[3]] = data
    assert set(groups) == {*range(9), 99}
    sequence = match[1]
    metadata = {}
    source = log.read_text(errors='replace')
    for line in source.splitlines():
        if '[EXECUTOR_CHARACTER_INPUTS] retired ' not in line or f'draw={sequence} ' not in line:
            continue
        fields = dict(re.findall(r'(\w+)=([^ ]+)', line))
        metadata[int(fields['slot'])] = fields
    assert set(metadata) == set(groups)
    arm = next(line for line in source.splitlines()
               if '[EXECUTOR_CHARACTER_INPUTS] armed ' in line and f'draw={sequence} ' in line)
    vertex_offset = int(re.search(r'vertexOffset=(-?\d+)', arm)[1])
    index_bytes = int(re.search(r'indexBytes=(\d+)', arm)[1])
    assert index_bytes in (2, 4)
    fmt = '<'+('H' if index_bytes == 2 else 'I')
    indices = [v[0]+vertex_offset for v in struct.iter_unpack(fmt, groups[99]['gpu'])]
    assert len(indices) == 3255
    observed = list(struct.iter_unpack('<4f', positions.read_bytes()))
    assert len(observed) == len(indices)
    differences = {}
    for slot, group in groups.items():
        cpu, gpu = group['cpu'], group['gpu']
        assert len(cpu) == len(gpu)
        diff = [i for i, (a,b) in enumerate(zip(cpu,gpu)) if a != b]
        differences[slot] = dict(bytes=len(cpu), different_bytes=len(diff), first_diff=diff[:16])
    for slot in (0,1,2,3,4,7):
        sharp = [int(x,16) for x in metadata[slot]['sharp'].strip().split(',')]
        assert (sharp[1] >> 16) & 0x3fff == 56, ('not ca23 p0', slot, sharp)
    flat = struct.unpack('<86f', groups[8]['gpu'])
    world, projection = flat[52:68], flat[70:86]
    bones = list(struct.iter_unpack('<12f', groups[5]['gpu']))
    outputs, sums, active, invalid = {}, collections.Counter(), set(), []
    for vertex in sorted(set(indices)):
        assert vertex >= 0
        weights = struct.unpack_from('<4B', groups[0]['gpu'], vertex*56)
        position = struct.unpack_from('<3f', groups[1]['gpu'], vertex*56)
        bone_indices = struct.unpack_from('<4H', groups[2]['gpu'], vertex*56)
        sums[sum(weights)] += 1
        model = [0.0]*3
        for bone, weight in zip(bone_indices, weights):
            if not weight: continue
            active.add(bone)
            if bone >= len(bones):
                invalid.append(dict(vertex=vertex, bone=bone, weight=weight))
                continue
            matrix = bones[bone]
            for row in range(3):
                value = f32(math.fma(position[0],matrix[row*4],matrix[row*4+3]))
                value = f32(math.fma(position[1],matrix[row*4+1],value))
                value = f32(math.fma(position[2],matrix[row*4+2],value))
                model[row] = f32(math.fma(value,f32(weight/255),model[row]))
        transformed = []
        for row in range(3):
            value = f32(math.fma(world[row+8],model[2],world[row+12]))
            value = f32(math.fma(world[row+4],model[1],value))
            transformed.append(f32(math.fma(world[row],model[0],value)))
        clip = []
        for row in range(4):
            value = f32(math.fma(projection[row+8],transformed[2],projection[row+12]))
            value = f32(math.fma(projection[row+4],transformed[1],value))
            clip.append(f32(math.fma(projection[row],transformed[0],value)))
        outputs[vertex] = clip
    expected = [outputs[i] for i in indices]
    errors = [max(abs(a-b) for a,b in zip(actual, reference))
              for actual, reference in zip(observed,expected)]
    return dict(scope=__doc__, pid=pid, sequence=sequence, indices=len(indices),
                index_min=min(indices), index_max=max(indices), unique_vertices=len(outputs),
                cpu_gpu=differences, weight_sums=dict(sums), active_bones=sorted(active),
                invalid_bones=invalid, expected_clip=bounds(expected), observed_clip=bounds(observed),
                max_component_error=max(errors), vertices_error_gt_1e_4=sum(e>1e-4 for e in errors),
                first_mismatch=[dict(ordinal=i,vertex=indices[i],error=e,expected=expected[i],actual=observed[i])
                                for i,e in enumerate(errors) if e>1e-4][:12])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder', type=Path)
    p.add_argument('log', type=Path)
    p.add_argument('positions', type=Path)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    result = analyze(a.folder,a.log,a.positions)
    with a.out.open('x') as stream:
        json.dump(result,stream,indent=2)
    print(json.dumps(result,indent=2))

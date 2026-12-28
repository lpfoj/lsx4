"""Inspect frozen ca23 p0 CPU mesh/bones; not an atomic draw or GPU oracle."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
from audit_captured_skinning import f32, floating


def audit(source, *, include_clip=False):
    record = json.loads(source.read_text())
    assert record['native'] == '0a8e59c2aa2f4e54bc86c928ce8610c6d6409aa17fb0b8bdb7c1c74d3db60573'
    data = record['resource_fixture']
    descriptors = data['descriptors']
    mesh = Path(data['mesh']['path']).read_bytes()
    bone_meta = descriptors[5]
    bones = Path(bone_meta['path']).read_bytes()
    assert hashlib.sha256(mesh).hexdigest() == data['mesh']['sha256']
    assert hashlib.sha256(bones).hexdigest() == bone_meta['sha256']
    count = descriptors[1]['records']
    assert len(mesh) == count * 56 and bone_meta['stride'] == 48
    assert len(bones) == bone_meta['records'] * 48
    base = int(data['mesh']['address'], 16)
    offsets = {slot: int(d['address'], 16) - base
               for slot, d in enumerate(descriptors) if d.get('stride') == 56}
    assert offsets == {0: 52, 1: 0, 2: 44, 3: 24, 4: 36, 7: 16}
    matrices = [struct.unpack_from('<12f', bones, i * 48) for i in range(bone_meta['records'])]
    world = list(map(floating, data['flat'][52:68]))
    projection = list(map(floating, data['flat'][70:86]))
    positions, skinned, clips = [], [], []
    sums, active_indices, invalid = {}, set(), []
    for vertex in range(count):
        at = vertex * 56
        pos = struct.unpack_from('<3f', mesh, at)
        indices = struct.unpack_from('<4H', mesh, at + 44)
        weights = mesh[at + 52:at + 56]
        weight_sum = sum(weights)
        sums[weight_sum] = sums.get(weight_sum, 0) + 1
        active_indices.update(i for i, w in zip(indices, weights) if w)
        if any(i >= len(matrices) for i, w in zip(indices, weights) if w):
            invalid.append(vertex)
            continue
        model = [0.0] * 3
        for bone, weight in zip(indices, weights):
            if not weight:
                continue
            matrix = matrices[bone]
            for row in range(3):
                value = f32(math.fma(pos[0], matrix[row * 4], matrix[row * 4 + 3]))
                value = f32(math.fma(pos[1], matrix[row * 4 + 1], value))
                value = f32(math.fma(pos[2], matrix[row * 4 + 2], value))
                model[row] = f32(math.fma(value, f32(weight / 255), model[row]))
        transformed = []
        for row in range(3):
            value = f32(math.fma(world[row + 8], model[2], world[row + 12]))
            value = f32(math.fma(world[row + 4], model[1], value))
            transformed.append(f32(math.fma(world[row], model[0], value)))
        clip = []
        for row in range(4):
            value = f32(math.fma(projection[row + 8], transformed[2], projection[row + 12]))
            value = f32(math.fma(projection[row + 4], transformed[1], value))
            clip.append(f32(math.fma(projection[row], transformed[0], value)))
        positions.append(pos)
        skinned.append(model)
        clips.append(clip)

    def bounds(rows, width):
        finite = [row for row in rows if all(map(math.isfinite, row))]
        return dict(nonfinite_rows=len(rows) - len(finite),
                    minimum=[min(row[i] for row in finite) for i in range(width)] if finite else None,
                    maximum=[max(row[i] for row in finite) for i in range(width)] if finite else None)

    result = dict(scope='frozen CPU fixture arithmetic only; NOT shader execution, atomic draw or GPU data',
                source=str(source), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                vertices=count, bones=len(matrices), invalid_active_index_vertices=invalid,
                weight_sums=sums, active_bone_min=min(active_indices), active_bone_max=max(active_indices),
                input_position=bounds(positions, 3), skinned_position=bounds(skinned, 3),
                clip_position=bounds(clips, 4),
                clip_nonpositive_w=sum(p[3] <= 0 for p in clips),
                mesh_double_equal=data['mesh']['consecutive_reads_equal'],
                bones_double_equal=bone_meta['consecutive_reads_equal'],
                flat_still_equal=data['flat_still_equal'],
                storage_still_equal=data['storage_still_equal'])
    if include_clip:
        result['clip_components'] = [value for row in clips for value in row]
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    output = json.dumps(audit(args.source), indent=2)
    with args.out.open('x') as file:
        file.write(output + '\n')
    print(output)

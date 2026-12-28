"""Offline numerical check of the two retained BB2 ca23f108 skinning prefixes.

Runs only synthetic, independent host fixtures. No device access, shader/game
patching, GPU execution or atomic live-draw claim. p0 uses 16-bit bone indices
and stride 56; p1 uses 8-bit indices and stride 60. They are NOT interchangeable.
The pinned saved programs, not a reimplementation of their instructions, are
interpreted up to the final skinning merge, before world/clip transforms.
"""
import argparse
import datetime
import hashlib
import json
import math
from pathlib import Path
import random
import struct

from audit_captured_skinning import Prefix, bits, f32


PROFILES = (
    dict(name='p0', sha='d45baa61a2af52965ca69a420beafb8f51f7de259e4b2401ad02bf40ff0e8da1',
         stride=14, index_bits=16, bones=457, results=(1043, 1044, 1045, 1051, 1049, 1047, 1050, 1048, 1046),
         first_index=232, first_mul=283, first_address=284),
    dict(name='p1', sha='ab0cb22c8e12e74d483794362c7f95ad0347dcf5a804d3731f9634428ebd2555',
         stride=15, index_bits=8, bones=256, results=(1034, 1035, 1036, 1042, 1040, 1038, 1041, 1039, 1037),
         first_index=224, first_mul=275, first_address=276),
)


def fixture(profile, mask, seed, offsets, vertex):
    rng = random.Random(seed)
    weights = [rng.randrange(1, 256) if mask & (1 << i) else 0 for i in range(4)]
    boundaries = ((0, 255, 256, 456) if profile['index_bits'] == 16 else (0, 127, 254, 255))
    indices = [boundaries[(i + vertex) % 4] if weights[i] else (1 << profile['index_bits']) - 1
               for i in range(4)]
    position = [f32(rng.uniform(-20, 20)) for _ in range(3)]
    normal = [f32(rng.uniform(-1, 1)) for _ in range(3)]
    tangent = [0.25, -0.5, 0.75, 1.0]
    matrices = [[f32(rng.uniform(-2, 2)) for _ in range(12)] for _ in range(profile['bones'])]
    normals = [[f32(rng.uniform(-2, 2)) for _ in range(9)] for _ in range(profile['bones'])]
    buffers = {binding: [0xdeadbeef] * (offsets[binding - 1] // 4 + profile['stride'] * 32)
               for binding in range(5, 10)}
    buffers[10] = [0xdeadbeef] * (offsets[9] // 4 + profile['bones'] * 12)
    buffers[11] = [0xdeadbeef] * (offsets[10] // 4 + profile['bones'] * 9)

    def insert(binding, words, stride=None, index=vertex):
        stride = profile['stride'] if stride is None else stride
        at = offsets[binding - 1] // 4 + stride * index
        assert at + len(words) <= len(buffers[binding])
        buffers[binding][at:at + len(words)] = words

    pack4 = lambda values: sum(value << (8 * i) for i, value in enumerate(values))
    insert(5, [pack4(weights)])
    insert(6, list(map(bits, position)))
    insert(7, ([indices[0] | indices[1] << 16, indices[2] | indices[3] << 16]
               if profile['index_bits'] == 16 else [pack4(indices)]))
    insert(8, list(map(bits, normal)))
    insert(9, list(struct.unpack('<II', struct.pack('<4e', *tangent))))
    for index in range(profile['bones']):
        insert(10, list(map(bits, matrices[index])), 12, index)
        insert(11, list(map(bits, normals[index])), 9, index)
    push = [[0] * 4 for _ in range(11)]
    for binding, offset in offsets.items():
        push[8 + binding // 16][(binding % 16) // 4] |= offset << ((binding % 4) * 8)
    expected = [0.0] * 9
    for bone, weight in zip(indices, weights):
        if not weight:
            continue
        assert bone < profile['bones']
        for group, vector in enumerate((position, normal, tangent[:3])):
            matrix = matrices[bone] if group == 0 else normals[bone]
            step = 4 if group == 0 else 3
            for row in range(3):
                m = matrix[row * step:(row + 1) * step]
                value = f32(math.fma(vector[0], m[0], m[3])) if group == 0 else f32(vector[0] * m[0])
                value = f32(math.fma(vector[1], m[1], value))
                value = f32(math.fma(vector[2], m[2], value))
                component = group * 3 + row
                expected[component] = f32(math.fma(value, f32(weight / 255), expected[component]))
    return buffers, push, vertex, expected


def check_profile(directory, profile):
    path = directory / ('ca23f108-' + profile['name'] + '-bridge.bin.spvasm')
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == profile['sha'], 'Captured assembly identity changed'
    source = raw.decode('utf-8-sig')
    make = lambda text: Prefix(text, stop_label='%112', result_ids=profile['results'])
    program = make(source)
    compensations = [dict.fromkeys(range(4, 12), 0),
                     dict(zip(range(4, 12), (40, 52, 32, 12, 24, 36, 60, 20)))]
    worst, cases = 0.0, 0
    for offsets in compensations:
        for mask in range(16):
            for vertex in (0, 1, 3, 31):
                inputs = fixture(profile, mask, 0xca23f108 + mask * 32 + vertex, offsets, vertex)
                got = program.run(*inputs[:3])
                for component, (actual, expected) in enumerate(zip(got, inputs[3])):
                    error = abs(actual - expected)
                    assert math.isfinite(actual) and error <= 2e-5, (profile['name'], mask, vertex, component, actual, expected)
                    worst = max(worst, error)
                cases += 1
    sample = fixture(profile, 15, 0xca23f108, compensations[1], 3)
    mul, index, address = (profile[k] for k in ('first_mul', 'first_index', 'first_address'))
    mutations = [
        ('bone-stride', f'%{mul} = OpIMul %u32_id %{index} %u32_id_12',
         f'%{mul} = OpIMul %u32_id %{index} %u32_id_9'),
        ('bone-offset', f'%{address} = OpIAdd %u32_id %{mul} %buf9_dword_off',
         f'%{address} = OpIAdd %u32_id %{mul} %u32_id_0'),
        ('vertex-stride', f'OpIMul %u32_id %{167 if profile["name"] == "p0" else 168} %u32_id_{profile["stride"]}',
         f'OpIMul %u32_id %{167 if profile["name"] == "p0" else 168} %u32_id_12'),
    ]
    if profile['name'] == 'p0':
        mutations.append(('index-width-16-to-8',
                          '%215 = OpBitFieldUExtract %u32_id %214 %u32_id_0 %u32_id_16',
                          '%215 = OpBitFieldUExtract %u32_id %214 %u32_id_0 %u32_id_8'))
    detected = []
    for label, before, after in mutations:
        assert before in source
        try:
            actual = make(source.replace(before, after)).run(*sample[:3])
        except AssertionError as error:



            detail = error.args[0]
            assert isinstance(detail, tuple) and len(detail) == 3 and str(detail[0]).startswith('%ssbo_')
            detected.append(dict(mutation=label, detection='out-of-bounds'))
        else:
            assert any(not math.isfinite(a) or abs(a - b) > 2e-5 for a, b in zip(actual, sample[3])), label
            detected.append(dict(mutation=label, detection='numerical-mismatch'))
    return dict(profile=profile, cases=cases, components=cases * 9,
                max_abs_error=worst, negative_controls=detected, result='PASS')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path)
    p.add_argument('--out', type=Path)
    a = p.parse_args()
    record = dict(time=datetime.datetime.now().isoformat(),
                  scope='saved shader CPU-prefix interpretation with synthetic inputs; NOT GPU, live data or gameplay proof',
                  profiles=[check_profile(a.directory, profile) for profile in PROFILES])
    output = json.dumps(record, indent=2)
    if a.out:
        with a.out.open('x', encoding='utf-8') as f:
            f.write(output + '\n')
    print(output)


if __name__ == '__main__':
    main()

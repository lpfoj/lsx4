"""Offline, bounded audit of the captured 65470535 VS skinning prefix.

Not an emulator test/acceptance gate. Executes the *saved* SPIR-V assembly through
the eight weight branches, compares with an independent matrix reference, and
rejects unknown instructions or out-of-bounds reads. No device access or writes.
The IDs and descriptors below deliberately identify this one captured fixture.
"""
import argparse
import hashlib
import math
import random
import re
import struct
from pathlib import Path


def f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def bits(value):
    return struct.unpack('<I', struct.pack('<f', value))[0]


def floating(value):
    return struct.unpack('<f', struct.pack('<I', value))[0]


def flatten(values):
    return [element for value in values
            for element in (value if isinstance(value, list) else [value])]


class Prefix:
    def __init__(self, source, *, stop_label='%137',
                 result_ids=(1893, 1894, 1895, 1901, 1899, 1897, 1900, 1898, 1896)):
        self.stop_label = stop_label
        self.result_ids = result_ids
        self.ops = []
        for line in source.splitlines():
            line = line.strip()
            if not line or line.startswith(';'):
                continue
            match = re.match(r'(?:(%\S+) = )?(Op\S+)(?: (.*))?$', line)
            if not match:
                raise ValueError(line)
            result, op, args = match.groups()
            self.ops.append((result, op, (args or '').split()))
        self.labels = {result: at for at, (result, op, _) in enumerate(self.ops)
                       if op == 'OpLabel'}

    def run(self, buffers, push, vertex):
        values = {}
        previous = current = None
        pc = 0
        for _ in range(10000):
            result, op, args = self.ops[pc]
            pc += 1
            if current == self.stop_label and op != 'OpPhi':
                return [floating(values[f'%{i}']) for i in self.result_ids]
            get = values.__getitem__
            out = None
            if op == 'OpConstant':
                out = f32(float(args[1])) if args[0] == '%f32_id' else int(args[1], 0)
            elif op in ('OpConstantTrue', 'OpConstantFalse'):
                out = op == 'OpConstantTrue'
            elif op == 'OpConstantComposite':
                out = flatten([get(a) for a in args[1:]])
            elif op == 'OpVariable':
                out = (result, ())
            elif op == 'OpLabel':
                previous, current = current, result
                continue
            elif op in ('OpBranch', 'OpBranchConditional'):
                target = args[0] if op == 'OpBranch' else args[1 if get(args[0]) else 2]
                pc = self.labels[target]
                continue
            elif op == 'OpPhi':
                pairs = dict(zip(args[2::2], args[1::2]))
                out = get(pairs[previous])
            elif op == 'OpAccessChain':
                base, indices = get(args[1])
                out = (base, indices + tuple(get(a) for a in args[2:]))
            elif op == 'OpLoad':
                base, indices = get(args[1])
                if base == '%gl_VertexIndex':
                    out = vertex
                elif base == '%push_data':
                    out = push
                    for index in indices:
                        out = out[index]
                else:
                    match = re.fullmatch(r'%ssbo_(\d+)(?:_\d+)?', base)
                    if not match or len(indices) != 2 or indices[0] != 0:
                        raise ValueError(('unexpected load', base, indices))
                    data = buffers[int(match[1])]
                    assert 0 <= indices[1] < len(data), (base, indices, len(data))
                    out = data[indices[1]]
                    if args[0] == '%f32_id':
                        out = floating(out)
            elif op in ('OpIMul', 'OpIAdd', 'OpShiftRightLogical'):
                a, b = map(get, args[1:])
                out = {'OpIMul': lambda: a * b, 'OpIAdd': lambda: a + b,
                       'OpShiftRightLogical': lambda: a >> b}[op]() & 0xffffffff
            elif op == 'OpBitFieldUExtract':
                value, offset, count = map(get, args[1:])
                out = (value >> offset) & ((1 << count) - 1)
            elif op == 'OpBitcast':
                convert = floating if 'f32' in args[0] else bits
                source = get(args[1])
                out = [convert(x) for x in source] if isinstance(source, list) else convert(source)
            elif op == 'OpCompositeConstruct':
                out = flatten([get(a) for a in args[1:]])
            elif op == 'OpCompositeExtract':
                out = get(args[1])
                for index in args[2:]:
                    out = out[int(index)]
            elif op == 'OpVectorShuffle':
                vector = get(args[1]) + get(args[2])
                out = [vector[int(i)] for i in args[3:]]
            elif op == 'OpFMul':
                out = f32(get(args[1]) * get(args[2]))
            elif op == 'OpFOrdLessThan':
                out = get(args[1]) < get(args[2])
            elif op == 'OpExtInst':
                name = args[2]
                operands = [get(a) for a in args[3:]]
                if name == 'Fma':
                    out = f32(math.fma(*operands))
                elif name == 'UnpackUnorm4x8':
                    out = [f32(((operands[0] >> i) & 255) / 255) for i in (0, 8, 16, 24)]
                elif name == 'UnpackHalf2x16':
                    out = list(struct.unpack('<ee', struct.pack('<I', operands[0])))
                else:
                    raise ValueError(('unknown ext instruction', name))
            elif op.startswith('OpType') or op in (
                'OpCapability', 'OpExtension', 'OpExtInstImport', 'OpMemoryModel',
                'OpEntryPoint', 'OpString', 'OpName', 'OpMemberName', 'OpDecorate',
                'OpMemberDecorate', 'OpFunction', 'OpSelectionMerge'):
                continue
            else:
                raise ValueError(('unknown instruction', op, args))
            if result:
                values[result] = out
        raise ValueError('execution bound exceeded')


def fixture(mask, rng, compensations):
    weights = [rng.randrange(1, 256) if mask & (1 << i) else 0 for i in range(8)]
    indices = [rng.randrange(255) if weights[i] else 255 for i in range(8)]
    position = [f32(rng.uniform(-20, 20)) for _ in range(3)]
    normal = [f32(rng.uniform(-1, 1)) for _ in range(3)]
    tangent = [f32(x) for x in struct.unpack('<4e', struct.pack('<4e', 0.25, -0.5, 0.75, 1.0))]
    matrices = [[f32(rng.uniform(-2, 2)) for _ in range(12)] for _ in range(255)]
    normals = [[f32(rng.uniform(-2, 2)) for _ in range(9)] for _ in range(255)]
    buffers = {binding: [0xdeadbeef] * (255 * 12 + 64) for binding in range(5, 14)}
    vertex = 3
    def insert(binding, words, stride=16, index=vertex):
        offset = compensations[binding - 1] // 4 + stride * index
        buffers[binding][offset:offset + len(words)] = words
    pack4 = lambda v: sum(value << (8 * i) for i, value in enumerate(v))
    insert(5, [pack4(weights[:4])])
    insert(6, list(map(bits, position)))
    insert(7, [pack4(indices[:4])])
    insert(8, [pack4(indices[4:])])
    insert(9, list(map(bits, normal)))
    insert(10, list(struct.unpack('<II', struct.pack('<4e', *tangent))))
    insert(13, [pack4(weights[4:])])
    for index in range(255):
        insert(11, list(map(bits, matrices[index])), 12, index)
        insert(12, list(map(bits, normals[index])), 9, index)

    push = [[0] * 4 for _ in range(11)]
    for binding, offset in compensations.items():
        push[8 + binding // 16][(binding % 16) // 4] |= offset << ((binding % 4) * 8)
    expected = [0.0] * 9
    for bone, weight in zip(indices, weights):
        if not weight:
            continue
        w = f32(weight / 255)
        for vector, values in enumerate((position, normal, tangent[:3])):
            matrix = matrices[bone] if vector == 0 else normals[bone]
            stride = 4 if vector == 0 else 3
            for row in range(3):
                m = matrix[row * stride:(row + 1) * stride]
                value = f32(math.fma(values[0], m[0], m[3])) if vector == 0 else f32(values[0] * m[0])
                value = f32(math.fma(values[1], m[1], value))
                value = f32(math.fma(values[2], m[2], value))
                component = vector * 3 + row
                expected[component] = f32(math.fma(value, w, expected[component]))
    return buffers, push, vertex, expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assembly', type=Path)
    args = parser.parse_args()
    source = args.assembly.read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    assert digest == 'e06d6e73f22ef3f5a0fb1223723e3889e50596c67418e18a0e3dbee7d176b570', 'Different captured shader; audit the fixture mappings first'
    prefix = Prefix(source.decode('utf-8-sig'))
    assert '0x65470535' in source.decode() and '%1893 = OpPhi' in source.decode()
    compensation_sets = [dict.fromkeys(range(4, 16), 0),
                         dict(zip(range(4, 16), (8, 20, 4, 12, 48, 60, 36, 4, 16, 32, 36, 40)))]
    worst = 0.0
    for compensations in compensation_sets:
        for mask in range(256):
            inputs = fixture(mask, random.Random(0x65470535 + mask), compensations)
            got = prefix.run(*inputs[:3])
            for component, (actual, expected) in enumerate(zip(got, inputs[3])):
                error = abs(actual - expected)
                worst = max(worst, error)
                assert math.isfinite(actual) and error <= 2e-5, (mask, component, actual, expected)


    sample = fixture(255, random.Random(0x65470535 + 255), compensation_sets[1])
    mutations = (
        ('bone-stride', '%342 = OpIMul %u32_id %267 %u32_id_12', '%342 = OpIMul %u32_id %267 %u32_id_9'),
        ('bone-offset', 'OpIAdd %u32_id %342 %buf10_dword_off', 'OpIAdd %u32_id %342 %u32_id_0'),
    )
    for label, original, changed in mutations:
        assert source.decode().count(original) == 1
        mutated = Prefix(source.decode('utf-8-sig').replace(original, changed))
        actual = mutated.run(*sample[:3])
        assert any(abs(a - b) > 2e-5 or not math.isfinite(a)
                   for a, b in zip(actual, sample[3])), ('undetected mutation', label)
    print(f'savedShaderSHA256={digest}')
    print(f'cases=512 components=4608 masks=all-256 compensation=zero+AX-prefix maxAbsError={worst} result=PASS')
    print('negativeControls=bone-stride,bone-offset detected=2/2')
    print('CPU interpretation of captured prefix only; not real scene data, GPU execution or live shader acceptance.')


if __name__ == '__main__':
    main()

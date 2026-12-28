"""Freeze retained CPU inputs for an independent saved-VS GPU numerical oracle.

Does not produce or modify game state. The running snapshot is NOT an atomic
draw capture. It is used only as a realistic fixed numerical test fixture.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
from audit_captured_skinning import f32, floating


def prepare(assembly, snapshot, destination):
    source = assembly.read_bytes()
    assert hashlib.sha256(source).hexdigest() == 'e06d6e73f22ef3f5a0fb1223723e3889e50596c67418e18a0e3dbee7d176b570'
    data = json.loads(snapshot.read_text())
    module = data['modules'][0]
    descriptors = module['descriptors']
    vertices = Path(module['vertices']['path']).read_bytes()
    assert hashlib.sha256(vertices).hexdigest() == module['vertices']['sha256']
    bones = Path(descriptors[6]['data']['path']).read_bytes()
    normals = Path(descriptors[7]['data']['path']).read_bytes()
    assert hashlib.sha256(bones).hexdigest() == descriptors[6]['data']['sha256']
    assert hashlib.sha256(normals).hexdigest() == descriptors[7]['data']['sha256']
    assert descriptors[1]['records'] == 1876
    count = 1875
    flat = module['flat']
    buffers, push = [], bytearray(128)
    struct.pack_into('<4I', push, 32, *flat[2:6])
    vertex_base = int(module['vertices']['address'], 16)
    for slot, desc in enumerate(descriptors):
        address = int(desc['address'], 16)
        compensation = address % 64
        push[80 + slot + 4] = compensation
        if slot == 6:
            payload = bones
        elif slot == 7:
            payload = normals
        else:
            offset = address - vertex_base
            payload = vertices[offset:offset + desc['records'] * desc['stride']]
        assert len(payload) == desc['records'] * desc['stride']
        buffers.append(bytes(compensation) + payload)
    buffers.append(struct.pack('<102I', *flat))
    world = list(map(floating, flat[68:84]))
    projection = list(map(floating, flat[86:102]))
    matrices = [struct.unpack_from('<12f', bones, i*48) for i in range(255)]
    expected, model_positions = [], []
    for index in range(count):
        position = struct.unpack_from('<3f', vertices, index*64)
        ids = vertices[index*64+48:index*64+52] + vertices[index*64+56:index*64+60]
        weights = vertices[index*64+52:index*64+56] + vertices[index*64+60:index*64+64]
        assert sum(weights) == 255
        skinned = [0.0] * 3
        for bone, weight in zip(ids, weights):
            if not weight:
                continue
            assert bone < 255
            matrix = matrices[bone]
            for row in range(3):
                value = f32(math.fma(position[0], matrix[row*4], matrix[row*4+3]))
                value = f32(math.fma(position[1], matrix[row*4+1], value))
                value = f32(math.fma(position[2], matrix[row*4+2], value))
                skinned[row] = f32(math.fma(value, f32(weight/255), skinned[row]))
        model_positions.append(skinned)
        transformed = []
        for row in range(3):
            value = f32(math.fma(world[row+8], skinned[2], world[row+12]))
            value = f32(math.fma(world[row+4], skinned[1], value))
            transformed.append(f32(math.fma(world[row], skinned[0], value)))
        clip = []
        for row in range(4):
            value = f32(math.fma(projection[row+8], transformed[2], projection[row+12]))
            value = f32(math.fma(projection[row+4], transformed[1], value))
            clip.append(f32(math.fma(projection[row], transformed[0], value)))
        assert all(map(math.isfinite, clip))
        expected.extend(clip)




    text = source.decode('utf-8-sig')
    lines = text.splitlines()
    lines = [line + ' %oracle_out' if 'OpEntryPoint Vertex' in line else line for line in lines]
    decoration = next(i for i, line in enumerate(lines) if 'OpDecorate' in line)
    lines[decoration:decoration] = ['OpDecorate %oracle_out DescriptorSet 0',
                                   'OpDecorate %oracle_out Binding 34']
    function = next(i for i, line in enumerate(lines) if '= OpFunction ' in line)
    lines[function:function] = [
        '%oracle_out = OpVariable %_ptr_StorageBuffer__struct_59 StorageBuffer',
        '%oracle_stride = OpConstant %u32_id 32',
        *[f'%oracle_c{i} = OpConstant %u32_id {i}' for i in range(29)]]
    stores = ['%oracle_vertex = OpLoad %u32_id %gl_VertexIndex',
              '%oracle_base = OpIMul %u32_id %oracle_vertex %oracle_stride']
    for group, var in enumerate(('gl_Position', 'out_attr0', 'out_attr1', 'out_attr2', 'out_attr3')):
        stores += [f'%oracle_v{group} = OpLoad %f32vec4_id %{var}',
                   f'%oracle_u{group} = OpBitcast %u32vec4_id %oracle_v{group}']
        for component in range(4):
            i = group*4+component
            stores += [f'%oracle_value{i} = OpCompositeExtract %u32_id %oracle_u{group} {component}']
    for i, original in enumerate((1893, 1894, 1895, 1901, 1899, 1897, 1900, 1898, 1896), 20):
        stores.append(f'%oracle_value{i} = OpCopyObject %u32_id %{original}')
    for i in range(29):
        stores += [f'%oracle_index{i} = OpIAdd %u32_id %oracle_base %oracle_c{i}',
                   f'%oracle_ptr{i} = OpAccessChain %_ptr_StorageBuffer_u32_id %oracle_out %u32_id_0 %oracle_index{i}',
                   f'OpStore %oracle_ptr{i} %oracle_value{i}']
    returns = [i for i, line in enumerate(lines) if line.strip() == 'OpReturn']
    assert len(returns) == 1
    lines[returns[0]:returns[0]] = stores
    destination.mkdir(exist_ok=False)
    with (destination / 'vertex.spvasm').open('x') as file:
        file.write('\n'.join(lines) + '\n')
    with (destination / 'inputs.bin').open('xb') as file:
        file.write(b'ORDERVS1' + struct.pack('<II', count, len(buffers)) + push)
        for payload in buffers:
            file.write(struct.pack('<I', len(payload)) + payload)
        file.write(struct.pack('<' + 'f'*len(expected), *expected))
    summary = dict(scope='fixed numerical oracle, NOT exact scene or gameplay proof',
                   snapshot=str(snapshot), assembly_sha256=hashlib.sha256(source).hexdigest(),
                   vertices=count, finite_clip_components=len(expected),
                   model_min=[min(p[k] for p in model_positions) for k in range(3)],
                   model_max=[max(p[k] for p in model_positions) for k in range(3)],
                   clip_min=[min(expected[k::4]) for k in range(4)],
                   clip_max=[max(expected[k::4]) for k in range(4)],
                   vertex_double_read_equal=module['vertices']['consecutive_reads_equal'],
                   position_bones_double_read_equal=descriptors[6]['data']['consecutive_reads_equal'],
                   normal_bones_double_read_equal=descriptors[7]['data']['consecutive_reads_equal'],
                   flat_still_equal=module['flat_still_equal'])
    with (destination / 'fixture.json').open('x') as file:
        json.dump(summary, file, indent=2)
    print(json.dumps(summary))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assembly', type=Path)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    prepare(args.assembly, args.snapshot, args.destination)

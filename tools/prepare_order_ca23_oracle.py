"""Create a private frozen ca23 VS numerical fixture, never game state."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from audit_order_ca23_fixture import audit


def prepare(assembly, source, destination):
    raw = assembly.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == 'd45baa61a2af52965ca69a420beafb8f51f7de259e4b2401ad02bf40ff0e8da1'
    record = json.loads(source.read_text())
    frozen = record['resource_fixture']
    result = audit(source, include_clip=True)
    assert result['vertices'] == 9214 and not result['invalid_active_index_vertices']
    assert not result['clip_position']['nonfinite_rows']
    expected = result.pop('clip_components')[:9213 * 4]
    mesh = Path(frozen['mesh']['path']).read_bytes()
    mesh_base = int(frozen['mesh']['address'], 16)
    push, payloads = bytearray(128), []
    struct.pack_into('<4I', push, 32, *frozen['flat'][2:6])
    for slot, desc in enumerate(frozen['descriptors'][:8]):
        address = int(desc['address'], 16)
        compensation = address % 64
        push[84 + slot] = compensation
        if slot in (5, 6):
            payload = Path(desc['path']).read_bytes()
            assert hashlib.sha256(payload).hexdigest() == desc['sha256']
        else:
            payload = mesh[address - mesh_base:]
        assert len(payload) >= 9213 * 56 if slot not in (5, 6) else len(payload) == desc['size']
        payloads.append(bytes(compensation) + payload)
    payloads.append(struct.pack('<86I', *frozen['flat']))
    lines = raw.decode('utf-8-sig').splitlines()
    lines = [line + ' %oracle_out' if 'OpEntryPoint Vertex' in line else line for line in lines]
    at = next(i for i, line in enumerate(lines) if 'OpDecorate' in line)
    lines[at:at] = ['OpDecorate %oracle_out DescriptorSet 0', 'OpDecorate %oracle_out Binding 29']
    at = next(i for i, line in enumerate(lines) if '= OpFunction ' in line)
    lines[at:at] = ['%oracle_out = OpVariable %_ptr_StorageBuffer__struct_58 StorageBuffer',
                   '%oracle_stride = OpConstant %u32_id 32',
                   *[f'%oracle_c{i} = OpConstant %u32_id {i}' for i in range(16)]]
    stores = ['%oracle_vertex = OpLoad %u32_id %gl_VertexIndex',
              '%oracle_base = OpIMul %u32_id %oracle_vertex %oracle_stride']
    for group, var in enumerate(('gl_Position', 'out_attr0', 'out_attr1', 'out_attr2')):
        stores += [f'%oracle_v{group} = OpLoad %f32vec4_id %{var}',
                   f'%oracle_u{group} = OpBitcast %u32vec4_id %oracle_v{group}']
        for component in range(4):
            i = group * 4 + component
            stores += [f'%oracle_value{i} = OpCompositeExtract %u32_id %oracle_u{group} {component}',
                       f'%oracle_index{i} = OpIAdd %u32_id %oracle_base %oracle_c{i}',
                       f'%oracle_ptr{i} = OpAccessChain %_ptr_StorageBuffer_u32_id %oracle_out %u32_id_0 %oracle_index{i}',
                       f'OpStore %oracle_ptr{i} %oracle_value{i}']
    returns = [i for i, line in enumerate(lines) if line.strip() == 'OpReturn']
    assert len(returns) == 1
    lines[returns[0]:returns[0]] = stores
    destination.mkdir(exist_ok=False)
    (destination / 'vertex.spvasm').write_text('\n'.join(lines) + '\n')
    with (destination / 'inputs.bin').open('xb') as file:
        file.write(b'ORDERVS1' + struct.pack('<II', 9213, len(payloads)) + push)
        for payload in payloads:
            file.write(struct.pack('<I', len(payload)) + payload)
        file.write(struct.pack('<' + 'f' * len(expected), *expected))
    result.update(scope='private frozen numerical fixture; NOT a coherent scene snapshot',
                  shader_sha256=hashlib.sha256(raw).hexdigest(), vertices_submitted=9213,
                  inputs_sha256=hashlib.sha256((destination / 'inputs.bin').read_bytes()).hexdigest())
    (destination / 'fixture.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assembly', type=Path)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    prepare(args.assembly, args.source, args.destination)

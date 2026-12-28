"""Add output observations to the exact lowered retained target geometry shader.

No shader instructions are removed; the instrumented module is used only by
the separate numerical oracle, never by the application. A frozen CPU fixture
does not establish what resources a live draw actually consumed.
"""
import argparse
import hashlib
from pathlib import Path


def instrument(source, output, *, ca23=False):
    lines = source.read_text().splitlines()

    text = '\n'.join(lines)


    attributes = 3 if ca23 else 4
    first_attribute = 51 if ca23 else 52
    barycentric = 50 if ca23 else 51
    for token in (*(f'OpDecorate %{first_attribute+a} Location {1+3*a}'
                    for a in range(attributes)),
                  '%42 = OpVariable %_ptr_Output__struct_15 Output',
                  'OpExecutionMode %43 OutputVertices 3'):
        assert token in text, token
    assert sum(line.strip() == 'OpEmitVertex' for line in lines) == 3
    lines = [line + ' %oracle_primitive' if 'OpEntryPoint Geometry' in line else line
             for line in lines]
    at = next(i for i, line in enumerate(lines) if 'OpDecorate' in line)
    lines[at:at] = [
        'OpDecorate %oracle_primitive BuiltIn PrimitiveId',
        'OpDecorate %oracle_array ArrayStride 4',
        'OpDecorate %oracle_block Block',
        'OpMemberDecorate %oracle_block 0 Offset 0',
        'OpDecorate %oracle_output DescriptorSet 0',
        f'OpDecorate %oracle_output Binding {30 if ca23 else 35}']
    at = next(i for i, line in enumerate(lines) if '= OpFunction ' in line)
    lines[at:at] = [
        '%oracle_in_ptr = OpTypePointer Input %uint',
        '%oracle_primitive = OpVariable %oracle_in_ptr Input',
        '%oracle_array = OpTypeRuntimeArray %uint',
        '%oracle_block = OpTypeStruct %oracle_array',
        '%oracle_out_ptr = OpTypePointer StorageBuffer %oracle_block',
        '%oracle_word_ptr = OpTypePointer StorageBuffer %uint',
        '%oracle_output = OpVariable %oracle_out_ptr StorageBuffer',
        '%oracle_vec4u = OpTypeVector %uint 4',
        '%oracle_vec3u = OpTypeVector %uint 3',
        *[f'%oracle_c{i} = OpConstant %uint {i}' for i in range(192)]]
    result, emission = [], 0
    for line in lines:
        if line.strip() == 'OpEmitVertex':
            prefix = f'oracle_e{emission}'
            stores = [
                f'%{prefix}_prim = OpLoad %uint %oracle_primitive',
                f'%{prefix}_base = OpIMul %uint %{prefix}_prim %oracle_stride']
            values = []
            groups = [('%42', [0], 4, '%_ptr_Output_v4float_0')]
            groups += [(f'%{first_attribute+a}', [v], 4, '%_ptr_Output_v4float')
                       for a in range(attributes) for v in range(3)]
            groups += [(f'%{barycentric}', None, 3, None)]
            for group, (var, indices, components, ptr_type) in enumerate(groups):
                name = f'{prefix}_g{group}'
                if indices is not None:
                    stores.append(f'%{name}_ptr = OpAccessChain {ptr_type} {var} ' +
                                  ' '.join(f'%uint_{i}' for i in indices))
                    var = f'%{name}_ptr'
                stores += [f'%{name}_value = OpLoad %v{components}float {var}',
                           f'%{name}_bits = OpBitcast %oracle_vec{components}u %{name}_value']
                for component in range(components):
                    value = f'%{name}_c{component}'
                    stores.append(f'{value} = OpCompositeExtract %uint %{name}_bits {component}')
                    values.append(value)
            assert len(values) == 7 + attributes * 12
            for component, value in enumerate(values):
                name = f'{prefix}_w{component}'
                stores += [f'%{name}_index = OpIAdd %uint %{prefix}_base %oracle_c{emission*64+component}',
                           f'%{name}_ptr = OpAccessChain %oracle_word_ptr %oracle_output %uint_0 %{name}_index',
                           f'OpStore %{name}_ptr {value}']
            result.extend(stores)
            emission += 1
        result.append(line)
    at = next(i for i, line in enumerate(result) if '= OpFunction ' in line)
    result.insert(at, '%oracle_stride = OpConstant %uint 192')
    with output.open('x') as file:
        file.write('\n'.join(result) + '\n')
    print('retained target GS instrumented; originalSHA=' + hashlib.sha256(source.read_bytes()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--ca23', action='store_true')
    args = parser.parse_args()
    instrument(args.source, args.output, ca23=args.ca23)

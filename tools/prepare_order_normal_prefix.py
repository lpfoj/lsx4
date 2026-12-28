"""Private exact 03c normal-arithmetic slice; no emulator shader replacement."""
from pathlib import Path
import hashlib
import re
import argparse

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--uv', action='store_true', help='Slice exact packed-half UV decode instead of normals')
uv = parser.parse_args().uv

B = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-codex-aaa-builds-20261014')
source = B / 'order-alias-access-20261015-bb2/direct-ca23-modules-1235/03c48db6-p0-bridge.bin'
assert hashlib.sha256(source.read_bytes()).hexdigest() == '0ed9c6f971c691712cef527f1cd058b6ad31a625d2c49ce2bad8b08c79f9efb3'
lines = source.with_suffix(source.suffix + '.spvasm').read_text().splitlines()
defs = {}
for n, line in enumerate(lines):
    m = re.match(r'\s*(%\w+) = (.*)', line)
    if m:
        defs[m[1]] = (n, m[2])
needed = set()
def need(name):
    if name in needed:
        return
    needed.add(name)
    for dep in re.findall(r'%\w+', defs[name][1]):
        need(dep)
components = ('%352', '%351', '%f32_id_0') if uv else ('%610', '%606', '%611')
for name in (*components, '%f32vec4_id', '%f32_id_1', '%void_id'):
    need(name)
selected = sorted((defs[name][0], name, defs[name][1]) for name in needed)
assert not any(any(x in op for x in ('StorageBuffer', 'OpImage', 'OpFunctionCall')) for _, _, op in selected)
inputs = [name for _, name, op in selected if op.startswith('OpVariable')]
assert set(inputs) == ({'%55', '%fs_in_attr1_p'} if uv else {'%55', '%fs_in_attr1_p', '%fs_in_attr2_p'})
header = ['OpCapability Shader', '%347 = OpExtInstImport "GLSL.std.450"',
          'OpMemoryModel Logical GLSL450',
          'OpEntryPoint Fragment %normal_main "main" %55 %fs_in_attr1_p %fs_in_attr2_p %normal_out',
          'OpExecutionMode %normal_main OriginUpperLeft',
          'OpDecorate %55 Location 0', 'OpDecorate %fs_in_attr1_p Location 4',
          'OpDecorate %fs_in_attr1_p Flat', 'OpDecorate %fs_in_attr2_p Location 7',
          'OpDecorate %fs_in_attr2_p Flat', 'OpDecorate %normal_out Location 0']
if uv:
    header = [line.replace(' %fs_in_attr2_p', '') if 'OpEntryPoint' in line else line
              for line in header if not ('OpDecorate %fs_in_attr2_p' in line)]
    header[0:0] = ['OpCapability Float16', 'OpCapability Int16']
body = []
for _, name, op in selected:
    if op.startswith('OpExtInstImport'):
        continue
    target = header if op.startswith(('OpType', 'OpConstant', 'OpVariable')) else body
    target.append(f'{name} = {op}')
header += ['%normal_fn = OpTypeFunction %void_id',
           '%normal_ptr = OpTypePointer Output %f32vec4_id',
           '%normal_out = OpVariable %normal_ptr Output',
           '%normal_half = OpConstant %f32_id 0.5',
           '%normal_h4 = OpConstantComposite %f32vec4_id %normal_half %normal_half %normal_half %f32_id_1']
body += [f'%normal_vec = OpCompositeConstruct %f32vec4_id {" ".join(components)} %f32_id_1',
         '%normal_scale = OpFMul %f32vec4_id %normal_vec %normal_h4',
         '%normal_bias = OpFAdd %f32vec4_id %normal_scale %normal_h4',
         'OpStore %normal_out %normal_bias', 'OpReturn', 'OpFunctionEnd']
output = B / ('order-ca23-uv-prefix-20261015-1525' if uv else 'order-ca23-normal-prefix-20261015-1520')
output.mkdir(exist_ok=False)
text = '\n'.join(header + ['%normal_main = OpFunction %void_id None %normal_fn',
                           '%normal_entry = OpLabel'] + body) + '\n'
(output / 'geometry.frag.spvasm').write_text(text)
print(f'{len(body)} retained/observation instructions; exact inputs {inputs}; {output}')

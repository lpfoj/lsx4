"""Private causal variant: change only GS flat arrays from raw floats to uint bits."""
import hashlib
from pathlib import Path
import re

B = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-codex-aaa-builds-20261014')
source = B / 'order-alias-access-20261015-bb3/ca23-indexed-gs-1355/geometry.spvasm'
original = B / 'order-alias-access-20261015-bb3/ca23-indexed-gs-1355/geometry.spv'
assert hashlib.sha256(original.read_bytes()).hexdigest() == '470794def45d78cdb6855ee3e83a0c5d61894589f8ddaee42600f6da94ada140'
out = B / 'order-ca23-uint-transport-20261015-1455'
out.mkdir(exist_ok=False)
lines, result, pointers, stores = source.read_text().splitlines(), [], set(), 0
for line in lines:
    if re.search(r'%41 = OpVariable', line):
        result.extend(['%raw_uvec4 = OpTypeVector %uint 4',
                       '%raw_array = OpTypeArray %raw_uvec4 %uint_3',
                       '%raw_array_ptr = OpTypePointer Output %raw_array',
                       '%raw_value_ptr = OpTypePointer Output %raw_uvec4'])
    if re.search(r'%(51|52|53) = OpVariable', line):
        line = line.replace('%_ptr_Output__arr_v4float_uint_3', '%raw_array_ptr')
    m = re.search(r'(%\d+) = OpAccessChain %_ptr_Output_v4float %(51|52|53) ', line)
    if m:
        pointers.add(m[1])
        line = line.replace('%_ptr_Output_v4float', '%raw_value_ptr')
    m = re.search(r'OpStore (%\d+) (%\d+)', line)
    if m and m[1] in pointers:
        result.append(f'%raw_bits{stores} = OpBitcast %raw_uvec4 {m[2]}')
        line = f'OpStore {m[1]} %raw_bits{stores}'
        stores += 1
    result.append(line)
assert len(pointers) == stores == 27
with (out / 'geometry.spvasm').open('x') as file:
    file.write('\n'.join(result) + '\n')
print('27 lossless float-to-uint stores; no position/resource changes; private test only')

"""Observe the SAME GS invocation before/after its flat interface, not two VS compilations."""
from pathlib import Path
import re

B=Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-codex-aaa-builds-20261014')
src=B/'order-alias-access-20261015-bb3/ca23-indexed-gs-1355/geometry.spvasm'
out=B/'order-ca23-transport-selfcheck-20261015-1505'
out.mkdir(exist_ok=False)
lines=[]; ptrs=set(); values=[]; ordinal=0
for line in src.read_text().splitlines():
    if 'OpEntryPoint Geometry' in line: line+=' %self_hash'
    if 'OpDecorate %_struct_15 Block' in line:
        lines+=['OpDecorate %self_hash Flat','OpDecorate %self_hash Location 10']
    if re.search(r'%41 = OpVariable',line):
        lines+=['%self_vec = OpTypeVector %uint 4','%self_ptr = OpTypePointer Output %self_vec',
                '%self_hash = OpVariable %self_ptr Output']
    m=re.search(r'(%\d+) = OpAccessChain %_ptr_Output_v4float %(51|52|53) ',line)
    if m: ptrs.add(m[1])
    m=re.search(r'OpStore (%\d+) (%\d+)',line)
    if m and m[1] in ptrs: values.append(m[2])
    if line.strip()=='OpEmitVertex':
        assert len(values)==9
        for i,v in enumerate(values):
            lines.append(f'%self_v{ordinal}_{i} = OpBitcast %self_vec {v}')
            if i:
                prev=f'%self_h{ordinal}_{i-1}' if i>1 else f'%self_v{ordinal}_0'
                lines.append(f'%self_h{ordinal}_{i} = OpBitwiseXor %self_vec {prev} %self_v{ordinal}_{i}')
        lines.append(f'OpStore %self_hash %self_h{ordinal}_8')
        values=[];ordinal+=1
    lines.append(line)
assert ordinal==3
with (out/'geometry.spvasm').open('x') as f: f.write('\n'.join(lines)+'\n')
